"""Botda ro'yxatdan o'tish — bot asosiy kanal (qaror A), anketa 0022.

Oqim (loyiha egasi, 2026-09-24):
    /start -> til -> «Ro'yxatdan o'tish» -> ism -> familiya -> tug'ilgan sana
    -> talaba ID (reestr tekshiruvi) -> telefon -> jins -> hudud -> yo'nalish -> kurs
    -> ishlaysizmi? -> ... -> ariza yuborildi -> menyu (faqat tasdiqlanganga)

Bot QADAM TARTIBINI BILMAYDI: keyingi savolni server aytadi (`step`), bot
uni so'raydi va javobni `PATCH /registration/me` bilan darhol yozadi. Shuning
uchun talaba qaytib kelsa to'xtagan joyidan davom etadi, xodim esa admin
panelda xuddi shu qadamlarni to'ldira oladi. FSM'da faqat KURSOR (joriy qadam)
va til turadi.

POCHTA SO'RALMAYDI (0017): shaxsni `telegram_id` isbotlaydi. Parol ham
so'ralmaydi (qaror D) — u chat tarixida qolib ketardi.

Bu router dispetcherga BIRINCHI ulanadi (`bot_instance.build_dispatcher`):
`auth.router` dagi `CommandStart()` har qanday `/start` ni o'ziga oladi.
"""
from __future__ import annotations

import html
import logging

from aiogram import Bot, F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.bot import api_client as api
from app.bot.texts import MENU, clear_prompt, close_buttons, remember_prompt, tr
from app.core import academic
from app.core.config import settings

logger = logging.getLogger("ttpu.bot.registration")

router = Router(name="registration")

_NO_KB = ReplyKeyboardRemove()
_LANGS = (("UZ", "O'zbekcha"), ("RU", "Русский"), ("EN", "English"))

_TEXT_STEPS = frozenset({
    "first_name", "last_name", "birth_date", "student_id_number", "phone",
    "company", "position", "other_note", "suggestion",
})
_CHOICES = {
    "gender": ("MALE", "FEMALE"),
    "course": ("1", "2", "3", "4", "GRADUATED"),
    "degree_level": academic.DEGREE_LEVELS,
    "employment": ("EMPLOYED", "SELF_EMPLOYED", "STUDYING", "UNEMPLOYED", "OTHER"),
}
_CHOICE_LABELS = {
    "gender": "rf.gender.", "course": "rf.course.", "degree_level": "rf.degree.", "employment": "rf.emp.",
}
_YES_NO = frozenset({"wants_help", "share_with_employers", "confirm", "identity_confirm"})
_FILE_STEPS = {
    "employment_proof": "EMPLOYMENT_PROOF",
    "cv": "RESUME_CV",
    "certificates": "LANGUAGE_CERTIFICATE",
}
_SKIPPABLE = frozenset({"employment_proof", "cv", "certificates", "suggestion"})
_REGISTRY_NOTES = frozenset({"ok", "not_found", "ambiguous", "name_mismatch", "birth_date_mismatch"})


class Reg(StatesGroup):
    """Til — hisob yaratilishidan OLDIN (FSM'da); qolgani bitta holat, chunki
    qaysi savol ekanini server aytadi (`step` FSM'da kursor sifatida)."""

    language = State()
    start = State()
    flow = State()


def _lang(data: dict) -> str:
    return data.get("language", "UZ")


# ── Kirish nuqtasi ─────────────────────────────────────────────────────────

@router.message(CommandStart(deep_link=False))
async def start(msg: Message, state: FSMContext) -> None:
    """Bare `/start`: hisob yo'q -> til; anketa chala -> davom; tugagan -> menyu."""
    await clear_prompt(msg, state)
    await state.clear()
    try:
        me = await api.get_me(msg.from_user.id)
        st = await api.registration_status(msg.from_user.id)
    except api.BackendError as exc:
        if exc.status in (401, 403, 404):
            kb = InlineKeyboardBuilder()
            for code, label in _LANGS:
                kb.button(text=label, callback_data=f"reg:lang:{code}")
            kb.adjust(3)
            await state.set_state(Reg.language)
            await remember_prompt(state, await msg.answer(tr("reg.welcome", "UZ"), reply_markup=kb.as_markup()))
            return
        await msg.answer(tr("common.temporary_error", "UZ"))
        return

    lang = me.get("language", "UZ")
    await state.update_data(language=lang)
    if not st["completed"]:
        if st["answers"]:
            await msg.answer(tr("rf.continue", lang), reply_markup=_NO_KB)
        await _ask(msg, state, st, lang)
        return
    await _show_home(msg, st, lang)


