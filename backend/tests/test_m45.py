"""Ikkinchi bosqich topilmalari: bot HTML, tugmalar, worker'lar, skriptlar (2026-10-04).

    docker compose exec -T api python -m pytest -q tests/test_m45.py

Loyiha qatorma-qator o'qilganda tasdiqlangan nuqsonlar (B2–B14) — har biri
uchun bitta qo'riqchi.
"""
from __future__ import annotations

import asyncio
import os
import re
import subprocess
import sys
import uuid
from datetime import UTC, datetime, timedelta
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
from app.core.i18n import t as tr  # noqa: E402
from app.models.enums import DocStatus, DocType, EmploymentStatus  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import student_service  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core import tokens
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


# ── Bot: haqiqiy dispetcher orqali ───────────────────────────────────────

def _bot(fail_edits: bool = False):
    from aiogram import Bot
    from aiogram.client.session.base import BaseSession
    from aiogram.exceptions import TelegramBadRequest
    from aiogram.methods import EditMessageReplyMarkup, EditMessageText, SendMessage
    from aiogram.types import Chat, Message

    class RecSession(BaseSession):
        def __init__(self):
            super().__init__()
            self.sent: list = []

        async def make_request(self, bot, method, timeout=None):
            self.sent.append(method)
            if fail_edits and isinstance(method, (EditMessageReplyMarkup, EditMessageText)):
                # Telegram 48 soatdan eski xabarni tahrirlashni rad etadi.
                raise TelegramBadRequest(method=method, message="Bad Request: message can't be edited")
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


async def _run(monkeypatch, state, data: dict, *, text_: str | None = None,
               cb: str | None = None, cb_text: str = "Savol", fail_edits: bool = False):
    """Bitta yangilanish (matn yoki tugma) — router tartibi va middleware bilan."""
    from aiogram.fsm.storage.base import StorageKey
    from aiogram.fsm.storage.memory import MemoryStorage
    from aiogram.types import (
        CallbackQuery,
        Chat,
        InlineKeyboardButton,
        InlineKeyboardMarkup,
        Message,
        Update,
    )
    from aiogram.types import User as TgUser

    dp = dispatcher()
    storage = MemoryStorage()
    monkeypatch.setattr(dp.fsm, "storage", storage)
    uid = 7_700_000_000 + int(uuid.uuid4().hex[:6], 16)
    key = StorageKey(bot_id=42, chat_id=uid, user_id=uid)
    await storage.set_state(key, state)
    # `verified` — VerifiedOnly darvozasi backendga so'rov yubormasin.
    await storage.set_data(key, {"language": "UZ", "verified": True, **data})
    bot = _bot(fail_edits)
    chat = Chat(id=uid, type="private")
    user = TgUser(id=uid, is_bot=False, first_name="Dilnoza")
    if cb is None:
        upd = Update(update_id=1, message=Message(
            message_id=5, date=datetime.now(UTC), chat=chat, from_user=user, text=text_,
        ))
    else:
        shown = Message(
            message_id=9, date=datetime.now(UTC), chat=chat, text=cb_text,
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Ha", callback_data=cb)]]
            ),
        )
        upd = Update(update_id=1, callback_query=CallbackQuery(
            id="1", from_user=user, chat_instance="ci", data=cb, message=shown,
        ))
    await dp.feed_update(bot, upd)
    return bot.session.sent, await storage.get_state(key), await storage.get_data(key)


def _texts(sent) -> list:
    from aiogram.methods import SendMessage

    return [m for m in sent if isinstance(m, SendMessage)]


# Telegram HTML: faqat ruxsat etilgan teglar va to'rtta entity. Qolgan har
# qanday `<`, `>` yoki `&` — "can't parse entities", butun xabar rad etiladi.
_TAG = re.compile(r"</?(?:b|i|u|s|code|pre|a)(?:\s[^<>]*)?>")
_ENTITY = re.compile(r"&(?:amp|lt|gt|quot|#\d+);")


def _bad_html(s: str) -> bool:
    rest = _ENTITY.sub("", _TAG.sub("", s))
    return any(ch in rest for ch in "<>&")


_HOSTILE = "R&D <Lab>"


