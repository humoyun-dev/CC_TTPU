"""To'liq o'qish va sinov topilmalari (2026-10-04).

    docker compose exec -T api python -m pytest -q tests/test_m43.py

Loyiha qatorma-qator o'qilganda tasdiqlangan oltita nuqson — har biri
uchun bitta qo'riqchi.
"""
from __future__ import annotations

import os
import sys
import uuid
from datetime import UTC, datetime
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

from _helpers import dispatcher, program_id  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.enums import DocType, EmploymentStatus, UserLanguage  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.schemas.survey import SurveyIn  # noqa: E402
from app.services import report_service, student_service, survey_service  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core import tokens
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


# ── 1. Ish joyi: hech kim ishlata olmaydigan "assign" amali ──────────────

def test_workbench_bulk_has_no_unreachable_assign_action() -> None:
    """Ommaviy `assign` HECH KIMGA ochilmas edi.

    Endpoint `REQUEST_REVIEW` (faqat koordinator) talab qilardi, `assign`
    esa `STAFF_TASK_ASSIGN` (faqat rahbar): ikki ruxsat hech bir rolda
    birga yo'q, ya'ni amal har doim 403 berardi. UI uni hech qachon
    taklif qilmagan; rahbar arizani `/admin/requests/{id}/assign` orqali
    biriktiradi (qaror R). O'lik amal API'da va'da bo'lib turmasin.
    """
    from pydantic import ValidationError

    from app.api.v1.endpoints.workbench import BulkIn

    with pytest.raises(ValidationError):
        BulkIn(ids=[uuid.uuid4()], action="assign", assigned_to=uuid.uuid4())
    assert BulkIn(ids=[uuid.uuid4()], action="claim").action == "claim"


# ── 2. CV: aloqa ma'lumoti `raw` orqali bazaga tushmasin ─────────────────

@pytest.mark.asyncio
async def test_cv_contacts_are_not_stored_via_raw_model_answer(monkeypatch) -> None:
    """`emails`/`phones` tozalanardi, lekin `raw` (modelning xom javobi)
    ularni `ai_extracted_data` ga baribir olib kirardi — siyosat (reja §13)
    "aloqa ma'lumoti saqlanmaydi" deydi.
    """
    from app.ai_pipeline.schemas import ResumeParseResult
    from app.workers import verification_tasks as vt

    answer = {
        "full_name": "Dilnoza Rahimova",
        "emails": ["dilnoza.rahimova@gmail.com"],
        "phones": ["+998 90 123 45 67"],
        "skills": ["Python", "AutoCAD"],
        "ats_score": 91.0,
    }

    class _Provider:
        async def parse_resume(self, **_kw):
            return ResumeParseResult(**answer, raw=dict(answer))

    monkeypatch.setattr(vt, "get_ai_provider", lambda: _Provider())
    monkeypatch.setattr(vt.storage, "get_document_bytes", lambda key: b"%PDF-1.4")
    doc = SimpleNamespace(
        id=uuid.uuid4(), file_path="cv/x.pdf", content_type="application/pdf",
        doc_type=DocType.RESUME_CV,
    )
    out = await vt._analyze(doc, SimpleNamespace(first_name="Dilnoza", last_name="Rahimova"), "UZ")

    blob = repr(out.extracted)
    assert "dilnoza.rahimova@gmail.com" not in blob, out.extracted
    assert "123 45 67" not in blob, out.extracted
    assert out.new_skills == ["Python", "AutoCAD"], "ko'nikmalar yo'qolmasligi kerak"


# ── 3. Hisobot: o'zini o'zi band qilgan talaba ham band ──────────────────

