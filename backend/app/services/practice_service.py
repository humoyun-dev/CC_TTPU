"""Majburiy amaliyot: STIR qidiruvi → ariza → ofis nuqtasi → holat (qaror LO).

Xodim ishtirokisiz: ariza, kompaniya va soat to'liq avtomatik. Xodim faqat
normani belgilaydi (endpointlar) va kuzatadi.
"""
from __future__ import annotations

import importlib
import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Protocol

import httpx
from fastapi import HTTPException
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import academic
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.i18n import t
from app.models.enums import NotificationChannel
from app.models.practice import (
    ACTIVE,
    CO_ACTIVE,
    NEEDS_LOCATION,
    SOURCE_REGISTRY,
    SOURCE_STUDENT,
    PracticeCompany,
    PracticeLookupLog,
    PracticeRequirement,
    PracticeSession,
    StudentPractice,
)
from app.models.student import Student
from app.models.user import User
from app.services import outbox_service, registry_service
from app.services import practice_engine as engine

logger = logging.getLogger("ttpu.practice")

STIR_RE = re.compile(r"^\d{9}$")
MAX_SITE_CHANGES = 1
GEO_FLAGS = ("far_from_legal_address", "address_not_geocoded")


def _fail(status: int, key: str, lang, **kw) -> HTTPException:
    return HTTPException(status_code=status, detail=t(f"practice.err.{key}", lang, **kw))


def normalize_stir(value, lang) -> str:
    stir = re.sub(r"\s+", "", str(value or ""))
    if not STIR_RE.match(stir):
        raise _fail(422, "invalid_stir", lang)
    return stir


# ── STIR provayderi (almashtiriladigan) ───────────────────────────────────────
class LookupUnavailable(Exception):
    """Provayder vaqtincha ishlamayapti (timeout, 5xx, auth xatosi)."""


@dataclass
class CompanyInfo:
    stir: str
    name: str
    legal_address: str = ""
    status: str = CO_ACTIVE  # active | inactive | liquidated
    director: str = ""
    oked: str = ""
    phone: str = ""
    registered_on: date | None = None
    cost: Decimal | None = None
    raw: dict = field(default_factory=dict)


class CompanyLookupProvider(Protocol):
    name: str

    async def lookup(self, stir: str) -> CompanyInfo | None:
        """None = topilmadi. Xizmat xatosida LookupUnavailable."""


class NullLookupProvider:
    """Provayder sozlanmagan: har doim "topilmadi" → talaba o'zi kiritadi.

    Ochiq, rasmiy, bepul STIR API yo'q — pullik KYB servis tanlanganda u shu
    protokolni amalga oshiradi va `PRACTICE_COMPANY_LOOKUP_PROVIDER` ga yoziladi.
    """

    name = "null"

    async def lookup(self, stir: str) -> CompanyInfo | None:
        return None


def get_provider() -> CompanyLookupProvider:
    path = settings.PRACTICE_COMPANY_LOOKUP_PROVIDER.strip()
    if not path or path == "null":
        return NullLookupProvider()
    module, _, cls = path.rpartition(".")
    return getattr(importlib.import_module(module), cls)()


# ── Talaba va norma ───────────────────────────────────────────────────────────
async def student_of(db: AsyncSession, user: User) -> Student:
    student = await db.scalar(select(Student).where(Student.user_id == user.id))
    if student is None:
        raise _fail(404, "no_student", user.language)
    return student


async def find_requirement(db: AsyncSession, student: Student) -> PracticeRequirement | None:
    """Talabaga mos, hali tugamagan faol norma (kurs + yo'nalish yoki "hamma")."""
    course = academic.course_of(student.cohort_year)
    if not course:
        return None
    today = engine.local_date(datetime.now(UTC))
    return await db.scalar(
        select(PracticeRequirement).where(
            PracticeRequirement.is_active.is_(True),
            PracticeRequirement.course_year == course,
            PracticeRequirement.ends_on >= today,
            or_(PracticeRequirement.program_id.is_(None),
                PracticeRequirement.program_id == student.program_id),
        ).order_by(PracticeRequirement.starts_on, PracticeRequirement.created_at).limit(1)
    )