@pytest.mark.asyncio
async def test_backend_text_is_html_escaped_in_bot_messages(monkeypatch) -> None:
    """B3: bot `parse_mode=HTML` da, backend/talaba matni esa xom qo'yilardi.

    "Johnson & Johnson" korxonasi yoki "R&D <Lab>" lavozimi Telegram'da
    BUTUN xabarni yiqitardi — talaba vakansiya ro'yxatini umuman ko'rmasdi.
    Ariza turi va holati esa xom enum ("JOB", "CLOSED") bo'lib chiqardi.
    """
    from app.bot import api_client
    from app.bot.texts import menu_label

    job_id = str(uuid.uuid4())
    fakes = {
        "get_jobs": [{
            "id": job_id, "title": _HOSTILE, "company_name": "Johnson & Johnson",
            "target_program": {"name_uz": "Muhandislik <IT>"}, "min_gpa": 3.0,
            "description": "Talab: GPA >= 3 & ingliz tili B2",
        }],
        "get_applications": [{
            "id": str(uuid.uuid4()), "job_title": _HOSTILE, "company_name": "Johnson & Johnson",
            "candidacy_status": "INVITED", "match_score": 81,
        }],
        "pending_followups": [{
            "token": "t" * 22, "stage": "CONTACT", "company": "Johnson & Johnson", "position": _HOSTILE,
        }],
        "my_consents": [{
            "id": str(uuid.uuid4()), "revoked_at": None, "job_id": job_id,
            "job_title": _HOSTILE, "company_name": "Johnson & Johnson",
        }],
        "get_documents": [{
            "id": str(uuid.uuid4()), "doc_type": "RESUME_CV", "status": "REJECTED",
            "review_notes": "Ism mos emas: <Aziz> & <Karimov>",
        }],
        "my_requests": [{
            "type": "JOB", "status": "CLOSED", "staff_reply": "Rahmat <3",
            "closure_reason": "A&B korxonasiga ishga olindi",
        }],
    }
    for name, value in fakes.items():
        async def fake(tg, *_a, _v=value, **_kw):
            return _v
        monkeypatch.setattr(api_client, name, fake)

    texts: list[str] = []
    for key in ("menu.jobs", "menu.applications", "menu.followups", "menu.consents",
                "menu.documents", "menu.my_requests"):
        sent, _, _ = await _run(monkeypatch, None, {}, text_=menu_label(key, "UZ"))
        texts += [m.text for m in _texts(sent)]

    bad = [s for s in texts if _bad_html(s)]
    assert not bad, bad
    joined = "\n".join(texts)
    assert "R&amp;D &lt;Lab&gt;" in joined and "Johnson &amp; Johnson" in joined, joined
    assert "JOB" not in joined and "CLOSED" not in joined, joined
    assert tr("request.type.JOB", "UZ") in joined
    assert tr("request.status.CLOSED", "UZ") in joined


@pytest.mark.asyncio
async def test_language_change_updates_cache_and_menu(monkeypatch) -> None:
    """B2: til o'zgargach javob va menyu YANGI tilda bo'lsin.

    `lang_of` avval FSM keshini o'qiydi — kesh yangilanmasa keyingi har
    javob eski tilda kelardi, menyu tugmalari ham eskicha qolardi.
    """
    from aiogram.types import ReplyKeyboardMarkup

    from app.bot import api_client
    from app.bot.texts import menu_label

    async def fake_set(tg, code):
        return None

    monkeypatch.setattr(api_client, "set_language", fake_set)
    sent, _, data = await _run(monkeypatch, None, {}, cb="lang:RU", cb_text="Til / Язык / Language:")
    assert data["language"] == "RU", data
    last = _texts(sent)[-1]
    assert last.text == tr("bot.lang_set", "RU")
    assert isinstance(last.reply_markup, ReplyKeyboardMarkup), last.reply_markup
    assert last.reply_markup.keyboard[0][0].text == menu_label("menu.request", "RU")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("cb", "api_name", "reply_key"),
    [
        ("fu:y:" + "t" * 22, "answer_followup", "followup.answer_saved"),
        ("crev:" + str(uuid.uuid4()), "revoke_consent", "consent.revoked"),
        ("cons:n:" + str(uuid.uuid4()), "respond_consent", "consent.declined"),
    ],
)
async def test_confirmation_is_sent_even_if_buttons_cannot_be_removed(
    monkeypatch, cb, api_name, reply_key
) -> None:
    """B4: amal backendda BAJARILDI, keyin tugmani olib tashlash yiqilsa
    (eski xabar) tasdiq yuborilmasdi — talaba javobi qabul qilinganini
    bilmay qayta bosardi."""
    from app.bot import api_client

    async def ok(*_a, **_kw):
        return {}

    monkeypatch.setattr(api_client, api_name, ok)
    sent, _, _ = await _run(monkeypatch, None, {}, cb=cb, fail_edits=True)
    assert any(m.text == tr(reply_key, "UZ") for m in _texts(sent)), [m.text for m in _texts(sent)]


