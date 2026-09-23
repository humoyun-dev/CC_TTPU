"""Oxirgi ochiq bandlar: saralash foizi va jadval tozalash (retention).

    docker compose run --rm api pytest -q tests/test_m25.py
"""
from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core import tokens  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


# ── Saralash foizi ────────────────────────────────────────────────────────

def _fake_student(i: int):
    return SimpleNamespace(
        id=uuid.uuid4(),
        program=SimpleNamespace(name_uz="Kompyuter injiniringi"),
        current_gpa=3.0 + i * 0.1,
        graduation_year=2027,
        bio=None,
        skills=[],
        projects=[],
    )


def _fake_job():
    return SimpleNamespace(
        id=uuid.uuid4(),
        title="Dasturchi",
        company_name="Korxona",
        target_program=SimpleNamespace(name_uz="Kompyuter injiniringi"),
        min_gpa=2.0,
        min_language_level=None,
        required_skills=["Python"],
        preferred_skills=[],
        description="tavsif",
    )


@pytest.mark.asyncio
async def test_progress_is_reported_for_every_candidate(monkeypatch) -> None:
    """`on_progress` HAR nomzod uchun chaqiriladi va 100% ga YETADI.

    Ilgari holat endpointi faqat `PENDING`/`SUCCESS` berardi va xodim
    "ishlayaptimi yoki osilib qoldimi?" degan savolga javob olmasdi.
    """
    from app.ai_pipeline.schemas import CandidateMatchResult
    from app.workers import shortlisting_tasks as st

    class _P:
        name = "fake"

        async def score_candidate(self, **kw):
            return CandidateMatchResult(semantic_score=70.0, reasoning="ok")

    monkeypatch.setattr(st, "get_ai_provider", lambda: _P())

    seen: list[tuple[int, int]] = []
    students = [_fake_student(i) for i in range(5)]
    out = await st._score_candidates(
        students, _fake_job(), "uz", lambda d, tot: seen.append((d, tot))
    )

    assert len(out) == 5
    assert len(seen) == 5, f"progress {len(seen)} marta chaqirildi"
    assert {t for _, t in seen} == {5}, "total o'zgarib ketdi"
    assert sorted(d for d, _ in seen) == [1, 2, 3, 4, 5]


@pytest.mark.asyncio
async def test_progress_counts_failed_candidates(monkeypatch) -> None:
    """XATO bergan nomzod ham sanaladi.

    Aks holda foiz 100% ga hech qachon yetmasdi va xodim saralash
    tugamagan deb o'ylardi — AI bir nomzodда yiqilishi esa KUTILGAN
    holat (`skipped_no_ai` shuning uchun bor).
    """
    from app.workers import shortlisting_tasks as st

    class _P:
        name = "fake"

        async def score_candidate(self, **kw):
            raise RuntimeError("provayder yiqildi")

    monkeypatch.setattr(st, "get_ai_provider", lambda: _P())

    seen: list[int] = []
    out = await st._score_candidates(
        [_fake_student(i) for i in range(3)],
        _fake_job(),
        "uz",
        lambda d, tot: seen.append(d),
    )
    assert [s for _, s, _, _ in out] == [None, None, None], "xato yutilmadi"
    assert sorted(seen) == [1, 2, 3], "xato bergan nomzod sanalmadi"


@pytest.mark.asyncio
async def test_progress_failure_does_not_break_shortlist(monkeypatch) -> None:
    """Progress YOZILMASA saralash DAVOM etadi.

    Progress — qulaylik, natija emas. Natija backend'i vaqtincha yo'q
    bo'lsa saralash to'xtamasligi kerak.
    """
    from app.ai_pipeline.schemas import CandidateMatchResult
    from app.workers import shortlisting_tasks as st

    class _P:
        name = "fake"

        async def score_candidate(self, **kw):
            return CandidateMatchResult(semantic_score=50.0, reasoning="ok")

    monkeypatch.setattr(st, "get_ai_provider", lambda: _P())

    def _boom(done: int, total: int) -> None:
        raise RuntimeError("redis yo'q")

    out = await st._score_candidates(
        [_fake_student(0)], _fake_job(), "uz", _boom
    )
    assert len(out) == 1 and out[0][1] == 50.0