async def _show_home(target: Message, st: dict, lang: str) -> None:
    """Menyu FAQAT tasdiqlangan talabaga (egasi qarori)."""
    if st["verified"]:
        await target.answer(tr("reg.already_no_email", lang), reply_markup=MENU(lang))
    else:
        await target.answer(
            tr("rf.locked", lang, office=settings.REGISTRY_VERIFY_OFFICE), reply_markup=_NO_KB
        )


@router.callback_query(Reg.language, F.data.startswith("reg:lang:"))
async def pick_language(cb: CallbackQuery, state: FSMContext) -> None:
    lang = cb.data.rsplit(":", 1)[1]
    await state.update_data(language=lang)
    await state.set_state(Reg.start)
    await cb.answer()
    await close_buttons(cb)
    kb = InlineKeyboardBuilder()
    kb.button(text=tr("rf.register_btn", lang), callback_data="rf:go")
    await remember_prompt(state, await cb.message.answer(tr("rf.start_register", lang), reply_markup=kb.as_markup()))


@router.callback_query(Reg.start, F.data == "rf:go")
async def begin(cb: CallbackQuery, state: FSMContext) -> None:
    """«Ro'yxatdan o'tish» -> hisob yaratiladi (idempotent) -> birinchi savol."""
    lang = _lang(await state.get_data())
    await cb.answer()
    try:
        await api.bot_register(cb.from_user.id, lang)
        st = await api.registration_status(cb.from_user.id)
    except api.BackendError as exc:
        await cb.message.answer(exc.detail)
        return
    await close_buttons(cb, keep_label=False)
    await _ask(cb.message, state, st, lang)


# ── Savol berish ──────────────────────────────────────────────────────────

def _yes_no_kb(step: str, lang: str):
    kb = InlineKeyboardBuilder()
    kb.button(text=tr("rf.yes", lang), callback_data=f"rf:b:{step}:1")
    kb.button(text=tr("rf.no", lang), callback_data=f"rf:b:{step}:0")
    kb.adjust(2)
    return kb.as_markup()


def _skip_kb(step: str, lang: str):
    kb = InlineKeyboardBuilder()
    key = "rf.done_btn" if step == "certificates" else "rf.skip"
    kb.button(text=tr(key, lang), callback_data=f"rf:s:{step}")
    return kb.as_markup()


def _dmy(iso: str | None) -> str:
    """`2004-03-15` -> `15.03.2004` — talaba sanani shu shaklda kiritgan."""
    return ".".join(reversed(iso.split("-"))) if iso else ""


def _identity_summary(a: dict, lang: str) -> str:
    """ID'dan keyin darhol ko'rsatiladigan blok (qaror LL): ism va familiya ALOHIDA satrda —
    ko'pchilik ismga familiyani ham yozib yuborgan edi, shu yerda ko'zi tushadi."""
    rows = [
        f"👤 {tr('rf.sum.first_name', lang)}: {a.get('first_name', '')}",
        f"👥 {tr('rf.sum.last_name', lang)}: {a.get('last_name', '')}",
        f"🎂 {tr('rf.sum.birth_date', lang)}: {_dmy(a.get('birth_date'))}",
        f"🆔 {tr('rf.sum.student_id', lang)}: {a.get('student_id_number', '')}",
    ]
    return html.escape("\n".join(rows), quote=False)


