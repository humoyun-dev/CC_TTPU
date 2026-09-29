"""Bosqich 5 — yetkazish semantikasi (reja §9).

    docker compose run --rm api pytest -q tests/test_m15.py

Reja §9 ikki narsani aniq talab qiladi va ikkisini aniq TAQIQLAYDI:
  talab: provider message ID va xato matnini SAQLA;
  taqiq: "yuborildi"/"o'qildi"/"javob berdi" ni aralashtirma; exactly-once
         kafolatini asossiz da'vo qilma.

Ilgari `provider_message_id` ustuni BOR edi, lekin hech qachon yozilmasdi:
`send_message` `bool` qaytarib, Telegramning `message_id` sini tashlab
yuborardi. Xato matni ham yo'qolardi — `last_error` ga "Telegram API rad etdi"
degan umumiy satr yozilardi.
"""
from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

from app.core import notifications  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.delivery import SendResult  # noqa: E402
from app.models.enums import (  # noqa: E402
    NotificationChannel,
    OutboxStatus,
    UserLanguage,
)
from app.models.event import NotificationOutbox  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services import outbox_service  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core.database import engine

    await engine.dispose()


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        await db.execute(
            text(
                "DELETE FROM notification_outbox WHERE recipient_user_id IN"
                " (SELECT id FROM users WHERE corporate_email LIKE :u)"
            ),
            {"u": f"%{tag}@turin.uz"},
        )
        await db.execute(
            text("DELETE FROM users WHERE corporate_email LIKE :u"), {"u": f"%{tag}@turin.uz"}
        )
        await db.commit()


# ── SendResult ning o'zi ───────────────────────────────────────────────────

def test_send_result_is_falsy_on_failure() -> None:
    """`__bool__` SHART: dataclass o'zi HAR DOIM rost bo'ladi.

    Mavjud chaqiruvlar natijani `if not sent:` ko'rinishida tekshiradi. Bu
    metod bo'lmasa "yuborilmadi" holati JIMGINA "yuborildi" bo'lib qolardi —
    masalan `auth.py` kod yuborilmaganini sezmay, foydalanuvchiga "kod
    yuborildi" deb aytardi.
    """
    assert bool(SendResult.sent("123")) is True
    assert bool(SendResult.failed("xato")) is False
    assert not SendResult.failed("xato")
    # Muvaffaqiyatli, lekin ID yo'q holat ham ROST bo'lishi kerak
    assert bool(SendResult.sent(None)) is True


# ── Telegram javobini talqin qilish ────────────────────────────────────────

class _FakeResponse:
    def __init__(self, status_code: int, payload: dict | None = None, body: str = ""):
        self.status_code = status_code
        self._payload = payload
        self.text = body or (str(payload) if payload else "")

    def json(self):
        if self._payload is None:
            raise ValueError("JSON emas")
        return self._payload


class _FakeClient:
    def __init__(self, result, **kw):
        self._result = result

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, *a, **kw):
        if isinstance(self._result, Exception):
            raise self._result
        return self._result


def _patch_transport(monkeypatch, result):
    monkeypatch.setattr(
        notifications.httpx, "AsyncClient", lambda **kw: _FakeClient(result)
    )


@pytest.mark.asyncio
async def test_send_message_extracts_provider_message_id(monkeypatch) -> None:
    """Reja §9: provider message ID SAQLANISHI kerak."""
    _patch_transport(
        monkeypatch,
        _FakeResponse(200, {"ok": True, "result": {"message_id": 4242}}),
    )
    r = await notifications.send_message(111, "salom")
    assert r.ok is True
    assert r.message_id == "4242", "message_id o'qilmadi"
    assert r.error is None
    assert r.ambiguous is False