async def current_practice(db: AsyncSession, student: Student) -> StudentPractice | None:
    """Talabaning amaliyoti: davri bugunni qamragani, bo'lmasa eng oxirgisi (natijani ko'rsatish uchun).

    Kurs bo'yicha FILTRLANMAYDI: kurs 1-sentabrda o'zi oshadi (`academic`), ya'ni avgust–sentabrga
    cho'zilgan amaliyot shu kuni "yo'qolib", ping'lar 404 olardi va davr oxirida FAILED bo'lardi.
    Kurs faqat YANGI arizada (`find_requirement`) muhim.
    """
    today = engine.local_date(datetime.now(UTC))
    covers = and_(PracticeRequirement.starts_on <= today, PracticeRequirement.ends_on >= today)
    return await db.scalar(
        select(StudentPractice)
        .join(PracticeRequirement, PracticeRequirement.id == StudentPractice.requirement_id)
        .where(StudentPractice.student_id == student.id)
        .order_by(case((covers, 0), else_=1), PracticeRequirement.starts_on.desc(),
                  PracticeRequirement.created_at.desc())
        .limit(1)
    )


# ── STIR qidiruvi ─────────────────────────────────────────────────────────────
def _fresh(company: PracticeCompany) -> bool:
    if company.source != SOURCE_REGISTRY or not company.fetched_at:
        return False
    return company.fetched_at >= datetime.now(UTC) - timedelta(days=settings.PRACTICE_LOOKUP_CACHE_DAYS)