def _summary(a: dict, lang: str, names: dict[str, str]) -> str:
    """Tasdiq oldidan ariza ko'rinishi — talaba nima yuborayotganini ko'rsin.
    `names` — katalog id -> nom (hudud, yo'nalish); anketada faqat id saqlanadi."""
    rows = [
        f"👤 {a.get('first_name', '')} {a.get('last_name', '')}",
        f"🎂 {_dmy(a.get('birth_date'))} · {tr('rf.gender.' + a['gender'], lang) if a.get('gender') else ''}",
        f"🆔 {a.get('student_id_number', '')}",
        f"📱 {a.get('phone', '')}",
    ]
    if a.get("region_id") in names:
        rows.append(f"📍 {names[a['region_id']]}")
    course = tr(f"rf.course.{a['course']}", lang) if a.get("course") else ""
    # O'quv yili: 1–4 kursda joriy yil (avtomatik), bitirganda — talaba tanlagan yil.
    if a.get("course") == "GRADUATED" and a.get("graduation_year"):
        course += f" · {academic.year_label(int(a['graduation_year']))}"
        if a.get("degree_level"):
            course += f" · {tr('rf.degree.' + a['degree_level'], lang)}"
    elif a.get("course"):
        course += f" · {academic.year_label(academic.academic_year())}"
    rows.append(f"🏫 {names.get(a.get('program_id'), '')} · {course}")
    emp = a.get("employment")
    rows.append("💼 " + tr(f"rf.emp.{emp}", lang))
    if emp in ("EMPLOYED", "SELF_EMPLOYED"):
        rows.append(f"🏢 {a.get('company', '')} — {a.get('position', '')}")
        if a.get("employment_proof"):
            rows.append("📎 " + tr("rf.sum.proof", lang))
    else:
        if a.get("other_note"):
            rows.append(f"📝 {a['other_note']}")
        rows.append("🙋 " + tr("rf.sum.help_yes" if a.get("wants_help") else "rf.sum.help_no", lang))
        if a.get("wants_help"):
            rows.append("🤝 " + tr("rf.sum.share_yes" if a.get("share_with_employers") else "rf.sum.share_no", lang))
        if a.get("cv"):
            rows.append("📄 CV")
        if a.get("certificates"):
            rows.append("🌐 " + tr("rf.sum.certs", lang, n=len(a["certificates"])))
    if a.get("suggestion"):
        rows.append(f"💡 {a['suggestion'][:300]}")
    return html.escape("\n".join(rows), quote=False)


async def _ask(target: Message, state: FSMContext, st: dict, lang: str) -> None:
    """Server aytgan `step` ni so'raydi."""
    step = st["step"]
    await clear_prompt(target, state)   # chatda bir vaqtda BITTA faol savol
    await state.set_state(Reg.flow)
    await state.update_data(step=step, certs=0)
    # O'zi uchun ishlaydiganga ish joyi savollari boshqacha so'raladi
    # ("faoliyatingiz nomi", "nima bilan shug'ullanasiz").
    self_emp = st["answers"].get("employment") == "SELF_EMPLOYED" and step in ("company", "position", "employment_proof")
    text = tr(f"rf.ask.{step}{'.self' if self_emp else ''}", lang)

    if step == "phone":
        kb = ReplyKeyboardMarkup(
            keyboard=[[KeyboardButton(text=tr("rf.phone_btn", lang), request_contact=True)]],
            resize_keyboard=True, one_time_keyboard=True,
        )
        sent = await target.answer(text, reply_markup=kb)
    elif step == "graduation_year":
        # O'quv yillari 2025 - 2026 dan 2009 - 2010 gacha (yangisi tepada); qiymat — boshlanish yili.
        kb = InlineKeyboardBuilder()
        for start in academic.graduation_years():
            kb.button(text=academic.year_label(start), callback_data=f"rf:v:{step}:{start}")
        kb.adjust(2)
        sent = await target.answer(text, reply_markup=kb.as_markup())
    elif step in _CHOICES:
        kb = InlineKeyboardBuilder()
        for value in _CHOICES[step]:
            kb.button(text=tr(_CHOICE_LABELS[step] + value, lang), callback_data=f"rf:v:{step}:{value}")
        # Kurs: 1–4 bir qatorda, "Bitirganman" alohida; bandlik — har javob
        # alohida qatorda (matnlari uzun); jins — ikkitasi yonma-yon.
        kb.adjust(*{"course": (4, 1), "employment": (1,)}.get(step, (2,)))
        sent = await target.answer(text, reply_markup=kb.as_markup())
    elif step in ("region_id", "program_id"):
        try:
            options = await (api.regions if step == "region_id" else api.programs)(target.chat.id)
        except api.BackendError as exc:
            await target.answer(exc.detail)
            return
        if not options:
            if step == "region_id":
                # Hudud katalogi bo'sh — savolni o'tkazamiz, talaba to'xtab qolmasin.
                await _save(target, state, step, None, lang)
                return
            await target.answer(tr("reg.no_programs", lang))
            return
        kb = InlineKeyboardBuilder()
        for opt in options:
            kb.button(text=opt["label"][:60], callback_data=f"rf:v:{step}:{opt['id']}")
        kb.adjust(1)
        sent = await target.answer(text, reply_markup=kb.as_markup())
    elif step == "confirm":
        names: dict[str, str] = {}
        for fetch in (api.regions, api.programs):
            try:
                names |= {o["id"]: o["label"] for o in await fetch(target.chat.id)}
            except api.BackendError:
                pass   # nomsiz ko'rinish ham tasdiqlashga yaraydi
        body = tr("rf.ask.confirm", lang, summary=_summary(st["answers"], lang, names))
        sent = await target.answer(body, reply_markup=_yes_no_kb(step, lang))
    elif step == "identity_confirm":
        body = tr("rf.ask.identity_confirm", lang, summary=_identity_summary(st["answers"], lang))
        sent = await target.answer(body, reply_markup=_yes_no_kb(step, lang))
    elif step in _YES_NO:
        sent = await target.answer(text, reply_markup=_yes_no_kb(step, lang))
    elif step in _SKIPPABLE:
        sent = await target.answer(text, reply_markup=_skip_kb(step, lang))
    else:
        sent = await target.answer(text, reply_markup=_NO_KB)
    await remember_prompt(state, sent)