@pytest.mark.asyncio
async def test_rejected_draft_answer_asks_the_question_again(monkeypatch) -> None:
    """B6: server javobni rad etsa savol QAYTA beriladi.

    Ilgari savol tugmalari allaqachon olingan, xato matni chiqib, oqim
    to'xtardi — talaba «O'tkazib yuborish» tugmasiz qolardi.
    """
    from app.bot import api_client
    from app.bot.handlers.requests import ReqFlow

    async def fake_save(tg, request_id, patch):
        raise api_client.BackendError(422, "Sana noto'g'ri, iltimos qaytadan kiriting.")

    monkeypatch.setattr(api_client, "save_draft", fake_save)
    sent, state, _ = await _run(
        monkeypatch, ReqFlow.answering,
        {"request_id": str(uuid.uuid4()), "next_field": "available_from", "prompt_id": 77},
        text_="ertaga",
    )
    last = _texts(sent)[-1]
    assert last.text == tr("req.ask_available_from", "UZ"), [m.text for m in _texts(sent)]
    assert last.reply_markup is not None, "o'tkazib yuborish tugmasi qaytmadi"
    assert state == ReqFlow.answering.state


@pytest.mark.asyncio
async def test_rejected_suggestion_brings_skip_button_back(monkeypatch) -> None:
    """B5: `suggestion` matnli VA o'tkazib yuboriladigan qadam. Javob rad
    etilsa savol qayta berilmasdi — «O'tkazib yuborish» tugmasi yo'qolib,
    talaba anketani tugata olmasdi (faqat to'g'ri matn bilan)."""
    from app.bot import api_client
    from app.bot.handlers.registration import Reg

    async def fake_answer(tg, step, value):
        raise api_client.BackendError(422, "Matn juda uzun, iltimos qisqartiring.")

    async def fake_status(tg):
        return {"step": "suggestion", "answers": {}, "completed": False, "verified": True}

    monkeypatch.setattr(api_client, "registration_answer", fake_answer)
    monkeypatch.setattr(api_client, "registration_status", fake_status)
    sent, _, _ = await _run(monkeypatch, Reg.flow, {"step": "suggestion", "prompt_id": 77}, text_="x" * 300)
    last = _texts(sent)[-1]
    assert last.text == tr("rf.ask.suggestion", "UZ"), [m.text for m in _texts(sent)]
    assert last.reply_markup is not None, "o'tkazib yuborish tugmasi qaytmadi"


# ── Worker'lar ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_followup_tick_survives_a_database_error(monkeypatch) -> None:
    """B7: vazifada DB xatosi bo'lsa sessiya "rollback kutmoqda" holatida
    qolardi va `commit()` `PendingRollbackError` bilan BUTUN tikni o'ldirardi
    — qolgan savollar ham, eskalatsiya ham bajarilmasdi."""
    from app.models.enums import FollowUpStage
    from app.models.placement import FollowUpTask
    from app.services import followup_service, hiring_service
    from app.workers import followup_tasks as ft

    poison = SimpleNamespace(id=uuid.uuid4(), attempt=0, stage=FollowUpStage.CONTACT, next_send_at=None)
    calls: list[int] = []

    async def fake_due(db, *, now=None, limit=100):
        calls.append(1)
        return [poison] if len(calls) == 1 else []

    async def failing_send(db, task, *, now=None):
        # Flush xatosi (FK buzilishi) — sessiya rollback talab qiladi.
        db.add(FollowUpTask(candidacy_id=uuid.uuid4(), stage=FollowUpStage.CONTACT))
        await db.flush()

    async def nothing(now):
        return {}

    async def no_reminders(db, now):
        return 0

    monkeypatch.setattr(followup_service, "due_tasks", fake_due)
    monkeypatch.setattr(followup_service, "send_question", failing_send)
    monkeypatch.setattr(ft, "_escalate_overdue", nothing)
    monkeypatch.setattr(ft, "_remind_overdue_requests", nothing)
    monkeypatch.setattr(hiring_service, "remind_upcoming", no_reminders)

    out = await ft._tick_once()
    assert out["skipped"] == 1, out