@pytest.mark.asyncio
async def test_students_report_counts_self_employed_as_employed() -> None:
    """Anketa (0022) `SELF_EMPLOYED` yozadi, hisobot esa faqat `EMPLOYED`
    ni sanardi — o'z ishini yuritayotgan talaba bandlik ulushidan tushardi.
    """
    tag = uuid.uuid4().hex[:8]
    # Shu testgagina tegishli bitiruv yili — guruh boshqa testlar qoldig'idan toza.
    year = 2061 + int(tag, 16) % 40
    try:
        async with AsyncSessionLocal() as db:
            for i, status in enumerate((EmploymentStatus.EMPLOYED, EmploymentStatus.SELF_EMPLOYED)):
                u = User(corporate_email=f"m43.s{i}.{tag}@turin.uz", email_verified=True)
                db.add(u)
                await db.flush()
                st = await student_service.onboard(db, u, StudentOnboarding(
                    student_id_number=f"M43{i}{tag}", first_name="Aziz", last_name="Karimov",
                    program_id=await program_id(db), current_gpa=3.0, graduation_year=year,
                    employment_status=EmploymentStatus.SEEKING,
                ))
                await survey_service.record(db, st.id, SurveyIn(
                    status=status, company_name="Usta Servis", position="Muhandis",
                ))
            await db.commit()

        async with AsyncSessionLocal() as db:
            rep = await report_service.students_report(db, group_by="graduation_year")
        row = next(r for r in rep["rows"] if r["label"] == str(year))
        assert row["students"] == 2, row
        assert row["employed"] == 2, row
        assert row["employment_rate_pct"] == 100.0, row
    finally:
        u = f"m43.s_.{tag}@turin.uz"
        async with AsyncSessionLocal() as db:
            for q in (
                "DELETE FROM employment_surveys WHERE student_id IN (SELECT id FROM students"
                " WHERE user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u))",
                "DELETE FROM students WHERE user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)",
                "DELETE FROM users WHERE corporate_email LIKE :u",
            ):
                await db.execute(text(q), {"u": u})
            await db.commit()


# ── 4. Bot: menyu tugmasi qoralama javobi EMAS ───────────────────────────

def _bot():
    from aiogram import Bot
    from aiogram.client.session.base import BaseSession
    from aiogram.methods import SendMessage
    from aiogram.types import Chat, Message

    class RecSession(BaseSession):
        def __init__(self):
            super().__init__()
            self.sent: list = []

        async def make_request(self, bot, method, timeout=None):
            self.sent.append(method)
            if isinstance(method, SendMessage):
                return Message(
                    message_id=len(self.sent) + 100, date=datetime.now(UTC),
                    chat=Chat(id=method.chat_id, type="private"), text=method.text,
                )
            return True

        async def stream_content(self, *a, **kw):  # pragma: no cover
            raise NotImplementedError

        async def close(self):
            return None

    return Bot(token="42:TEST", session=RecSession())


async def _feed(monkeypatch, state, data: dict, text_: str):
    """Haqiqiy dispetcher orqali bitta matnli xabar (router tartibi ham sinovda)."""
    from aiogram.fsm.storage.base import StorageKey
    from aiogram.fsm.storage.memory import MemoryStorage
    from aiogram.types import Chat, Message, Update
    from aiogram.types import User as TgUser

    dp = dispatcher()
    storage = MemoryStorage()
    monkeypatch.setattr(dp.fsm, "storage", storage)
    uid = 7_700_000_000 + int(uuid.uuid4().hex[:6], 16)
    key = StorageKey(bot_id=42, chat_id=uid, user_id=uid)
    await storage.set_state(key, state)
    # `verified` — VerifiedOnly darvozasi backendga so'rov yubormasin.
    await storage.set_data(key, {"language": "UZ", "verified": True, **data})
    bot = _bot()
    await dp.feed_update(bot, Update(update_id=1, message=Message(
        message_id=5, date=datetime.now(UTC), chat=Chat(id=uid, type="private"),
        from_user=TgUser(id=uid, is_bot=False, first_name="Dilnoza"), text=text_,
    )))
    return bot.session.sent, await storage.get_state(key)


