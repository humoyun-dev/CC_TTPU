"""Menyu amallari: vakansiyalar + Quick Apply, arizalar, hujjatlar, hujjat
yuklash, 24/7 karyera maslahati, til tanlash. Hammasi bot-service auth orqali
backend API'ga boradi (bir xil endpointlar).
"""
from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.bot import api_client as api
from app.bot.handlers.auth import MENU
from app.core.config import settings

_CHAT_WINDOW = settings.CHAT_HISTORY_LIMIT * 2  # user+model juftliklari

router = Router(name="actions")
router.message.filter(F.chat.type == "private")  # guruhlarda javob bermaydi

_DOC_LABELS = {
    "LANGUAGE_CERTIFICATE": "Til sertifikati",
    "ENGINEERING_CERTIFICATE": "Muhandislik sertifikati",
    "RESUME_CV": "CV / Rezyume",
}


class ChatFlow(StatesGroup):
    active = State()


class UploadFlow(StatesGroup):
    file = State()


# ── Vakansiyalar + Quick Apply ──────────────────────────────────────────

@router.message(F.text == "💼 Vakansiyalar")
async def list_jobs(msg: Message) -> None:
    try:
        jobs = await api.get_jobs(msg.from_user.id)
    except api.BackendError as exc:
        await msg.answer(exc.detail)
        return
    if not jobs:
        await msg.answer("Hozircha faol vakansiya yo'q.")
        return
    for j in jobs[:10]:
        kb = InlineKeyboardBuilder()
        kb.button(text="✅ Ariza topshirish", callback_data=f"apply:{j['id']}")
        await msg.answer(
            f"<b>{j['title']}</b> — {j['company_name']}\n"
            f"Yo'nalish: {j['target_department']} | Min GPA: {j['min_gpa']}\n\n"
            f"{j['description'][:400]}",
            reply_markup=kb.as_markup(),
        )


@router.callback_query(F.data.startswith("apply:"))
async def do_apply(cb: CallbackQuery) -> None:
    job_id = cb.data.split(":", 1)[1]
    try:
        await api.apply(cb.from_user.id, job_id)
        await cb.answer("Ariza topshirildi ✅", show_alert=True)
    except api.BackendError as exc:
        await cb.answer(exc.detail, show_alert=True)


@router.message(F.text == "📝 Arizalarim")
async def my_apps(msg: Message) -> None:
    try:
        apps = await api.get_applications(msg.from_user.id)
    except api.BackendError as exc:
        await msg.answer(exc.detail)
        return
    if not apps:
        await msg.answer("Siz hali ariza topshirmagansiz.")
        return
    lines = [
        f"• {a['job_title']} — {a['company_name']}: <b>{a['status']}</b>"
        + (f" ({a['match_score']}%)" if a.get("match_score") is not None else "")
        for a in apps
    ]
    await msg.answer("\n".join(lines))


@router.message(F.text == "📄 Hujjatlarim")
async def my_docs(msg: Message) -> None:
    try:
        docs = await api.get_documents(msg.from_user.id)
    except api.BackendError as exc:
        await msg.answer(exc.detail)
        return
    if not docs:
        await msg.answer("Yuklangan hujjat yo'q.")
        return
    lines = [
        f"• {_DOC_LABELS.get(d['doc_type'], d['doc_type'])}: <b>{d['status']}</b>"
        + (f"\n  {d['review_notes']}" if d.get("review_notes") else "")
        for d in docs
    ]
    await msg.answer("\n".join(lines))


# ── Hujjat yuklash ─────────────────────────────────────────────────────

@router.message(F.text == "⬆️ Hujjat yuklash")
async def upload_start(msg: Message, state: FSMContext) -> None:
    kb = InlineKeyboardBuilder()
    for value, label in _DOC_LABELS.items():
        kb.button(text=label, callback_data=f"ut:{value}")
    kb.adjust(1)
    await state.set_state(UploadFlow.file)
    await msg.answer("Hujjat turini tanlang:", reply_markup=kb.as_markup())


@router.callback_query(UploadFlow.file, F.data.startswith("ut:"))
async def upload_type(cb: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(doc_type=cb.data.split(":", 1)[1])
    await cb.message.answer("Endi faylni (rasm yoki PDF) yuboring.")
    await cb.answer()


@router.message(UploadFlow.file, F.document | F.photo)
async def upload_file(msg: Message, state: FSMContext, bot: Bot) -> None:
    data = await state.get_data()
    doc_type = data.get("doc_type")
    if not doc_type:
        await msg.answer("Avval hujjat turini tanlang.")
        return
    if msg.document:
        file_id = msg.document.file_id
        filename = msg.document.file_name or "document.pdf"
        mime = msg.document.mime_type or "application/pdf"
    else:
        file_id = msg.photo[-1].file_id
        filename = "photo.jpg"
        mime = "image/jpeg"
    tg_file = await bot.get_file(file_id)
    buf = await bot.download_file(tg_file.file_path)
    content = buf.read()
    try:
        doc = await api.upload_document(msg.from_user.id, doc_type, filename, content, mime)
    except api.BackendError as exc:
        await msg.answer(exc.detail)
        return
    await state.clear()
    await msg.answer(
        f"✅ Yuklandi. Holat: <b>{doc['status']}</b>. Tekshiruv natijasi haqida xabar beramiz.",
        reply_markup=MENU,
    )


# ── 24/7 karyera maslahati ────────────────────────────────────────────

@router.message(F.text == "💬 Karyera maslahati")
async def chat_start(msg: Message, state: FSMContext) -> None:
    await state.set_state(ChatFlow.active)
    await state.update_data(history=[])
    await msg.answer("Savolingizni yozing. Chiqish uchun /stop.")


@router.message(Command("stop"), ChatFlow.active)
async def chat_stop(msg: Message, state: FSMContext) -> None:
    await state.clear()
    await msg.answer("Suhbat tugadi.", reply_markup=MENU)


@router.message(ChatFlow.active, F.text)
async def chat_turn(msg: Message, state: FSMContext) -> None:
    data = await state.get_data()
    history = data.get("history", [])
    history.append({"role": "user", "content": msg.text})
    try:
        reply = await api.assistant_chat(msg.from_user.id, history[-_CHAT_WINDOW:])
    except api.BackendError as exc:
        await msg.answer(exc.detail)
        return
    history.append({"role": "assistant", "content": reply})
    await state.update_data(history=history[-_CHAT_WINDOW:])
    await msg.answer(reply)


# ── Til ──────────────────────────────────────────────────────────────

@router.message(F.text == "🌐 Til")
async def language_menu(msg: Message) -> None:
    kb = InlineKeyboardBuilder()
    for code, label in (("UZ", "O'zbekcha"), ("RU", "Русский"), ("EN", "English")):
        kb.button(text=label, callback_data=f"lang:{code}")
    kb.adjust(3)
    await msg.answer("Til / Язык / Language:", reply_markup=kb.as_markup())


@router.callback_query(F.data.startswith("lang:"))
async def set_language(cb: CallbackQuery) -> None:
    code = cb.data.split(":", 1)[1]
    try:
        await api.set_language(cb.from_user.id, code)
        await cb.answer("✅", show_alert=False)
        await cb.message.answer(f"Til o'rnatildi: {code}")
    except api.BackendError as exc:
        await cb.answer(exc.detail, show_alert=True)