def test_email_row_without_address_is_skipped_not_retried() -> None:
    """B8: pochtasi yo'q (0017 dan keyin odatiy) foydalanuvchiga EMAIL qatori
    6 marta "yuborilib" FAILED bo'lardi — jurnalda yolg'on "SMTP ishlamadi"."""
    from app.models.enums import NotificationChannel
    from app.workers.notification_tasks import _unavailable_channel

    row = SimpleNamespace(channel=NotificationChannel.EMAIL)
    assert _unavailable_channel(row, SimpleNamespace(telegram_id=1, corporate_email=None))
    assert _unavailable_channel(row, SimpleNamespace(telegram_id=None, corporate_email="a@turin.uz")) is None


@pytest.mark.asyncio
async def test_stuck_pending_document_is_requeued(monkeypatch) -> None:
    """B9: yuklashdan keyin `.delay()` yiqilsa (broker vaqtincha yo'q) xato
    yutilardi va hujjat ABADIY `PENDING` qolardi — hech kim qayta navbatga
    qo'ymasdi, xodim navbatida ham ko'rinmasdi."""
    from app.models.document import StudentDocument
    from app.workers import verification_tasks as vt

    tag = uuid.uuid4().hex[:8]
    queued: list[str] = []
    monkeypatch.setattr(vt.verify_document, "delay", lambda doc_id: queued.append(doc_id))
    email = f"m45.d.{tag}@turin.uz"
    try:
        async with AsyncSessionLocal() as db:
            u = User(corporate_email=email, email_verified=True)
            db.add(u)
            await db.flush()
            st = await student_service.onboard(db, u, StudentOnboarding(
                student_id_number=f"M45{tag}", first_name="Aziz", last_name="Karimov",
                program_id=await program_id(db), current_gpa=3.0, graduation_year=2027,
                employment_status=EmploymentStatus.SEEKING,
            ))
            docs = [
                StudentDocument(
                    student_id=st.id, doc_type=DocType.RESUME_CV, file_path=f"docs/{tag}/{i}.pdf",
                    file_hash=f"{tag}{i}".ljust(64, "0"), content_type="application/pdf",
                    created_at=datetime.now(UTC) - age,
                )
                for i, age in enumerate((timedelta(hours=2), timedelta(minutes=1), timedelta(days=2)))
            ]
            db.add_all(docs)
            await db.flush()
            stale, fresh, ancient = (str(d.id) for d in docs)
            assert all(d.status is DocStatus.PENDING for d in docs)
            await db.commit()

        await vt._requeue_stale_pending()
        assert stale in queued, "osilib qolgan hujjat qayta navbatga qo'yilmadi"
        assert fresh not in queued, "yangi hujjat (worker hali olmagan) takror navbatga tushdi"
        # Bir kundan eski PENDING — "zaharli" hujjat: har tikda AI chaqirmasin,
        # xodim navbatiga o'tadi (NEEDS_REVIEW).
        assert ancient not in queued, "eski hujjat har tikda qayta AI'ga ketmoqda"
        async with AsyncSessionLocal() as db:
            doc = await db.get(StudentDocument, uuid.UUID(ancient))
            assert doc.status is DocStatus.NEEDS_REVIEW, doc.status
    finally:
        async with AsyncSessionLocal() as db:
            for q in (
                *(
                    f"DELETE FROM {table} WHERE student_id IN (SELECT id FROM students"
                    " WHERE user_id IN (SELECT id FROM users WHERE corporate_email = :e))"
                    for table in ("student_documents", "employment_surveys")
                ),
                "DELETE FROM students WHERE user_id IN (SELECT id FROM users WHERE corporate_email = :e)",
                "DELETE FROM users WHERE corporate_email = :e",
            ):
                await db.execute(text(q), {"e": email})
            await db.commit()