async def _save(target: Message, state: FSMContext, step: str, value, lang: str) -> None:
    """Javobni DARHOL serverga yozadi va keyingi savolni so'raydi."""
    try:
        st = await api.registration_answer(target.chat.id, step, value)
    except api.BackendError as exc:
        # Kursor O'ZGARMAYDI — talaba shu savolga qayta javob beradi. Tugmali
        # savolda tugmalar olib tashlangan, shuning uchun savol QAYTA beriladi.
        # `suggestion` matnli, lekin «O'tkazib yuborish» tugmasi bor — u ham.
        await target.answer(exc.detail)
        if step not in _TEXT_STEPS or step in _SKIPPABLE:
            try:
                await _ask(target, state, await api.registration_status(target.chat.id), lang)
            except api.BackendError:
                pass
        return
    if step == "phone":
        # Raqam QO'LDA yozilsa «📱 Raqamni yuborish» klaviaturasi o'z-o'zidan
        # yopilmaydi va keyingi savollar ustida osilib turardi (jonli sinov).
        await target.answer(f"📱 {st['answers'].get('phone', '')} ✅", reply_markup=_NO_KB)
    if step == "student_id_number" and st.get("registry") in _REGISTRY_NOTES:
        await target.answer(tr(f"rf.registry.{st['registry']}", lang))
    if st["completed"]:
        await state.set_state(None)
        await state.update_data(step=None)
        key = "rf.done_verified" if st["verified"] else "rf.done_unverified"
        await target.answer(
            tr(key, lang, office=settings.REGISTRY_VERIFY_OFFICE),
            reply_markup=MENU(lang) if st["verified"] else _NO_KB,
        )
        return
    if step == "identity_confirm" and value is False:
        await target.answer(tr("rf.restart_identity", lang))
    if step == "confirm" and value is False:
        await target.answer(tr("rf.restart_app", lang))
    await _ask(target, state, st, lang)


# ── Javoblar ───────────────────────────────────────────────────────────────

async def _cursor(state: FSMContext) -> tuple[str | None, str]:
    data = await state.get_data()
    return data.get("step"), _lang(data)