@pytest.mark.asyncio
async def test_menu_button_during_request_draft_is_not_saved_as_answer(monkeypatch) -> None:
    """Qoralama to'ldirilayotganda "💼 Vakansiyalar" bosilsa — vakansiyalar
    ochiladi, tugma matni `interests` javobi bo'lib saqlanmaydi.

    `take_text` holatdagi HAR matnni olardi va `requests` routeri
    `actions` dan oldin ulanadi: menyu amali umuman ishlamasdi. Qoralama
    serverda qoladi ("Ariza berish" uni davom ettiradi), savolning
    tugmalari esa ekranda osilib qolmaydi.
    """
    from aiogram.methods import EditMessageReplyMarkup

    from app.bot import api_client
    from app.bot.handlers.requests import ReqFlow
    from app.bot.texts import menu_label

    saved, jobs_asked = [], []
    rid = str(uuid.uuid4())

    async def fake_save(tg, request_id, patch):
        saved.append(patch)
        # Server javobi shakli (`RequestDraftOut`) — keyingi savol bilan.
        return {"request_id": request_id, "next_field": "work_mode", "missing": [], "draft_data": patch}

    async def fake_jobs(tg):
        jobs_asked.append(tg)
        return []

    monkeypatch.setattr(api_client, "save_draft", fake_save)
    monkeypatch.setattr(api_client, "get_jobs", fake_jobs)

    sent, state = await _feed(
        monkeypatch, ReqFlow.answering,
        {"request_id": rid, "next_field": "interests", "prompt_id": 77},
        menu_label("menu.jobs", "UZ"),
    )
    assert saved == [], f"menyu tugmasi javob bo'lib saqlandi: {saved}"
    assert jobs_asked, "menyu amali ishlamadi"
    assert any(
        isinstance(m, EditMessageReplyMarkup) and m.message_id == 77 for m in sent
    ), "qoralama savolining tugmalari ekranda qoldi"
    assert state is None, "qoralama holati yopilmadi"


@pytest.mark.asyncio
async def test_menu_button_during_ai_chat_is_not_sent_to_ai(monkeypatch) -> None:
    """Suhbat rejimida "🌐 Til" bosilsa — til menyusi chiqadi, AI'ga ketmaydi."""
    from app.bot import api_client
    from app.bot.handlers.actions import ChatFlow
    from app.bot.texts import menu_label

    chat = []

    async def fake_chat(tg, history):
        chat.append(history)
        return {"reply": "javob", "sources": []}

    monkeypatch.setattr(api_client, "assistant_chat", fake_chat)
    sent, _ = await _feed(
        monkeypatch, ChatFlow.active, {"history": []}, menu_label("menu.language", "UZ"),
    )
    assert chat == [], "menyu tugmasi AI suhbatiga yuborildi"
    assert any(getattr(m, "text", "") == "Til / Язык / Language:" for m in sent)


# ── 5. Outbox: `@` bilan boshlangan ERKIN matn kalit emas ────────────────

def test_free_text_starting_with_at_sign_is_delivered_verbatim() -> None:
    """Xodim xabari "@guruh, ..." bilan boshlansa render uni tarjima kaliti
    deb o'qib, topolmay `None` qaytarardi — xabar FAILED bo'lardi.
    """
    from app.services.outbox_service import render

    msg = "@guruh, ertaga soat 10:00 da yig'ilish bo'ladi"
    out = render("notify.staff_message", UserLanguage.UZ, {"text": msg})
    assert out is not None and msg in out
    assert render("notify.staff_message", UserLanguage.UZ, {"text": "@Alisher"}) is not None
    # Haqiqiy kalit avvalgidek tarjima qilinadi, yo'q kalit avvalgidek yiqiladi.
    ok = render("notify.doc_rejected", UserLanguage.UZ, {"doc_type": "@doctype.RESUME_CV", "reason": "—"})
    assert ok is not None and "rezyume" in ok
    assert render("notify.doc_rejected", UserLanguage.UZ, {"doc_type": "@doctype.YOQ_TUR", "reason": "—"}) is None


# ── 6. CSV: talaba kiritgan matn Excel formulasi bo'lib bajarilmasin ─────

def test_csv_cells_cannot_become_excel_formulas() -> None:
    from app.api.v1.endpoints.reports import _csv_bytes

    body = _csv_bytes(
        [("izoh", "sinov")], ("first_name", "phone_number", "gpa"),
        [
            {"first_name": '=HYPERLINK("http://evil.example","x")', "phone_number": "+998901234567", "gpa": -1},
            {"first_name": "@SUM(A1)", "phone_number": "+998 (90) 123-45-67", "gpa": 3.5},
            {"first_name": "-2+3+cmd|' /C calc'!A0", "phone_number": None, "gpa": None},
        ],
    ).decode("utf-8-sig")
    assert "'=HYPERLINK" in body and "'@SUM" in body and "'-2+3+cmd" in body, body
    # Telefon raqami va sonlar buzilmaydi.
    assert ",+998901234567," in body and ",+998 (90) 123-45-67," in body, body
    assert ",-1\r\n" in body, body
