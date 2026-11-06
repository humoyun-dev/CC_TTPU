"""Majburiy amaliyot soat dvigateli: live location ping → sessiya → hisoblangan daqiqa (qaror LO).

Qoidalar (docs/majburiy-amaliyot.md, 3-bo'lim):
- sessiya `min_session_minutes` dan qisqa bo'lsa — 0 hisoblanadi;
- kuniga `max_daily_hours` dan ortig'i yozilmaydi (0.5 shtat = 4 soat);
- kun chegarasi Asia/Tashkent bo'yicha (`academic.TZ`), server UTC'da bo'lsa ham;
- hisobga faqat oxirgi "ichida" ping'gacha bo'lgan vaqt kiradi — grace va
  signal uzilgan vaqt kirmaydi.

Har o'zgarish `student_practices` qatorini `FOR UPDATE` bilan qulflab bajariladi:
bir talabaning ping'lari va sweep ketma-ket ishlanadi. Commit — chaqiruvchida.
"""
from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.academic import TZ
from app.core.config import settings
from app.models.practice import (
    ACTIVE,
    COMPLETED,
    FAILED,
    NEEDS_LOCATION,
    PracticePing,
    PracticeSession,
    StudentPractice,
)

EARTH_RADIUS_M = 6_371_000.0
# Anti-spoof: ping'lar orasidagi imkonsiz tezlik (m/s) va minimal sakrash (m).
TELEPORT_SPEED_MS = 55.0
TELEPORT_MIN_JUMP_M = 1000.0
# Telegram vaqtidan oldinga ketgan ts'ga tolerantlik.
FUTURE_TOLERANCE = timedelta(minutes=2)


# ── Geofence (sof funksiyalar) ────────────────────────────────────────────────
def haversine_m(lat1, lng1, lat2, lng2) -> float:
    """Ikki nuqta orasidagi masofa, metrda."""
    p1, p2 = math.radians(float(lat1)), math.radians(float(lat2))
    dp = p2 - p1
    dl = math.radians(float(lng2) - float(lng1))
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def classify(distance_m: float, radius_m: int, accuracy_m: float | None) -> bool | None:
    """True = ichida, False = tashqarida, None = aniqlik past (holat o'zgarmaydi)."""
    if accuracy_m is not None and accuracy_m > settings.PRACTICE_MAX_ACCURACY_M:
        return None
    return distance_m <= radius_m


def valid_coordinates(lat, lng) -> bool:
    try:
        lat, lng = float(lat), float(lng)
    except (TypeError, ValueError):
        return False
    return -90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0


@dataclass
class PingInput:
    message_id: int
    ts: datetime
    latitude: float
    longitude: float
    accuracy_m: float | None = None
    live_period: int | None = None
    is_forwarded: bool = False


@dataclass
class PingResult:
    events: list[dict] = field(default_factory=list)
    reason: str = ""
    inside: bool | None = None
    distance_m: float | None = None


# ── Yordamchilar ──────────────────────────────────────────────────────────────
def local_date(dt: datetime) -> date:
    return dt.astimezone(TZ).date()


