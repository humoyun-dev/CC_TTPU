"""AI xarajati — chaqiruvlar SONINI kamaytirish.

    docker compose run --rm api pytest -q tests/test_m31.py

KONTEKST: AI uchun alohida server yo'q, ya'ni bulutli xizmat ishlatiladi
va HAR CHAQIRUV pul turadi. Shuning uchun bu yerdagi testlar tezlikni
emas, CHAQIRUVLAR SONINI o'lchaydi.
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

import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402

from _helpers import program_id  # noqa: E402
from app.core import tokens  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.enums import EmploymentStatus  # noqa: E402
from app.models.student import Student  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import job_service, student_service  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        for q in (
            "DELETE FROM employment_surveys WHERE student_id IN (SELECT id FROM"
            " students WHERE user_id IN (SELECT id FROM users WHERE"
            " corporate_email LIKE :u))",
            "DELETE FROM students WHERE user_id IN (SELECT id FROM users WHERE"
            " corporate_email LIKE :u)",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM users WHERE corporate_email LIKE :u",
        ):
            await db.execute(text(q), {"u": f"%{tag}@turin.uz"})
        await db.commit()


class _Counting:
    """Chaqiruvlarni SANAYDIGAN soxta provayder."""

    def __init__(self):
        self.embeds = 0

    async def embed_text(self, text_: str):
        self.embeds += 1
        return [0.01] * 768


@pytest.mark.asyncio
async def test_unchanged_profile_does_not_pay_for_a_new_vector(monkeypatch) -> None:
    """Matn o'zgarmagan bo'lsa embedding QAYTA SO'RALMAYDI.

    Yozish yo'li har tahrirda belgi qo'yadi va u matn o'zgardimi yoki
    yo'qmi BILMAYDI. Talaba telefon raqamini o'zgartirsa ham vektor
    qayta so'ralardi — bulutli xizmatda bu to'g'ridan-to'g'ri pul.
    """
    from app.workers import embedding_tasks

    counter = _Counting()
    monkeypatch.setattr(student_service, "get_ai_provider", lambda: counter)
    monkeypatch.setattr(job_service, "get_ai_provider", lambda: counter)

    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            u = User(corporate_email=f"m31.{tag}@turin.uz", email_verified=True)
            db.add(u)
            await db.flush()
            st = await student_service.onboard(
                db, u,
                StudentOnboarding(
                    student_id_number=f"M31{tag}", first_name="A", last_name="B",
                    program_id=await program_id(db), current_gpa=3.4,
                    graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
                ),
            )
            await db.commit()
            sid = st.id

        await embedding_tasks._tick_once()
        first = counter.embeds
        assert first >= 1, "vektor umuman hisoblanmadi"

        # Vektorga KIRMAYDIGAN maydon o'zgardi (telefon).
        async with AsyncSessionLocal() as db:
            st = await db.get(Student, sid)
            st.phone_number = "+998901234567"
            student_service._refresh_embedding(st)
            await db.commit()

        res = await embedding_tasks._tick_once()
        assert counter.embeds == first, (
            f"matn o'zgarmagan bo'lsa ham {counter.embeds - first} ta chaqiruv ketdi"
        )
        assert res["skipped"] >= 1, "o'tkazib yuborish sanalmadi"

        async with AsyncSessionLocal() as db:
            st = await db.get(Student, sid)
            assert st.embedding_stale_at is None, "belgi tozalanmadi"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_changed_profile_still_pays_once(monkeypatch) -> None:
    """Matn O'ZGARSA vektor qayta hisoblanadi — kesh soxta tejamkorlik qilmaydi."""
    from app.workers import embedding_tasks

    counter = _Counting()
    monkeypatch.setattr(student_service, "get_ai_provider", lambda: counter)
    monkeypatch.setattr(job_service, "get_ai_provider", lambda: counter)

    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            u = User(corporate_email=f"m31.{tag}@turin.uz", email_verified=True)
            db.add(u)
            await db.flush()
            st = await student_service.onboard(
                db, u,
                StudentOnboarding(
                    student_id_number=f"M31{tag}", first_name="A", last_name="B",
                    program_id=await program_id(db), current_gpa=3.4,
                    graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
                ),
            )
            await db.commit()
            sid = st.id

        await embedding_tasks._tick_once()
        first = counter.embeds

        # Bio — vektorga KIRADI.
        async with AsyncSessionLocal() as db:
            st = await db.get(Student, sid)
            st.bio = "Mexatronika bo'yicha loyihalar qildim"
            student_service._refresh_embedding(st)
            await db.commit()

        await embedding_tasks._tick_once()
        assert counter.embeds == first + 1, "matn o'zgardi, lekin qayta hisoblanmadi"
    finally:
        await _purge(tag)