@pytest.mark.asyncio
async def test_send_message_keeps_real_error_text(monkeypatch) -> None:
    """Telegramning `description` maydoni SAQLANADI, umumiy matn emas.

    Ilgari `last_error` ga "Telegram API rad etdi" yozilardi va operator
    sababini bilish uchun logni qidirishi kerak edi.
    """
    _patch_transport(
        monkeypatch,
        _FakeResponse(403, {"ok": False, "description": "bot was blocked by the user"}),
    )
    r = await notifications.send_message(111, "salom")
    assert r.ok is False
    assert "bot was blocked by the user" in (r.error or "")
    assert "403" in (r.error or "")
    # Bloklangan foydalanuvchi — NOANIQ emas: javob aniq keldi
    assert r.ambiguous is False


@pytest.mark.asyncio
async def test_send_message_marks_timeout_as_ambiguous(monkeypatch) -> None:
    """Timeout — yuborilgan-yubormagani BILINMAYDI (reja §9).

    Bu holatda qayta urinish TAKRORIY xabarga olib kelishi mumkin. Tizim
    exactly-once da'vo qilmaydi, lekin operator dublikat ehtimolini
    `last_error` dan KO'RISHI kerak.
    """
    _patch_transport(monkeypatch, httpx.TimeoutException("o'qish muddati tugadi"))
    r = await notifications.send_message(111, "salom")
    assert r.ok is False
    assert r.ambiguous is True, "timeout noaniq deb belgilanmadi"
    assert "NOANIQ" in (r.error or "")


@pytest.mark.asyncio
async def test_send_message_survives_unparsable_200(monkeypatch) -> None:
    """200 kelgan, lekin JSON o'qilmadi -> YUBORILGAN deb hisoblanadi.

    Aks holda qator qayta urinishga tushib, talaba xabarni IKKI marta olardi.
    ID esa yo'q bo'lib qoladi — bu halokat emas.
    """
    _patch_transport(monkeypatch, _FakeResponse(200, None, body="<html>proxy</html>"))
    r = await notifications.send_message(111, "salom")
    assert r.ok is True
    assert r.message_id is None


# ── Drenaj qatorga nima yozadi ─────────────────────────────────────────────

async def _enqueue(tag: str, *, channel: NotificationChannel, telegram: bool) -> uuid.UUID:
    async with AsyncSessionLocal() as db:
        user = User(
            corporate_email=f"m15.{tag}@turin.uz",
            email_verified=True,
            telegram_id=(9_700_000 + int(tag, 16) % 10_000) if telegram else None,
        )
        db.add(user)
        await db.flush()
        await outbox_service.enqueue(
            db,
            channel=channel,
            recipient_user_id=user.id,
            template_key="notify.request_submitted",
            dedup_key=f"m15:{tag}",
            payload={"type": "JOB"},
            language=UserLanguage.UZ,
        )
        await db.commit()
        return user.id


async def _row(user_id) -> NotificationOutbox:
    async with AsyncSessionLocal() as db:
        return (
            await db.execute(
                select(NotificationOutbox).where(
                    NotificationOutbox.recipient_user_id == user_id
                )
            )
        ).scalar_one()


