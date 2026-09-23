"""Botda ro'yxatdan o'tish — bot asosiy kanal (qaror A).

Oqim (0017 dan keyin):
    til -> hisob YARATILADI -> 7 majburiy savol -> profil -> asosiy menyu

POCHTA SO'RALMAYDI. Ilgari oqim `pochta -> 6 xonali kod` dan boshlanardi va
kodning vazifasi bitta edi: "bu odam TTPU'da" ni isbotlash, chunki talabalar
reestri yo'q edi. Migratsiya 0016 reestrni keltirdi, 0017 esa pochtani
ixtiyoriy qildi — endi shaxsni `telegram_id` isbotlaydi (uni bot Telegram'dan
oladi, foydalanuvchi yozmaydi). Pochtasi bo'lmagan yoki uni ishlatmaydigan
talaba endi tizimdan tashqarida qolmaydi; xohlasa profil bo'limidan pochta
qo'shadi va u parol tiklash zaxira kanali bo'ladi.

QAROR D O'ZGARMADI: parol SO'RALMAYDI — u Telegram chat tarixida qolib
ketardi. Hisob parolsiz yaratiladi; web'ga kirish uchun talaba
`parolni tiklash -> botda tasdiqlash` orqali parol o'rnatadi, login esa
uning TALABA ID si bo'ladi.

Bu router dispetcherga BIRINCHI ulanadi (`bot_instance.build_dispatcher`):
`auth.router` dagi `CommandStart()` har qanday `/start` ni o'ziga oladi, ya'ni
keyin ulangan router kirish nuqtasini umuman ko'rmasdi.
"""
from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.bot import api_client as api
from app.services import registry_service
from app.bot.texts import MENU, tr

logger = logging.getLogger("ttpu.bot.registration")

router = Router(name="registration")

_NO_KB = ReplyKeyboardRemove()
_LANGS = (("UZ", "O'zbekcha"), ("RU", "Русский"), ("EN", "English"))

# So'rovnomadagi bandlik holati — `EmploymentStatus` qiymatlari bilan bir xil
# bo'lishi SHART (backend enum bilan tekshiradi).
_EMPLOYMENT = (
    ("SEEKING", "reg.emp_seeking"),
    ("EMPLOYED", "reg.emp_employed"),
    ("STUDYING", "reg.emp_studying"),
    ("NOT_SEEKING", "reg.emp_not_seeking"),
)


class Reg(StatesGroup):
    """Ro'yxatdan o'tish bosqichlari.

    Til FAQAT FSM'da yashaydi: u so'ralganda hisob hali yo'q. Qolganlari
    hisob yaratilgandan keyin to'ldiriladi, lekin ular ham FSM'da yig'iladi
    va PROFIL oxirida bitta so'rov bilan yaratiladi — yarim to'ldirilgan
    profil `employment_surveys.student_id` (NOT NULL) ni buzardi.
    """

    language = State()
    # ── Hisob yaratilgandan keyingi 7 majburiy savol (qarorlar J + M) ──
    full_name = State()
    student_id = State()
    program = State()
    grad_year = State()
    gpa = State()
    employment = State()
    employment_company = State()   # faqat "ishlayapti" tarmog'ida
    goal = State()


def _lang(data: dict) -> str:
    return data.get("language", "UZ")


# ── Kirish nuqtasi ─────────────────────────────────────────────────────────

@router.message(CommandStart(deep_link=False))
async def start(msg: Message, state: FSMContext) -> None:
    """Bare `/start`. Hisob bor bo'lsa menyu, yo'q bo'lsa ro'yxatdan o'tish.

    `state.clear()` faqat SHU yerda — oqim o'rtasida `/start` bosgan talaba
    boshidan boshlaydi, bu kutilgan xatti-harakat.
    """
    try:
        me = await api.get_me(msg.from_user.id)
    except api.BackendError as exc:
        if exc.status in (401, 403, 404):
            await state.clear()
            kb = InlineKeyboardBuilder()
            for code, label in _LANGS:
                kb.button(text=label, callback_data=f"reg:lang:{code}")
            kb.adjust(3)
            await state.set_state(Reg.language)
            await msg.answer(tr("reg.welcome", "UZ"), reply_markup=kb.as_markup())
            return
        await msg.answer(tr("common.temporary_error", "UZ"))
        return

    await state.clear()
    lang = me.get("language", "UZ")
    email = me.get("corporate_email")
    await msg.answer(
        tr("reg.already", lang, email=email) if email
        else tr("reg.already_no_email", lang),
        reply_markup=MENU(lang),
    )


@router.callback_query(Reg.language, F.data.startswith("reg:lang:"))
async def pick_language(cb: CallbackQuery, state: FSMContext) -> None:
    """Til tanlandi -> hisob DARHOL yaratiladi (pochtasiz, 0017).

    Hisob shu yerda yaratiladi, oxirida emas: keyingi savollarning hammasi
    (yo'nalishlar ro'yxati ham) autentifikatsiyalangan chaqiruv talab qiladi.
    Chaqiruv idempotent, ya'ni talaba `/start` ni qayta bossa ikkinchi hisob
    paydo bo'lmaydi.
    """
    lang = cb.data.rsplit(":", 1)[1]
    await state.update_data(language=lang)
    await cb.answer()
    try:
        await api.bot_register(cb.from_user.id, lang)
    except api.BackendError as exc:
        await cb.message.answer(exc.detail)
        return
    await state.set_state(Reg.full_name)
    await cb.message.answer(tr("reg.account_ready", lang), reply_markup=_NO_KB)
    await cb.message.answer(tr("reg.ask_full_name", lang))


# ── 7 majburiy savol ───────────────────────────────────────────────────────