@router.message(Reg.flow, F.contact)
async def take_contact(msg: Message, state: FSMContext) -> None:
    step, lang = await _cursor(state)
    if step != "phone":
        await msg.answer(tr("rf.use_buttons", lang))
        return
    # Tugma orqali kelgan kontakt — O'ZINIKI bo'lishi shart (boshqa
    # odamning kontaktini "ulashish" ham mumkin).
    if msg.contact.user_id != msg.from_user.id:
        await msg.answer(tr("rf.phone_not_yours", lang))
        return
    await _save(msg, state, step, msg.contact.phone_number, lang)


@router.message(Reg.flow, F.text)
async def take_text(msg: Message, state: FSMContext) -> None:
    step, lang = await _cursor(state)
    if step not in _TEXT_STEPS:
        key = "rf.need_file" if step in _FILE_STEPS else "rf.use_buttons"
        await msg.answer(tr(key, lang))
        return
    await clear_prompt(msg, state)
    await _save(msg, state, step, (msg.text or "").strip(), lang)


@router.message(Reg.flow, F.document | F.photo)
async def take_file(msg: Message, state: FSMContext, bot: Bot) -> None:
    step, lang = await _cursor(state)
    if step not in _FILE_STEPS:
        await msg.answer(tr("rf.use_buttons", lang))
        return
    if msg.document:
        file_id, filename = msg.document.file_id, msg.document.file_name or "document.pdf"
        mime = msg.document.mime_type or "application/pdf"
    else:
        file_id, filename, mime = msg.photo[-1].file_id, "photo.jpg", "image/jpeg"
    buf = await bot.download_file((await bot.get_file(file_id)).file_path)
    try:
        # Fayl DARHOL bazaga (student_documents) va AI tekshiruviga ketadi.
        await api.upload_document(msg.from_user.id, _FILE_STEPS[step], filename, buf.read(), mime)
    except api.BackendError as exc:
        await msg.answer(exc.detail)
        return
    if step == "certificates":
        # Bir nechta sertifikat — qadam «Tayyor» bosilguncha davom etadi.
        n = (await state.get_data()).get("certs", 0) + 1
        await state.update_data(certs=n)
        await clear_prompt(msg, state)   # oldingi «Tayyor» qolib ketmasin
        sent = await msg.answer(tr("rf.cert_received", lang, n=n), reply_markup=_skip_kb(step, lang))
        await remember_prompt(state, sent)
        return
    await clear_prompt(msg, state)
    await msg.answer(tr("rf.file_received", lang))
    await _save(msg, state, step, "uploaded", lang)


async def _callback_step(cb: CallbackQuery, state: FSMContext) -> tuple[str | None, str, list[str]]:
    """`rf:<tur>:<qadam>:<qiymat>` — qadam tugmada ham bor: eski xabardagi
    «Ha» boshqa savolga javob bo'lib ketmasin."""
    step, lang = await _cursor(state)
    parts = cb.data.split(":", 3)
    if len(parts) < 3 or parts[2] != step:
        await cb.answer(tr("rf.stale_button", lang), show_alert=True)
        await close_buttons(cb, keep_label=False)   # eskirgan tugma ham qolmasin
        return None, lang, parts
    await cb.answer()
    await close_buttons(cb)   # tanlangan javob savol ostida qoladi
    await state.update_data(prompt_id=None)
    return step, lang, parts


@router.callback_query(Reg.flow, F.data.startswith("rf:v:"))
async def take_choice(cb: CallbackQuery, state: FSMContext) -> None:
    step, lang, parts = await _callback_step(cb, state)
    if step and len(parts) == 4:
        await _save(cb.message, state, step, parts[3], lang)


@router.callback_query(Reg.flow, F.data.startswith("rf:b:"))
async def take_yes_no(cb: CallbackQuery, state: FSMContext) -> None:
    step, lang, parts = await _callback_step(cb, state)
    if step and len(parts) == 4:
        await _save(cb.message, state, step, parts[3] == "1", lang)


@router.callback_query(Reg.flow, F.data.startswith("rf:s:"))
async def skip_step(cb: CallbackQuery, state: FSMContext) -> None:
    step, lang, _ = await _callback_step(cb, state)
    if step:
        # Fayl qadamida qiymat e'tiborsiz — server yuklangan hujjatlarni o'zi oladi.
        await _save(cb.message, state, step, "done" if step in _FILE_STEPS else None, lang)