def test_celery_task_is_bound_for_progress() -> None:
    """Task `bind=True` bo'lishi SHART — aks holda `update_state` yo'q."""
    from app.workers.shortlisting_tasks import shortlist_job

    assert shortlist_job.__wrapped__.__code__.co_varnames[0] == "self"


# ── Jadval tozalash (retention) ───────────────────────────────────────────

@pytest.mark.asyncio
async def test_prune_keeps_pending_and_respects_dry_run() -> None:
    """Tozalash: YAKUNIY qatorlar o'chadi, `PENDING` TEGILMAYDI.

    `PENDING` — TIRIK navbat. Uni o'chirish yetkazilmagan xabarni yo'q
    qilish bo'lardi: talaba hech narsa olmaydi va buni hech kim bilmaydi.

    Quruq ish (dry-run) STANDART: `--apply` berilmasa hech narsa
    o'chirilmaydi.
    """
    from app.models.enums import NotificationChannel, OutboxStatus, UserLanguage
    from app.models.event import NotificationOutbox
    from app.models.user import User
    from scripts.prune import _OUTBOX, _run

    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            u = User(corporate_email=f"m25.{tag}@turin.uz", email_verified=True)
            db.add(u)
            await db.flush()
            for i, status in enumerate(
                (OutboxStatus.SENT, OutboxStatus.FAILED,
                 OutboxStatus.SKIPPED, OutboxStatus.PENDING)
            ):
                db.add(
                    NotificationOutbox(
                        channel=NotificationChannel.EMAIL, recipient_user_id=u.id,
                        template_key="notify.request_submitted",
                        dedup_key=f"m25:{tag}:{i}", language=UserLanguage.UZ,
                        status=status,
                    )
                )
            await db.commit()
            uid = u.id
            # Hammasini ESKI qilamiz (server `created_at` ni o'zi qo'yadi).
            await db.execute(
                text(
                    "UPDATE notification_outbox SET created_at = now()"
                    " - interval '400 days' WHERE recipient_user_id = :u"
                ),
                {"u": str(uid)},
            )
            await db.commit()

        async def _count(where: str = "") -> int:
            async with AsyncSessionLocal() as db:
                return (
                    await db.execute(
                        text(
                            "SELECT count(*) FROM notification_outbox"
                            f" WHERE recipient_user_id = :u {where}"
                        ),
                        {"u": str(uid)},
                    )
                ).scalar_one()

        assert await _count() == 4

        # QURUQ ISH — hech narsa o'chmaydi.
        await _run(*_OUTBOX, 90, False)
        assert await _count() == 4, "quruq ish o'chirdi"

        # HAQIQIY — uchta yakuniy qator o'chadi, PENDING qoladi.
        await _run(*_OUTBOX, 90, True)
        assert await _count() == 1, "PENDING ham o'chdi yoki yakuniylari qoldi"
        assert await _count("AND status = 'PENDING'") == 1
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(
                text(
                    "DELETE FROM notification_outbox WHERE recipient_user_id IN"
                    " (SELECT id FROM users WHERE corporate_email LIKE :u)"
                ),
                {"u": f"%{tag}@turin.uz"},
            )
            await db.execute(
                text("DELETE FROM users WHERE corporate_email LIKE :u"),
                {"u": f"%{tag}@turin.uz"},
            )
            await db.commit()


@pytest.mark.asyncio
async def test_prune_leaves_recent_rows() -> None:
    """Muddat ichidagi qator TEGILMAYDI."""
    from app.models.enums import NotificationChannel, OutboxStatus, UserLanguage
    from app.models.event import NotificationOutbox
    from app.models.user import User
    from scripts.prune import _OUTBOX, _run

    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            u = User(corporate_email=f"m25.r.{tag}@turin.uz", email_verified=True)
            db.add(u)
            await db.flush()
            db.add(
                NotificationOutbox(
                    channel=NotificationChannel.EMAIL, recipient_user_id=u.id,
                    template_key="notify.request_submitted",
                    dedup_key=f"m25r:{tag}", language=UserLanguage.UZ,
                    status=OutboxStatus.SENT,
                )
            )
            await db.commit()
            uid = u.id

        await _run(*_OUTBOX, 90, True)

        async with AsyncSessionLocal() as db:
            n = (
                await db.execute(
                    text(
                        "SELECT count(*) FROM notification_outbox"
                        " WHERE recipient_user_id = :u"
                    ),
                    {"u": str(uid)},
                )
            ).scalar_one()
        assert n == 1, "yangi qator o'chirildi"
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(
                text(
                    "DELETE FROM notification_outbox WHERE recipient_user_id IN"
                    " (SELECT id FROM users WHERE corporate_email LIKE :u)"
                ),
                {"u": f"%{tag}@turin.uz"},
            )
            await db.execute(
                text("DELETE FROM users WHERE corporate_email LIKE :u"),
                {"u": f"%{tag}@turin.uz"},
            )
            await db.commit()