def elapsed_minutes(td: timedelta) -> int:
    return max(0, int(td.total_seconds() // 60))


def _local_dt(day: date, t: time) -> datetime:
    return datetime.combine(day, t, tzinfo=TZ)


def _day_end(day: date) -> datetime:
    return datetime.combine(day + timedelta(days=1), time.min, tzinfo=TZ)


def _in_window(req, ts: datetime) -> bool:
    if not (req.window_start and req.window_end):
        return True
    return req.window_start <= ts.astimezone(TZ).time() < req.window_end


async def credited_on(db: AsyncSession, practice_id: uuid.UUID, day: date) -> int:
    """Shu kun uchun YOPILGAN sessiyalardan hisoblangan daqiqalar."""
    total = await db.scalar(
        select(func.coalesce(func.sum(PracticeSession.credited_minutes), 0)).where(
            PracticeSession.practice_id == practice_id,
            PracticeSession.local_date == day,
            PracticeSession.ended_at.is_not(None),
        )
    )
    return int(total or 0)


async def _allowance(db: AsyncSession, practice: StudentPractice, day: date) -> tuple[int, int]:
    """(kunlik qoldiq, norma qoldig'i) — daqiqada, manfiy emas."""
    req = practice.requirement
    daily = req.max_daily_hours * 60 - await credited_on(db, practice.id, day)
    required = req.required_hours * 60 - practice.counted_minutes
    return max(0, daily), max(0, required)


async def open_session(db: AsyncSession, practice_id: uuid.UUID) -> PracticeSession | None:
    return await db.scalar(
        select(PracticeSession).where(
            PracticeSession.practice_id == practice_id, PracticeSession.ended_at.is_(None)
        )
    )


async def lock(db: AsyncSession, practice_id: uuid.UUID) -> StudentPractice:
    """Amaliyot qatorini qulflaydi (requirement/company bilan birga)."""
    return (
        await db.execute(
            select(StudentPractice)
            .where(StudentPractice.id == practice_id)
            .with_for_update(of=StudentPractice)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()


def _promote(practice: StudentPractice, at: datetime) -> list[dict]:
    """Norma allaqachon to'lgan bo'lsa — COMPLETED. Kerak: xodim normani kamaytirsa
    (20 → 10 soat), 12 soati bor talaba aks holda "kunlik limit" deb rad etilib,
    davr oxirida FAILED bo'lardi — holat faqat sessiya yopilganda tekshiriladi."""
    if practice.status == ACTIVE and practice.counted_minutes >= practice.requirement.required_hours * 60:
        practice.status = COMPLETED
        practice.completed_at = at
        return [{"type": "completed"}]
    return []


# ── Sessiyani yopish ──────────────────────────────────────────────────────────
async def _close(db: AsyncSession, practice: StudentPractice, session: PracticeSession,
                 reason: str, clamp_to: datetime | None = None) -> list[dict]:
    """Sessiyani yopadi va hisoblangan daqiqani amaliyotga qo'shadi.

    `clamp_to` — oyna/kun chegarasi: undan keyingi vaqt umuman hisoblanmaydi.
    """
    req = practice.requirement
    if clamp_to is not None and session.last_inside_at > clamp_to:
        session.last_inside_at = max(session.started_at, clamp_to)

    raw = elapsed_minutes(session.last_inside_at - session.started_at)
    too_short = raw < req.min_session_minutes
    if too_short:
        credited = 0
    else:
        daily_left, required_left = await _allowance(db, practice, session.local_date)
        credited = min(raw, daily_left, required_left)

    session.raw_minutes = raw
    session.credited_minutes = credited
    session.ended_at = session.last_inside_at
    session.end_reason = reason
    events = [{
        "type": "session_closed", "reason": reason, "raw_minutes": raw,
        "credited_minutes": credited, "too_short": too_short,
        "session_id": str(session.id),
    }]

    practice.counted_minutes += credited
    if practice.status == ACTIVE and practice.counted_minutes >= req.required_hours * 60:
        practice.status = COMPLETED
        practice.completed_at = session.ended_at
        events.append({"type": "completed"})
    await db.flush()
    return events


async def _close_due(db: AsyncSession, practice: StudentPractice, session: PracticeSession,
                     now: datetime) -> tuple[list[dict], PracticeSession | None]:
    """Vaqtga bog'liq yopish qoidalari. Yopilsa (events, None) qaytaradi."""
    req = practice.requirement
    expiry = (
        session.outside_since + timedelta(minutes=settings.PRACTICE_GRACE_MIN)
        if session.outside_since
        else session.last_inside_at + timedelta(minutes=settings.PRACTICE_SIGNAL_GAP_MIN)
    )
    if expiry <= now:
        reason = "left_zone" if session.outside_since else "signal_lost"
        return await _close(db, practice, session, reason), None

    now_day = local_date(now)
    day_end = _day_end(session.local_date)
    if now_day > req.ends_on and session.local_date >= req.ends_on:
        return await _close(db, practice, session, "period_end", clamp_to=day_end), None
    # `>` (`!=` emas): sweep `now` ni boshida oladi — 23:59:50 da boshlangan sweep
    # 00:00:05 da ochilgan sessiyani "kun tugadi" deb 0 daqiqa bilan yopardi.
    if now_day > session.local_date:
        return await _close(db, practice, session, "day_end", clamp_to=day_end), None
    if req.window_start and req.window_end:
        window_end = _local_dt(session.local_date, req.window_end)
        if now >= window_end:
            return await _close(db, practice, session, "window_end", clamp_to=window_end), None
    return [], session


async def _close_if_limit_reached(
    db: AsyncSession, practice: StudentPractice, session: PracticeSession
) -> tuple[list[dict], PracticeSession | None]:
    """Ochiq sessiya kunlik limitga yoki norma oxiriga yetsa — darhol yopiladi.

    Minimum sessiya sharti avval bajarilishi kerak: aks holda limitga yaqin
    kunda qisqa sessiya 0 bo'lib qolardi.
    """
    raw = elapsed_minutes(session.last_inside_at - session.started_at)
    if raw < practice.requirement.min_session_minutes:
        return [], session
    daily_left, required_left = await _allowance(db, practice, session.local_date)
    if raw < min(daily_left, required_left):
        return [], session
    reason = "completed" if required_left <= daily_left else "daily_cap"
    return await _close(db, practice, session, reason), None


# ── Ping ──────────────────────────────────────────────────────────────────────
def _spoof_flags(prev: PracticePing | None, ping: PingInput) -> list[str]:
    """Faqat KO'RISH uchun belgilar — soatga ta'sir qilmaydi."""
    flags = []
    if ping.accuracy_m is not None and ping.accuracy_m == 0:
        flags.append("zero_accuracy")
    if prev is not None:
        dt = (ping.ts - prev.ts).total_seconds()
        jump = haversine_m(prev.latitude, prev.longitude, ping.latitude, ping.longitude)
        if dt > 0 and jump >= TELEPORT_MIN_JUMP_M and jump / dt > TELEPORT_SPEED_MS:
            flags.append("teleport")
    return flags


async def process_ping(db: AsyncSession, practice_id: uuid.UUID, ping: PingInput,
                       now: datetime | None = None) -> PingResult:
    practice = await lock(db, practice_id)
    req = practice.requirement
    day = local_date(ping.ts)

    def rejected(reason: str) -> PingResult:
        return PingResult([{"type": "rejected", "reason": reason}], reason)

    if ping.is_forwarded:
        return rejected("forwarded")
    if not valid_coordinates(ping.latitude, ping.longitude):
        return rejected("invalid_coordinates")
    if ping.ts > (now or datetime.now(UTC)) + FUTURE_TOLERANCE:
        return rejected("invalid_ts")

    promoted = _promote(practice, ping.ts)
    if promoted:
        await db.flush()
        return PingResult(promoted, "completed")
    session = await open_session(db, practice.id)

    if not ping.live_period:
        # Live location to'xtatilganda Telegram xabarni live_period'siz tahrirlaydi.
        # Shu xabardan avval live ping kelgan bo'lsa — bu to'xtatish, aks holda statik.
        seen = await db.scalar(select(exists().where(
            PracticePing.practice_id == practice.id, PracticePing.message_id == ping.message_id,
        )))
        if session and seen:
            # Yangilanishlar parallel ishlanadi (aiogram `handle_as_tasks`): to'xtatishdan
            # keyin ishlangan eski live ping "stale" bo'lsin, yangi sessiya ochmasin.
            practice.last_ping_at = max(practice.last_ping_at or ping.ts, ping.ts)
            return PingResult(await _close(db, practice, session, "live_stopped"))
        return rejected("static_location")

    if practice.status != ACTIVE:
        return rejected("completed" if practice.status == COMPLETED else "not_active")
    if practice.last_ping_at and ping.ts <= practice.last_ping_at:
        return PingResult(reason="stale")

    events: list[dict] = []
    if session:
        closed, session = await _close_due(db, practice, session, ping.ts)
        events += closed
    if practice.status != ACTIVE:
        return PingResult(events)
    if day < req.starts_on or day > req.ends_on:
        return PingResult(events + [{"type": "rejected", "reason": "out_of_period"}], "out_of_period")

    distance = haversine_m(practice.site_lat, practice.site_lng, ping.latitude, ping.longitude)
    inside = classify(distance, practice.site_radius_m, ping.accuracy_m)
    prev = await db.scalar(
        select(PracticePing).where(PracticePing.practice_id == practice.id)
        .order_by(PracticePing.ts.desc()).limit(1)
    )
    reason = ""

    if inside is True:
        if not _in_window(req, ping.ts):
            reason = "outside_window"
        elif session is None:
            daily_left, required_left = await _allowance(db, practice, day)
            if min(daily_left, required_left) <= 0:
                reason = "daily_limit"
            else:
                session = PracticeSession(
                    practice_id=practice.id, local_date=day,
                    started_at=ping.ts, last_inside_at=ping.ts, flags=[],
                )
                db.add(session)
                await db.flush()
                events.append({"type": "entered"})
        else:
            if session.outside_since:
                session.outside_since = None
                events.append({"type": "returned"})
            session.last_inside_at = ping.ts
    elif inside is False:
        if session and session.outside_since is None:
            session.outside_since = ping.ts
            events.append({"type": "left_grace", "grace_minutes": settings.PRACTICE_GRACE_MIN})
    else:
        reason = "low_accuracy"

    ping_session = session
    flags = _spoof_flags(prev, ping)
    if session and flags:
        session.flags = list(dict.fromkeys([*session.flags, *flags]))
    if session and inside is True:
        closed, session = await _close_if_limit_reached(db, practice, session)
        events += closed

    db.add(PracticePing(
        practice_id=practice.id, session_id=ping_session.id if ping_session else None,
        message_id=ping.message_id, ts=ping.ts,
        latitude=round(float(ping.latitude), 6), longitude=round(float(ping.longitude), 6),
        accuracy_m=ping.accuracy_m, distance_m=round(distance, 1), inside=inside,
    ))
    practice.last_ping_at = ping.ts
    await db.flush()
    return PingResult(events, reason, inside, round(distance, 1))


# ── Sweep (Celery beat) ───────────────────────────────────────────────────────
async def close_stale(db: AsyncSession, practice_id: uuid.UUID,
                      now: datetime) -> tuple[StudentPractice, list[dict]]:
    """Ping kelmay qolgan ochiq sessiyani vaqt qoidalari bo'yicha yopadi."""
    practice = await lock(db, practice_id)
    session = await open_session(db, practice.id)
    if not session:
        return practice, []
    events, _ = await _close_due(db, practice, session, now)
    return practice, events


async def finish_overdue(db: AsyncSession, practice_id: uuid.UUID,
                         now: datetime) -> tuple[StudentPractice, list[dict]]:
    """Davri tugagan amaliyot: norma to'lgan bo'lsa COMPLETED, aks holda FAILED.
    Talabaga yuboriladigan hodisalarni qaytaradi (o'zgarmasa — bo'sh)."""
    practice = await lock(db, practice_id)
    if practice.requirement.ends_on >= local_date(now):
        return practice, []
    events: list[dict] = []
    session = await open_session(db, practice.id)
    if session:
        closed, _ = await _close_due(db, practice, session, now)
        events += closed
    events += _promote(practice, now)
    if practice.status in (ACTIVE, NEEDS_LOCATION):
        practice.status = FAILED
        events.append({"type": "failed"})
    await db.flush()
    return practice, events


if __name__ == "__main__":  # ponytail: freymvorksiz self-check (sof funksiyalar)
    # ~1 m kenglik bo'yicha = 1/111_195 daraja.
    d = haversine_m(41.3, 69.24, 41.3 + 150 / 111_195, 69.24)
    assert abs(d - 150) < 0.5, d
    assert classify(150.0, 150, 10) is True and classify(150.1, 150, 10) is False
    assert classify(10, 150, settings.PRACTICE_MAX_ACCURACY_M + 1) is None
    assert local_date(datetime(2026, 10, 30, 19, 30, tzinfo=UTC)) == date(2026, 10, 31)  # 00:30 Toshkent
    print("ok")