async def _paid_lookups_today(db: AsyncSession, student_id: uuid.UUID) -> int:
    start = datetime.now(academic.TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    return await db.scalar(
        select(func.count()).select_from(PracticeLookupLog).where(
            PracticeLookupLog.student_id == student_id,
            PracticeLookupLog.created_at >= start,
            PracticeLookupLog.result != "cached",
            # null provayder pul olmaydi — xato terilgan STIR talabani kunga bloklamasin.
            PracticeLookupLog.provider != NullLookupProvider.name,
        )
    ) or 0


def _outcome(company: PracticeCompany) -> tuple[str, PracticeCompany]:
    return ("found" if company.status == CO_ACTIVE else "inactive"), company


async def lookup_company(db: AsyncSession, student: Student, stir_value, lang) -> tuple[str, PracticeCompany | None]:
    """(natija, kompaniya). Natija: found | not_found | inactive | unavailable | limit."""
    stir = normalize_stir(stir_value, lang)
    provider = get_provider()
    # Faqat reestr qatori — talaba kiritgan ma'lumot boshqa talabaga "topildi" bo'lib chiqmasin.
    existing = await db.scalar(select(PracticeCompany).where(
        PracticeCompany.stir == stir, PracticeCompany.source == SOURCE_REGISTRY))

    def log(result: str, latency: int | None = None, cost=None) -> None:
        db.add(PracticeLookupLog(student_id=student.id, stir=stir, provider=provider.name,
                                 result=result, latency_ms=latency, cost=cost))

    if existing and _fresh(existing):
        log("cached")
        return _outcome(existing)
    if await _paid_lookups_today(db, student.id) >= settings.PRACTICE_LOOKUP_DAILY_LIMIT:
        return "limit", None

    started = time.monotonic()
    try:
        info = await provider.lookup(stir)
    except LookupUnavailable:
        logger.warning("STIR qidiruvi ishlamayapti (provider=%s)", provider.name)
        log("error", int((time.monotonic() - started) * 1000))
        # Eskirgan reestr ma'lumoti bo'lsa ham — xizmat ishlamaganidan yaxshi.
        return _outcome(existing) if existing else ("unavailable", None)
    latency = int((time.monotonic() - started) * 1000)

    if info is None:
        log("not_found", latency)
        return _outcome(existing) if existing else ("not_found", None)

    status = info.status if info.status in (CO_ACTIVE, "inactive", "liquidated") else "inactive"
    values = dict(
        name=info.name[:500], legal_address=(info.legal_address or "")[:500], status=status,
        director=(info.director or "")[:255], oked=(info.oked or "")[:255],
        phone=(info.phone or "")[:32], registered_on=info.registered_on, source=SOURCE_REGISTRY,
        raw=info.raw or {}, fetched_at=datetime.now(UTC),
        # Manzil o'zgargan bo'lishi mumkin — qayta geokodlanadi.
        legal_lat=None, legal_lng=None, geocoded_at=None,
    )
    company = existing or PracticeCompany(stir=stir)
    for k, v in values.items():
        setattr(company, k, v)
    db.add(company)
    await db.flush()
    result = _outcome(company)
    log(result[0], latency, info.cost)
    return result


# ── Ariza ─────────────────────────────────────────────────────────────────────
async def apply(db: AsyncSession, student: Student, lang, *, stir_value, location_consent: bool,
                manual: dict | None) -> StudentPractice:
    stir = normalize_stir(stir_value, lang)
    if not location_consent:
        raise _fail(422, "consent_required", lang)
    await registry_service.require_verified(db, student, detail_key="practice.err.not_verified")
    requirement = await find_requirement(db, student)
    if requirement is None:
        raise _fail(404, "no_requirement", lang)
    if await db.scalar(select(StudentPractice.id).where(
        StudentPractice.student_id == student.id, StudentPractice.requirement_id == requirement.id,
    )):
        raise _fail(409, "already_applied", lang)

    company = await db.scalar(select(PracticeCompany).where(
        PracticeCompany.stir == stir, PracticeCompany.source == SOURCE_REGISTRY))
    if company is None:
        manual = manual or {}
        name, address = (manual.get("name") or "").strip(), (manual.get("address") or "").strip()
        if not name or not address:
            raise _fail(422, "manual_required", lang)
        company = PracticeCompany(
            stir=stir, name=name[:500], legal_address=address[:500],
            phone=(manual.get("phone") or "").strip()[:32], source=SOURCE_STUDENT, raw={},
        )
        db.add(company)
        await db.flush()
    if company.status != CO_ACTIVE:
        raise _fail(422, "company_inactive", lang)

    practice = StudentPractice(
        student_id=student.id, requirement_id=requirement.id, company_id=company.id,
        site_radius_m=settings.PRACTICE_RADIUS_M, status=NEEDS_LOCATION,
        flags=["company_from_student"] if company.source == SOURCE_STUDENT else [],
        location_consent_at=datetime.now(UTC),
    )
    db.add(practice)
    try:
        await db.flush()
    except IntegrityError:
        # Ikki marta bosilgan "Ha" — ikkinchisi parallel keldi (UNIQUE student+norma).
        raise _fail(409, "already_applied", lang) from None
    await db.refresh(practice)  # requirement/company — javob uchun
    return practice


async def set_site(db: AsyncSession, student: Student, lang, latitude, longitude) -> StudentPractice:
    """Ofis nuqtasi (radius markazi). Birinchi marta → ACTIVE; keyin bir marta o'zgartirish mumkin."""
    if not engine.valid_coordinates(latitude, longitude):
        raise _fail(422, "invalid_coordinates", lang)
    found = await current_practice(db, student)
    if found is None:
        raise _fail(404, "no_practice", lang)
    practice = await engine.lock(db, found.id)
    if practice.status == NEEDS_LOCATION:
        practice.status = ACTIVE
    elif practice.status == ACTIVE:
        if practice.site_changes >= MAX_SITE_CHANGES:
            raise _fail(409, "site_change_limit", lang)
        if await engine.open_session(db, practice.id):
            raise _fail(409, "session_open", lang)
        practice.site_changes += 1
    else:
        raise _fail(409, "finished", lang)
    practice.site_lat = round(Decimal(str(latitude)), 6)
    practice.site_lng = round(Decimal(str(longitude)), 6)
    practice.geo_checked_at = None  # yuridik manzil bilan qayta solishtiriladi
    practice.flags = [f for f in practice.flags if f not in GEO_FLAGS]
    await db.flush()
    return practice


# ── Bot uchun ko'rinish ───────────────────────────────────────────────────────
def company_view(c: PracticeCompany | None) -> dict | None:
    if c is None:
        return None
    return {"stir": c.stir, "name": c.name, "legal_address": c.legal_address,
            "director": c.director, "oked": c.oked, "source": c.source, "status": c.status}


def earned_credits(counted_minutes: int, required_hours: int, credits: int) -> int:
    """Hisoblangan daqiqadan olingan kredit: BUTUN songa PASTGA yaxlitlanadi.

    Pastga ataylab: 99% bajargan talabaga to'liq kredit yozilmasin — oxirgi kredit
    norma tugagandagina to'ladi. Hisob faqat soat progressidan; qo'lda yo'l yo'q.
    """
    if required_hours <= 0 or credits <= 0:
        return 0
    share = min(1.0, max(0, counted_minutes) / (required_hours * 60))
    return int(credits * share)


def requirement_view(r: PracticeRequirement | None) -> dict | None:
    if r is None:
        return None
    return {
        "id": str(r.id), "title": r.title, "required_hours": r.required_hours, "credits": r.credits,
        "min_session_minutes": r.min_session_minutes, "max_daily_hours": r.max_daily_hours,
        "window_start": r.window_start.strftime("%H:%M") if r.window_start else None,
        "window_end": r.window_end.strftime("%H:%M") if r.window_end else None,
        "starts_on": r.starts_on.isoformat(), "ends_on": r.ends_on.isoformat(),
    }


async def practice_view(db: AsyncSession, p: StudentPractice) -> dict:
    session = await engine.open_session(db, p.id)
    open_info = None
    if session:
        open_info = {
            "started_at": session.started_at.isoformat(),
            "minutes": engine.elapsed_minutes(session.last_inside_at - session.started_at),
            "in_grace": session.outside_since is not None,
        }
    return {
        "id": str(p.id), "status": p.status, "company": company_view(p.company),
        "site_set": p.site_lat is not None,
        "site_changes_left": max(0, MAX_SITE_CHANGES - p.site_changes),
        "counted_minutes": p.counted_minutes,
        "required_minutes": p.requirement.required_hours * 60,
        "credits_total": p.requirement.credits,
        "credits_earned": earned_credits(
            p.counted_minutes, p.requirement.required_hours, p.requirement.credits),
        "today_minutes": await engine.credited_on(db, p.id, engine.local_date(datetime.now(UTC))),
        "max_daily_minutes": p.requirement.max_daily_hours * 60,
        "min_session_minutes": p.requirement.min_session_minutes,
        "radius_m": p.site_radius_m,
        "open_session": open_info,
    }


async def status(db: AsyncSession, student: Student) -> dict:
    requirement = await find_requirement(db, student)
    practice = await current_practice(db, student)
    # Yangi normaga hali ariza yo'q — eski (tugagan) amaliyot o'rniga yangi norma ko'rsatiladi.
    # Davom etayotgani (kurs oshgan bo'lsa ham) yashirilmaydi.
    if (practice and requirement and practice.requirement_id != requirement.id
            and practice.status not in (ACTIVE, NEEDS_LOCATION)):
        practice = None
    if practice:
        requirement = practice.requirement
    view = None
    if practice:
        view = await practice_view(db, practice)
        view.update(await progress_extra(db, practice, view))
    return {"requirement": requirement_view(requirement), "practice": view}


HISTORY_DAYS = 5


async def progress_extra(db: AsyncSession, p: StudentPractice, view: dict) -> dict:
    """Talabaga progress ko'rsatish uchun qo'shimcha: oxirgi kunlar va "kuniga qancha kerak".

    Hisob faqat YOPILGAN sessiyalar bo'yicha (`counted_minutes` bilan bir xil asos), ochiq
    sessiya alohida (`open_session`) ko'rsatiladi — ikki marta sanalmasin.
    """
    today = engine.local_date(datetime.now(UTC))
    since = today - timedelta(days=HISTORY_DAYS - 1)
    rows = (await db.execute(
        select(PracticeSession.local_date, func.sum(PracticeSession.credited_minutes))
        .where(PracticeSession.practice_id == p.id, PracticeSession.local_date >= since,
               PracticeSession.ended_at.is_not(None))
        .group_by(PracticeSession.local_date)
    )).all()
    by_day = {d: int(m or 0) for d, m in rows}
    days = [{"date": (since + timedelta(days=i)).isoformat(),
             "minutes": by_day.get(since + timedelta(days=i), 0)} for i in range(HISTORY_DAYS)]
    # Ochiq sessiya ham hisobga olinadi — bot jonli xabari va veb sahifa shunday ko'rsatadi,
    # aks holda bir talabaga ikki joyda ikki xil "qolgan" chiqardi.
    open_min = (view.get("open_session") or {}).get("minutes", 0)
    remaining = max(0, view["required_minutes"] - view["counted_minutes"] - open_min)
    days_left = max(0, (p.requirement.ends_on - today).days + 1)
    need = None
    if p.status == ACTIVE and remaining and days_left:
        # Kuniga limitdan oshib bo'lmaydi: shuncha kun yetmasa, talaba buni oldindan bilishi kerak.
        need = -(-remaining // days_left)
    return {"recent_days": days, "remaining_minutes": remaining, "days_left": days_left,
            "needed_per_day_minutes": need,
            "pace_impossible": bool(need and need > view["max_daily_minutes"])}


async def recent_sessions(db: AsyncSession, p: StudentPractice, limit: int = 30) -> list[dict]:
    """Talabaga ko'rinadigan sessiyalar tarixi (anti-spoof belgilarisiz)."""
    rows = (await db.scalars(
        select(PracticeSession).where(PracticeSession.practice_id == p.id)
        .order_by(PracticeSession.started_at.desc()).limit(limit)
    )).all()
    iso = lambda v: v.isoformat() if v else None  # noqa: E731
    return [{"id": str(s.id), "local_date": s.local_date.isoformat(),
             "started_at": iso(s.started_at), "ended_at": iso(s.ended_at),
             "end_reason": s.end_reason, "raw_minutes": s.raw_minutes,
             "credited_minutes": s.credited_minutes} for s in rows]


# ── Sweep bildirishnomalari (outbox) ──────────────────────────────────────────
def fmt_minutes(minutes: int, lang) -> str:
    h, m = divmod(int(minutes), 60)
    return t("practice.hm", lang, h=h, m=f"{m:02d}")


async def notify(db: AsyncSession, practice: StudentPractice, events: list[dict]) -> None:
    """Sweep yopgan sessiya / bajarildi / muddati o'tdi — talabaga Telegram orqali.

    Ping orqali yuzaga kelgan hodisalarni bot o'zi javobda ko'rsatadi; bu yerga
    faqat ping kelmay qolgan holatlar keladi.
    """
    user = await db.scalar(
        select(User).join(Student, Student.user_id == User.id).where(Student.id == practice.student_id)
    )
    if user is None or not user.telegram_id:
        return
    lang = user.language
    required = practice.requirement.required_hours * 60
    for ev in events:
        if ev["type"] == "session_closed":
            key = "practice.notify.too_short" if ev["too_short"] else "practice.notify.session_closed"
            payload = {
                "why": f"@practice.reason.{ev['reason']}", "raw": ev["raw_minutes"],
                "min": practice.requirement.min_session_minutes,
                "credited": fmt_minutes(ev["credited_minutes"], lang),
                "total": fmt_minutes(practice.counted_minutes, lang),
                "required": fmt_minutes(required, lang),
            }
            dedup = f"practice:{ev['session_id']}:closed"
        elif ev["type"] == "completed":
            key, payload = "practice.notify.completed", {"hours": practice.requirement.required_hours}
            dedup = f"practice:{practice.id}:completed"
        elif ev["type"] == "failed":
            key = "practice.notify.failed"
            payload = {"total": fmt_minutes(practice.counted_minutes, lang),
                       "required": fmt_minutes(required, lang)}
            dedup = f"practice:{practice.id}:failed"
        else:
            continue
        await outbox_service.enqueue(
            db, channel=NotificationChannel.TELEGRAM, recipient_user_id=user.id,
            template_key=key, dedup_key=dedup, payload=payload, language=lang,
        )


# ── Geokod tekshiruvi (sweep'da, fonda) ───────────────────────────────────────
YANDEX_URL = "https://geocode-maps.yandex.ru/1.x/"


async def geocode(address: str) -> tuple[float, float] | None:
    """Yuridik manzil → (lat, lng) yoki None (topilmadi / o'chiq / xato)."""
    address = (address or "").strip()
    key = settings.PRACTICE_GEOCODER_API_KEY
    if not address or settings.PRACTICE_GEOCODER_PROVIDER != "yandex" or not key:
        return None
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get(YANDEX_URL, params={
                "apikey": key, "geocode": address, "format": "json", "results": 1, "lang": "ru_RU",
            })
        r.raise_for_status()
        members = r.json()["response"]["GeoObjectCollection"]["featureMember"]
        if not members:
            return None
        lng, lat = members[0]["GeoObject"]["Point"]["pos"].split()  # Yandex: "uzunlik kenglik"
        return float(lat), float(lng)
    except Exception:  # noqa: BLE001 — belgi uchun; xato hech narsani to'smasin
        logger.exception("Yandex geokod xatosi")
        return None


async def geocode_pending(limit: int = 20) -> int:
    """Yuridik manzillarni geokodlaydi. HTTP so'rov DB tranzaksiyasidan TASHQARIDA: sekin
    provayder ochiq tranzaksiyani `idle_in_transaction` chegarasidan oshirib yubormasin."""
    # Geocoder (yoki kalit) sozlanmagan — urinish belgilanmaydi, aks holda hamma talabaga
    # "address_not_geocoded" belgisi tushib qolardi.
    if settings.PRACTICE_GEOCODER_PROVIDER in ("", "null") or not settings.PRACTICE_GEOCODER_API_KEY:
        return 0
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(
            select(PracticeCompany.id, PracticeCompany.legal_address)
            .where(PracticeCompany.geocoded_at.is_(None), PracticeCompany.legal_address != "")
            .limit(limit)
        )).all()
    for company_id, address in rows:
        point = await geocode(address)
        async with AsyncSessionLocal() as db:
            company = await db.get(PracticeCompany, company_id)
            company.geocoded_at = datetime.now(UTC)
            if point:
                company.legal_lat, company.legal_lng = (
                    round(Decimal(str(point[0])), 6), round(Decimal(str(point[1])), 6))
            await db.commit()
    return len(rows)


async def check_sites(db: AsyncSession, limit: int = 100) -> int:
    """Ofis nuqtasi yuridik manzildan uzoqmi — faqat belgi (soatga ta'sir qilmaydi)."""
    rows = (await db.scalars(
        select(StudentPractice)
        .join(PracticeCompany, PracticeCompany.id == StudentPractice.company_id)
        .where(
            StudentPractice.geo_checked_at.is_(None), StudentPractice.site_lat.is_not(None),
            PracticeCompany.geocoded_at.is_not(None),
        ).limit(limit)
    )).all()
    for p in rows:
        flags = [f for f in p.flags if f not in GEO_FLAGS]
        c = p.company
        if c.legal_lat is None:
            flags.append("address_not_geocoded")
        elif engine.haversine_m(p.site_lat, p.site_lng, c.legal_lat, c.legal_lng) / 1000 > settings.PRACTICE_FAR_FROM_LEGAL_KM:
            flags.append("far_from_legal_address")
        p.flags = flags
        p.geo_checked_at = datetime.now(UTC)
    return len(rows)