def test_prune_refuses_status_events() -> None:
    """`status_events` tozalash bandi BO'LMASLIGI kerak.

    Konversiya hisoboti kogortani AYNAN shu jadvaldan hisoblaydi (joriy
    holatdan emas). Eski qatorlarni o'chirish TARIXIY hisobotlarni
    jimgina o'zgartirardi.
    """
    import inspect

    from scripts import prune

    src = inspect.getsource(prune)
    assert "DELETE FROM status_events" not in src
    # Va sabab operatorga AYTILADI — jim qoldirilmaydi.
    assert "status_events" in src
    assert "TOZALANMAYDI" in src


def test_audit_days_has_no_default() -> None:
    """`--audit-days` uchun standart qiymat BO'LMASLIGI kerak.

    Audit jurnalini o'chirish — tashkilot qarori (saqlash muddati),
    dasturchi qarori emas. Standart qiymat bo'lsa kimdir bilmasdan
    ishga tushirib, dalilni yo'q qilardi.
    """
    import inspect

    from scripts import prune

    src = inspect.getsource(prune)
    assert '"--audit-days"' in src
    idx = src.index('"--audit-days"')
    block = src[idx : idx + 300]
    assert "default=None" in block


@pytest.mark.asyncio
async def test_status_endpoint_reports_percent() -> None:
    """HTTP: `PROGRESS` holati foiz bilan qaytadi.

    Bu zanjir (`bind=True` -> `update_state` -> `AsyncResult.info` ->
    `percent`) unit testda ko'rinmaydi: uni faqat haqiqiy natija
    backend'i bilan tekshirish mumkin.

    `STARTED` ham tekshiriladi — `task_track_started=True` tufayli u
    HAQIQIY holat va ilgari javobda izohsiz qolardi.
    """
    import httpx

    from app.core.security import create_access_token
    from app.models.user import User
    from app.workers.celery_app import celery_app
    from app.workers.shortlisting_tasks import shortlist_job
    from main import app

    tag = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        from app.models.enums import UserRole

        officer = User(
            corporate_email=f"m25.s.{tag}@turin.uz", email_verified=True,
            role=UserRole.PLACEMENT_OFFICER,
        )
        db.add(officer)
        await db.commit()
        tok = create_access_token(str(officer.id), officer.role.value)

    tid = f"m25-{tag}"
    try:
        shortlist_job.update_state(
            task_id=tid, state="PROGRESS", meta={"done": 7, "total": 20}
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            h = {"Authorization": f"Bearer {tok}"}
            r = await c.get(f"/admin/shortlist-status/{tid}", headers=h)
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["state"] == "PROGRESS"
            assert body["done"] == 7 and body["total"] == 20
            assert body["percent"] == 35, body
            assert body["note"]

            # `total=0` — nomzod topilmadi: NOLGA BO'LINISH bo'lmasligi kerak.
            shortlist_job.update_state(
                task_id=tid, state="PROGRESS", meta={"done": 0, "total": 0}
            )
            z = await c.get(f"/admin/shortlist-status/{tid}", headers=h)
            assert z.status_code == 200
            assert z.json()["percent"] is None, "nolga bo'linish yuz berdi"

            shortlist_job.update_state(task_id=tid, state="STARTED", meta=None)
            st = await c.get(f"/admin/shortlist-status/{tid}", headers=h)
            assert st.json()["state"] == "STARTED"
            assert st.json()["note"], "STARTED izohsiz qoldi"
    finally:
        celery_app.backend.forget(tid)
        async with AsyncSessionLocal() as db:
            await db.execute(
                text("DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)"),
                {"u": f"%{tag}@turin.uz"},
            )
            await db.execute(
                text("DELETE FROM users WHERE corporate_email LIKE :u"),
                {"u": f"%{tag}@turin.uz"},
            )
            await db.commit()