@router.message(Reg.full_name, F.text)
async def take_full_name(msg: Message, state: FSMContext) -> None:
    lang = _lang(await state.get_data())
    parts = (msg.text or "").split()
    if len(parts) < 2:
        await msg.answer(tr("reg.name_two_parts", lang))
        return
    await state.update_data(first_name=parts[0][:100], last_name=" ".join(parts[1:])[:100])
    await state.set_state(Reg.student_id)
    await msg.answer(tr("reg.ask_student_id", lang))


@router.message(Reg.student_id, F.text)
async def take_student_id(msg: Message, state: FSMContext) -> None:
    lang = _lang(await state.get_data())
    value = (msg.text or "").strip()
    # Shakl SHU YERDA ham tekshiriladi (backend ham tekshiradi): noto'g'ri ID
    # oqimning OXIRIDA emas, darhol qaytarilsin — talaba yana 5 savolga
    # javob berib, keyin boshidan boshlamasin.
    if not registry_service.is_valid_student_id(value):
        await msg.answer(tr("reg.student_id_invalid", lang))
        return
    await state.update_data(student_id_number=value)

    try:
        options = await api.programs(msg.from_user.id)
    except api.BackendError as exc:
        await msg.answer(exc.detail)
        return
    if not options:
        # Katalog hali to'ldirilmagan — bu konfiguratsiya holati, talabaning
        # aybi emas. Jimgina davom etish o'rniga aniq aytamiz.
        await msg.answer(tr("reg.no_programs", lang))
        return

    kb = InlineKeyboardBuilder()
    for opt in options:
        kb.button(text=opt["label"][:60], callback_data=f"reg:prog:{opt['id']}")
    kb.adjust(1)
    await state.set_state(Reg.program)
    await msg.answer(tr("reg.ask_program", lang), reply_markup=kb.as_markup())


@router.callback_query(Reg.program, F.data.startswith("reg:prog:"))
async def take_program(cb: CallbackQuery, state: FSMContext) -> None:
    lang = _lang(await state.get_data())
    await state.update_data(program_id=cb.data.rsplit(":", 1)[1])
    await cb.answer()
    await state.set_state(Reg.grad_year)
    await cb.message.answer(tr("reg.ask_grad_year", lang))


@router.message(Reg.grad_year, F.text)
async def take_grad_year(msg: Message, state: FSMContext) -> None:
    lang = _lang(await state.get_data())
    raw = (msg.text or "").strip()
    if not (raw.isdigit() and 2000 <= int(raw) <= 2100):
        await msg.answer(tr("reg.grad_year_invalid", lang))
        return
    await state.update_data(graduation_year=int(raw))
    await state.set_state(Reg.gpa)
    await msg.answer(tr("reg.ask_gpa", lang))


@router.message(Reg.gpa, F.text)
async def take_gpa(msg: Message, state: FSMContext) -> None:
    lang = _lang(await state.get_data())
    raw = (msg.text or "").strip().replace(",", ".")
    try:
        gpa = float(raw)
    except ValueError:
        await msg.answer(tr("reg.gpa_invalid", lang))
        return
    if not 0 <= gpa <= 5:
        await msg.answer(tr("reg.gpa_invalid", lang))
        return
    await state.update_data(current_gpa=gpa)

    kb = InlineKeyboardBuilder()
    for value, key in _EMPLOYMENT:
        kb.button(text=tr(key, lang), callback_data=f"reg:emp:{value}")
    kb.adjust(1)
    await state.set_state(Reg.employment)
    await msg.answer(tr("reg.ask_employment", lang), reply_markup=kb.as_markup())


@router.callback_query(Reg.employment, F.data.startswith("reg:emp:"))
async def take_employment(cb: CallbackQuery, state: FSMContext) -> None:
    lang = _lang(await state.get_data())
    status = cb.data.rsplit(":", 1)[1]
    await state.update_data(employment_status=status)
    await cb.answer()
    if status == "EMPLOYED":
        # Backend "ishlayapti" javobida kompaniya nomini MAJBURIY qiladi —
        # aks holda hisobotda "band", lekin qayerda ekani noma'lum qator qolardi.
        await state.set_state(Reg.employment_company)
        await cb.message.answer(tr("reg.ask_company", lang))
        return
    await state.set_state(Reg.goal)
    await cb.message.answer(tr("reg.ask_goal", lang))


@router.message(Reg.employment_company, F.text)
async def take_company(msg: Message, state: FSMContext) -> None:
    lang = _lang(await state.get_data())
    name = (msg.text or "").strip()
    if not name:
        await msg.answer(tr("reg.ask_company", lang))
        return
    await state.update_data(employment_company=name[:255])
    await state.set_state(Reg.goal)
    await msg.answer(tr("reg.ask_goal", lang))


@router.message(Reg.goal, F.text)
async def take_goal_and_finish(msg: Message, state: FSMContext) -> None:
    data = await state.get_data()
    lang = _lang(data)
    payload = {
        "student_id_number": data["student_id_number"],
        "first_name": data["first_name"],
        "last_name": data["last_name"],
        "program_id": data["program_id"],
        "current_gpa": data["current_gpa"],
        "graduation_year": data["graduation_year"],
        "employment_status": data["employment_status"],
        "employment_company": data.get("employment_company"),
        "seeking_goal": (msg.text or "").strip() or None,
    }
    try:
        await api.onboard(msg.from_user.id, payload)
    except api.BackendError as exc:
        # FSM SAQLANADI: talaba oxirgi savolga qayta javob berib davom etadi,
        # hamma narsani boshidan yozmaydi.
        await msg.answer(exc.detail)
        return

    await state.clear()
    await msg.answer(tr("reg.done", lang), reply_markup=MENU(lang))