@pytest.mark.asyncio
async def test_drain_stores_provider_message_id(monkeypatch) -> None:
    """Muvaffaqiyatda `provider_message_id` qatorga YOZILADI."""
    from app.workers import notification_tasks as nt

    tag = uuid.uuid4().hex[:8]
    try:
        uid = await _enqueue(tag, channel=NotificationChannel.TELEGRAM, telegram=True)

        async def _fake(chat_id, text_, **kw):
            return SendResult.sent("9001")

        monkeypatch.setattr(nt.notifications, "send_message", _fake)
        await nt._drain_once()

        row = await _row(uid)
        assert row.status is OutboxStatus.SENT
        assert row.provider_message_id == "9001", "provider_message_id yozilmadi"
        assert row.sent_at is not None
        assert row.last_error is None
        assert row.attempts == 1
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_drain_stores_real_error_and_retries(monkeypatch) -> None:
    """Xato matni SAQLANADI va qator qayta urinishga tushadi (FAILED emas)."""
    from app.workers import notification_tasks as nt

    tag = uuid.uuid4().hex[:8]
    try:
        uid = await _enqueue(tag, channel=NotificationChannel.TELEGRAM, telegram=True)

        async def _fake(chat_id, text_, **kw):
            return SendResult.failed("Telegram 429: Too Many Requests: retry after 30")

        monkeypatch.setattr(nt.notifications, "send_message", _fake)
        await nt._drain_once()

        row = await _row(uid)
        assert row.status is OutboxStatus.PENDING, "bitta xatodan keyin yopildi"
        assert "429" in (row.last_error or ""), row.last_error
        assert "Too Many Requests" in (row.last_error or "")
        assert row.attempts == 1
        assert row.next_attempt_at is not None, "backoff qo'yilmadi"
        assert row.provider_message_id is None
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_missing_telegram_is_skipped_without_consuming_attempt() -> None:
    """Telegram bog'lanmagan — XATO emas, kanal MAVJUD emas (reja §9).

    Oddiy xato kabi 6 marta urinib `FAILED` qilsak, jurnalda "Telegram
    ishlamadi" degan yolg'on manzara qolardi. `attempts` ham oshmasligi kerak:
    u HAQIQIY yuborish urinishlarini sanaydi.
    """
    from app.workers import notification_tasks as nt

    tag = uuid.uuid4().hex[:8]
    try:
        uid = await _enqueue(tag, channel=NotificationChannel.TELEGRAM, telegram=False)
        await nt._drain_once()

        row = await _row(uid)
        assert row.status is OutboxStatus.SKIPPED
        assert "bog'lanmagan" in (row.last_error or "")
        assert row.attempts == 0, "yuborishga urinilmagan, lekin attempts oshdi"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_ambiguous_failure_is_visible_in_last_error(monkeypatch) -> None:
    """Noaniq (timeout) xato qatorda KO'RINADI — dublikat ehtimoli belgisi."""
    from app.workers import notification_tasks as nt

    tag = uuid.uuid4().hex[:8]
    try:
        uid = await _enqueue(tag, channel=NotificationChannel.TELEGRAM, telegram=True)

        async def _fake(chat_id, text_, **kw):
            return SendResult.failed("NOANIQ (timeout): xabar ketgan bo'lishi MUMKIN", ambiguous=True)

        monkeypatch.setattr(nt.notifications, "send_message", _fake)
        await nt._drain_once()

        row = await _row(uid)
        assert row.status is OutboxStatus.PENDING
        assert "NOANIQ" in (row.last_error or "")
    finally:
        await _purge(tag)


# ── Qo'lda natija qaydi (reja §9) ──────────────────────────────────────────

async def _candidacy_world(tag: str, *, status: str = "SHARED") -> dict:
    """Xodim + talaba + korxona + vakansiya + taqdim etilgan nomzodlik."""
    from datetime import UTC, datetime

    from app.models.application import Application
    from app.models.company import Company
    from app.models.enums import (
        CandidacyStatus,
        EmploymentStatus,
        UserRole,
    )
    from app.models.job import Job
    from app.schemas.student import StudentOnboarding
    from app.services import student_service

    async with AsyncSessionLocal() as db:
        officer = User(
            corporate_email=f"m15.o.{tag}@turin.uz", email_verified=True,
            role=UserRole.PLACEMENT_OFFICER,
        )
        su = User(corporate_email=f"m15.s.{tag}@turin.uz", email_verified=True)
        db.add_all([officer, su])
        await db.flush()
        pid = (
            await db.execute(
                text("SELECT id FROM catalog_items WHERE type='PROGRAM' LIMIT 1")
            )
        ).scalar_one()
        student = await student_service.onboard(
            db, su,
            StudentOnboarding(
                student_id_number=f"M15{tag}", first_name="Olim", last_name="Qodirov",
                program_id=pid, current_gpa=3.5, graduation_year=2027,
                employment_status=EmploymentStatus.SEEKING,
            ),
        )
        company = Company(name=f"M15 Korxona {tag}", created_by=officer.id)
        db.add(company)
        await db.flush()
        job = Job(
            created_by=officer.id, company_id=company.id, company_name=company.name,
            title=f"M15 muhandis {tag}", target_program_id=pid, description="tavsif",
        )
        db.add(job)
        await db.flush()
        cand = Application(
            job_id=job.id, student_id=student.id,
            candidacy_status=CandidacyStatus[status],
            shared_at=datetime.now(UTC),
        )
        db.add(cand)
        await db.commit()
        return {
            "officer": officer.id, "student": student.id, "company": company.id,
            "job": job.id, "candidacy": cand.id,
        }