@pytest.mark.asyncio
async def test_ai_error_does_not_store_model_output(monkeypatch) -> None:
    """B12: pydantic xatosining matni `input_value` — modelning javobini —
    o'z ichiga oladi. U `ai_extracted_data["error"]` ga yozilib CV
    kontaktlarini bazaga olib kirardi (reja §13)."""
    from app.ai_pipeline.schemas import ResumeParseResult
    from app.workers import verification_tasks as vt

    class _Provider:
        async def parse_resume(self, **_kw):
            return ResumeParseResult.model_validate(
                {"ats_score": "dilnoza.rahimova@gmail.com, +998 90 123 45 67"}
            )

    monkeypatch.setattr(vt, "get_ai_provider", lambda: _Provider())
    monkeypatch.setattr(vt.storage, "get_document_bytes", lambda key: b"%PDF-1.4")
    doc = SimpleNamespace(
        id=uuid.uuid4(), file_path="cv/x.pdf", content_type="application/pdf",
        doc_type=DocType.RESUME_CV,
    )
    out = await vt._analyze(doc, SimpleNamespace(first_name="Dilnoza", last_name="Rahimova"), "UZ")
    assert out.status is DocStatus.NEEDS_REVIEW
    blob = repr(out.extracted)
    assert "dilnoza.rahimova" not in blob and "123 45 67" not in blob, blob
    assert "ValidationError" in blob, blob


# ── Skriptlar ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_orphan_sweeps_skip_objects_still_being_uploaded(monkeypatch) -> None:
    """B10: yuklashda fayl AVVAL omborga, qator KEYIN DB'ga yoziladi. Shu
    oraliqda ishlagan tozalash yangi faylni "yetim" deb o'chirardi — talaba
    hujjati qatori bor, fayli yo'q bo'lib qolardi."""
    from app.core import storage
    from scripts import prune, reconcile_minio

    now = datetime.now(UTC)
    objs = [
        SimpleNamespace(object_name=f"yetim/{uuid.uuid4().hex}/eski.pdf", last_modified=now - timedelta(hours=3)),
        SimpleNamespace(object_name=f"yetim/{uuid.uuid4().hex}/yangi.pdf", last_modified=now - timedelta(minutes=5)),
    ]
    removed: list[str] = []
    monkeypatch.setattr(storage._client, "list_objects", lambda *a, **kw: list(objs))
    monkeypatch.setattr(storage._client, "remove_object", lambda bucket, name: removed.append(name))

    await prune._orphan_objects(apply=True)
    assert removed == [objs[0].object_name], removed

    removed.clear()
    await reconcile_minio.main(delete=True)
    assert removed == [objs[0].object_name], removed


def test_prune_rejects_zero_ai_cache_days() -> None:
    """B13: `--ai-cache-days 0` boshqa muddatlar kabi rad etilsin — 0 kun
    BUTUN keshni o'chirib, hammasini pullik qayta hisoblashga yuborardi."""
    res = subprocess.run(
        [sys.executable, "-m", "scripts.prune", "--ai-cache-days", "0"],
        cwd=_ROOT, capture_output=True, text=True, timeout=120,
    )
    assert res.returncode == 2, res.stdout + res.stderr


def test_baseline_import_does_not_run_the_report(monkeypatch) -> None:
    """B14: `scripts/baseline.py` import qilinganda hisobot ishga tushardi
    (`asyncio.run(main())` modul darajasida)."""
    import importlib

    calls: list = []

    def fake_run(coro):
        calls.append(coro)
        coro.close()

    monkeypatch.setattr(asyncio, "run", fake_run)
    monkeypatch.delitem(sys.modules, "scripts.baseline", raising=False)
    importlib.import_module("scripts.baseline")
    assert calls == [], "import paytida hisobot ishga tushdi"