def test_shortlist_reuses_a_score_when_context_is_unchanged() -> None:
    """Kontekst izi MOS kelsa LLM'ga chiqilmaydi.

    Bitta saralash `top_n` × prefiltr ko'paytuvchisi = 30 ta chaqiruv.
    Xodim vakansiyani bir oz tahrirlab qayta ishga tushirsa yana 30 ta —
    garchi nomzodlarning ko'pchiligi uchun kontekst o'zgarmagan bo'lsa
    ham.
    """
    from app.workers.shortlisting_tasks import _context_hash

    job_ctx = {"title": "Muhandis", "required_skills": ["Python"]}
    cand_a = {"program": "Mexatronika", "current_gpa": 3.5}
    cand_b = {"program": "Mexatronika", "current_gpa": 3.6}

    # Bir xil kontekst -> bir xil iz (kesh ishlaydi).
    assert _context_hash(job_ctx, cand_a) == _context_hash(dict(job_ctx), dict(cand_a))
    # NOMZOD o'zgardi -> boshqa iz.
    assert _context_hash(job_ctx, cand_a) != _context_hash(job_ctx, cand_b)
    # VAKANSIYA o'zgardi -> boshqa iz. Faqat nomzodni izlash YETARLI EMAS:
    # xodim talablarni tahrirlasa baho ham o'zgarishi kerak.
    assert _context_hash(job_ctx, cand_a) != _context_hash(
        {**job_ctx, "required_skills": ["Python", "CAD"]}, cand_a
    )


@pytest.mark.asyncio
async def test_failed_score_is_not_cached(monkeypatch) -> None:
    """AI javob bermagan nomzodda iz YOZILMAYDI.

    Aks holda kesh uni abadiy "hisoblangan" deb qoldirar va keyingi
    saralashda qayta urinish BO'LMASDI — nomzod doimo bahosiz qolardi.
    """
    from app.workers import shortlisting_tasks as st

    class _Down:
        async def score_candidate(self, **kw):
            raise RuntimeError("xizmat javob bermadi")

    monkeypatch.setattr(st, "get_ai_provider", lambda: _Down())

    from tests.test_m25 import _fake_job, _fake_student  # naqsh qayta ishlatiladi

    out = await st._score_candidates([_fake_student(0)], _fake_job(), "uz")
    student, semantic, reasoning, digest = out[0]
    assert semantic is None
    # Iz QAYTADI (hisoblangan), lekin `run_shortlist` uni FAQAT baho
    # bo'lganda keshga yozadi — manbadagi shart shuni qulflaydi.
    assert digest, "iz umuman hisoblanmadi"

    import inspect

    src = inspect.getsource(st.run_shortlist)
    assert "if semantic is None:\n                continue" in src, (
        "keshga yozishdan oldin baho borligi tekshirilmayapti"
    )


# ── Kunlik chegara ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_daily_limit_stops_spending(monkeypatch) -> None:
    """Chegaradan oshgan chaqiruv RAD ETILADI.

    Kod xatosi yoki qaytarilib turgan worker bir kechada oylik byudjetni
    yoqib yuborishi mumkin. Chegara aynan shundan himoya qiladi.
    """
    from app.ai_pipeline import budget
    from app.core import tokens
    from app.core.config import settings

    monkeypatch.setattr(settings, "AI_DAILY_CALL_LIMIT", 2)
    key = f"{budget._PREFIX}{budget._today()}"
    r = tokens.client()
    await r.delete(key, f"{key}:embed_text")
    try:
        await budget._spend("embed_text")
        await budget._spend("embed_text")
        with pytest.raises(budget.AIBudgetExceeded):
            await budget._spend("embed_text")

        use = await budget.usage()
        assert use["ishlatilgan"] >= 3, use
        assert use["usullar"]["embed_text"] >= 3
        # Chegara yaqinlashgani OLDINDAN ko'rinadi.
        assert use["needs_attention"] == 1
    finally:
        await r.delete(key, f"{key}:embed_text")


@pytest.mark.asyncio
async def test_zero_limit_means_unlimited(monkeypatch) -> None:
    """`0` — cheksiz (development). Sanoq ham yuritilmaydi."""
    from app.ai_pipeline import budget
    from app.core.config import settings

    monkeypatch.setattr(settings, "AI_DAILY_CALL_LIMIT", 0)
    for _ in range(5):
        await budget._spend("chat")   # xato KO'TARILMAYDI


@pytest.mark.asyncio
async def test_budget_error_degrades_instead_of_breaking(monkeypatch) -> None:
    """Chegara tizimni TO'XTATMAYDI — sifat pasayadi.

    `_safe_embed` xatoni yutadi va `None` qaytaradi, ya'ni qator navbatda
    qoladi va ertaga qayta urinadi. Byudjet tugaganda ishlamay qolgandan
    ko'ra sekinroq ishlagan yaxshi.
    """
    from app.ai_pipeline.budget import AIBudgetExceeded

    class _Broke:
        async def embed_text(self, text_: str):
            raise AIBudgetExceeded("chegara")

    monkeypatch.setattr(student_service, "get_ai_provider", lambda: _Broke())
    assert await student_service._safe_embed("matn") is None