async def _purge_candidacy(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        for stmt in (
            "DELETE FROM status_events WHERE entity_id IN"
            " (SELECT id FROM applications WHERE job_id IN"
            "  (SELECT id FROM jobs WHERE title LIKE :p))",
            # `followup_tasks` -> `applications` bog'lami RESTRICT (reja §5):
            # kuzatuv tarixi nomzodlik bilan birga o'chib ketmasligi kerak.
            # Shuning uchun a'zolar nomzodlikdan OLDIN o'chiriladi.
            "DELETE FROM followup_tasks WHERE candidacy_id IN"
            " (SELECT id FROM applications WHERE job_id IN"
            "  (SELECT id FROM jobs WHERE title LIKE :p))",
            "DELETE FROM applications WHERE job_id IN"
            " (SELECT id FROM jobs WHERE title LIKE :p)",
            "DELETE FROM jobs WHERE title LIKE :p",
            "DELETE FROM employment_surveys WHERE student_id IN"
            " (SELECT id FROM students WHERE student_id_number LIKE :s)",
            "DELETE FROM students WHERE student_id_number LIKE :s",
            "DELETE FROM audit_log WHERE actor_email LIKE :u",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM users WHERE corporate_email LIKE :u",
            "DELETE FROM companies WHERE name LIKE :c",
        ):
            await db.execute(
                text(stmt),
                {"p": f"%{tag}", "s": f"%{tag}", "u": f"%{tag}@turin.uz", "c": f"%{tag}"},
            )
        await db.commit()


def _officer_headers(officer_id) -> dict:
    from app.core.security import create_access_token

    return {"Authorization": f"Bearer {create_access_token(str(officer_id), 'PLACEMENT_OFFICER')}"}


@pytest.mark.asyncio
async def test_outcome_normal_transition_and_idempotency() -> None:
    """SHARED → INTERVIEW oddiy o'tish; takrorlash YANGI hodisa yaratmaydi.

    Reja §9 qabul mezoni: "takroriy amal yangi ichki hodisa yaratmaydi".
    Aks holda "necha marta suhbatga chaqirildi" hisoboti xodim tugmani ikki
    marta bosgani uchun yolg'on chiqardi.
    """
    import httpx

    from main import app

    tag = uuid.uuid4().hex[:8]
    try:
        w = await _candidacy_world(tag)
        h = _officer_headers(w["officer"])
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            r = await c.post(
                f"/admin/candidacies/{w['candidacy']}/outcome",
                headers=h, json={"new_status": "INTERVIEW"},
            )
            assert r.status_code == 200, r.text
            assert r.json()["candidacy_status"] == "INTERVIEW"
            assert r.json()["outcome_source"] == "STAFF"
            assert r.json()["outcome_recorded_by"] == str(w["officer"])

            # Takroriy — yangi hodisa YO'Q
            r = await c.post(
                f"/admin/candidacies/{w['candidacy']}/outcome",
                headers=h, json={"new_status": "INTERVIEW"},
            )
            assert r.status_code == 200

        async with AsyncSessionLocal() as db:
            n = (
                await db.execute(
                    text(
                        "SELECT count(*) FROM status_events WHERE entity_id = :i"
                        " AND new_status = 'INTERVIEW'"
                    ),
                    {"i": str(w["candidacy"])},
                )
            ).scalar_one()
        assert n == 1, f"takroriy amal {n} hodisa yaratdi"
    finally:
        await _purge_candidacy(tag)


@pytest.mark.asyncio
async def test_outcome_skip_requires_reason() -> None:
    """Bosqich o'tkazib yuborilsa SABAB majburiy (reja §8).

    Taqiqlanmaydi — korxona to'g'ridan-to'g'ri ish taklif qilishi mumkin —
    lekin sababsiz emas, aks holda auditda izsiz qolardi.
    """
    import httpx

    from main import app

    tag = uuid.uuid4().hex[:8]
    try:
        w = await _candidacy_world(tag)
        h = _officer_headers(w["officer"])
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            # SHARED -> OFFERED: INTERVIEW o'tkazib yuborilmoqda
            r = await c.post(
                f"/admin/candidacies/{w['candidacy']}/outcome",
                headers=h, json={"new_status": "OFFERED"},
            )
            assert r.status_code == 422, r.text
            assert "sabab" in r.json()["detail"].lower()

            r = await c.post(
                f"/admin/candidacies/{w['candidacy']}/outcome",
                headers=h,
                json={
                    "new_status": "OFFERED",
                    "reason": "Korxona suhbatsiz to'g'ridan-to'g'ri taklif qildi",
                },
            )
            assert r.status_code == 200, r.text

        async with AsyncSessionLocal() as db:
            row = (
                await db.execute(
                    text(
                        "SELECT reason, meta FROM status_events WHERE entity_id = :i"
                        " AND new_status = 'OFFERED'"
                    ),
                    {"i": str(w["candidacy"])},
                )
            ).one()
        assert "suhbatsiz" in row[0]
        assert row[1]["skipped_stage"] is True, "o'tkazib yuborish auditda belgilanmadi"
    finally:
        await _purge_candidacy(tag)


@pytest.mark.asyncio
async def test_started_requires_company_position_and_date() -> None:
    """Reja §9: STARTED uchun korxona, lavozim va boshlash sanasi MAJBURIY.

    Yarim to'ldirilgan "ish boshladi" qaydi hisobotda son bo'lib turadi-yu,
    "qayerda ishlaydi" savoliga javob bermaydi.
    """
    import httpx

    from main import app

    tag = uuid.uuid4().hex[:8]
    try:
        w = await _candidacy_world(tag, status="OFFERED")
        h = _officer_headers(w["officer"])
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            r = await c.post(
                f"/admin/candidacies/{w['candidacy']}/outcome",
                headers=h, json={"new_status": "STARTED"},
            )
            assert r.status_code == 422, r.text
            # Xabar ODAM tilida (E2E, 2026-09-30): ilgari xom maydon nomlari
            # ("started_company_id") ko'rinardi.
            from app.core.i18n import t as tr

            for field in ("started_on", "started_company_id", "started_position"):
                assert tr(f"outcome.field.{field}") in r.json()["detail"], r.json()["detail"]
                assert field not in r.json()["detail"], r.json()["detail"]

            # Kelajakdagi sana — "boshlaydi" va "boshladi" boshqa narsalar
            r = await c.post(
                f"/admin/candidacies/{w['candidacy']}/outcome",
                headers=h,
                json={
                    "new_status": "STARTED", "started_on": "2099-01-01",
                    "started_company_id": str(w["company"]),
                    "started_position": "Muhandis",
                },
            )
            assert r.status_code == 422
            assert "kelajakda" in r.json()["detail"].lower()

            r = await c.post(
                f"/admin/candidacies/{w['candidacy']}/outcome",
                headers=h,
                json={
                    "new_status": "STARTED", "started_on": "2026-09-01",
                    "started_company_id": str(w["company"]),
                    "started_position": "Backend muhandis",
                    "outcome_source": "STUDENT",
                },
            )
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["started_position"] == "Backend muhandis"
            assert body["outcome_source"] == "STUDENT"
    finally:
        await _purge_candidacy(tag)


@pytest.mark.asyncio
async def test_started_creates_placement_survey_snapshot() -> None:
    """STARTED qaydi bandlik holatini yangilaydi (reja §12).

    Busiz talaba ish boshlaganidan keyin ham `SEEKING` bo'lib qolardi va
    xodim uni YANGI ro'yxatlarga qo'shib yurardi.
    """
    import httpx

    from main import app

    tag = uuid.uuid4().hex[:8]
    try:
        w = await _candidacy_world(tag, status="OFFERED")
        h = _officer_headers(w["officer"])
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            r = await c.post(
                f"/admin/candidacies/{w['candidacy']}/outcome",
                headers=h,
                json={
                    "new_status": "STARTED", "started_on": "2026-09-01",
                    "started_company_id": str(w["company"]),
                    "started_position": "Backend muhandis",
                },
            )
            assert r.status_code == 200, r.text

        async with AsyncSessionLocal() as db:
            rows = (
                await db.execute(
                    text(
                        "SELECT status::text, source::text, company_name, recorded_by"
                        " FROM employment_surveys WHERE student_id = :s"
                        " ORDER BY created_at DESC"
                    ),
                    {"s": str(w["student"])},
                )
            ).all()
        assert rows, "so'rovnoma snapshot'i yaratilmadi"
        status, source, company_name, recorded_by = rows[0]
        assert status == "EMPLOYED"
        # Manba PLACEMENT — "o'zi bildirgan" bandlikdan ajratiladi (reja §12)
        assert source == "PLACEMENT"
        assert tag in company_name
        assert recorded_by is not None, "qayd etgan xodim saqlanmadi"
    finally:
        await _purge_candidacy(tag)


@pytest.mark.asyncio
async def test_terminal_candidacy_is_not_reopened() -> None:
    """Yakunlangan nomzodlik holati O'ZGARTIRILMAYDI.

    Aks holda "talaba rad etdi" dan keyin xodim uni `SHARED` qilib qo'yishi
    mumkin bo'lardi — ya'ni rad etishning ma'nosi qolmasdi.
    """
    import httpx

    from main import app

    tag = uuid.uuid4().hex[:8]
    try:
        w = await _candidacy_world(tag, status="DECLINED")
        h = _officer_headers(w["officer"])
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            r = await c.post(
                f"/admin/candidacies/{w['candidacy']}/outcome",
                headers=h, json={"new_status": "INTERVIEW", "reason": "xato edi"},
            )
            assert r.status_code == 409, r.text
            assert "yakunlangan" in r.json()["detail"].lower()
    finally:
        await _purge_candidacy(tag)


@pytest.mark.asyncio
async def test_db_check_blocks_half_filled_started() -> None:
    """DB CHECK (0007) xom SQL bilan yozilgan yarim STARTED qatorni to'sadi.

    Servis buni allaqachon tekshiradi; CHECK esa boshqa yo'llarni qoplaydi —
    ma'lumot ko'chirish skripti yoki kelgusida yozilgan ikkinchi endpoint.
    """
    from sqlalchemy.exc import IntegrityError

    tag = uuid.uuid4().hex[:8]
    try:
        w = await _candidacy_world(tag, status="OFFERED")
        async with AsyncSessionLocal() as db:
            with pytest.raises(IntegrityError) as exc:
                await db.execute(
                    text(
                        "UPDATE applications SET candidacy_status = 'STARTED'"
                        " WHERE id = :i"
                    ),
                    {"i": str(w["candidacy"])},
                )
                await db.commit()
            assert "ck_applications_started_needs_details" in str(exc.value)
            await db.rollback()
    finally:
        await _purge_candidacy(tag)
