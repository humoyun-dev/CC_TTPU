"""/start + Telegram hisobini @turin.uz / talaba ID ga OTP orqali bog'lash.

Bot chrome (menyu yozuvlari) hozircha faqat o'zbekcha — AI javoblari,
bildirishnomalar va API xabarlari foydalanuvchi tiliga bo'ysunadi.
ponytail: kerak bo'lsa yozuvlarni t() ga o'rash.
"""
from __future__ import annotations

from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import KeyboardButton, Message, ReplyKeyboardMarkup

from app.bot import api_client as api

router = Router(name="auth")

MENU = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="💼 Vakansiyalar"), KeyboardButton(text="📝 Arizalarim")],
        [KeyboardButton(text="📄 Hujjatlarim"), KeyboardButton(text="⬆️ Hujjat yuklash")],
        [KeyboardButton(text="💬 Karyera maslahati"), KeyboardButton(text="🌐 Til")],
    ],
    resize_keyboard=True,
)


class Link(StatesGroup):
    identifier = State()
    code = State()


@router.message(CommandStart())
async def start(msg: Message, state: FSMContext) -> None:
    await state.clear()
    try:
        me = await api.get_me(msg.from_user.id)
        await msg.answer(f"Xush kelibsiz, {me['corporate_email']}!", reply_markup=MENU)
    except api.BackendError as exc:
        if exc.status in (401, 404):
            await state.set_state(Link.identifier)
            await msg.answer(
                "TTPU tizimiga ulanish uchun @turin.uz korporativ pochtangizni "
                "yoki talaba ID raqamingizni yuboring."
            )
        else:
            await msg.answer("Vaqtincha xatolik. Birozdan so'ng /start bosing.")


@router.message(Link.identifier)
async def got_identifier(msg: Message, state: FSMContext) -> None:
    ident = (msg.text or "").strip()
    try:
        await api.otp_request(ident)
    except api.BackendError as exc:
        await msg.answer(exc.detail)
        return
    await state.update_data(identifier=ident)
    await state.set_state(Link.code)
    await msg.answer("Yuborilgan 6 xonali tasdiqlash kodini kiriting.")


@router.message(Link.code)
async def got_code(msg: Message, state: FSMContext) -> None:
    data = await state.get_data()
    try:
        await api.otp_verify(data["identifier"], (msg.text or "").strip(), msg.from_user.id)
    except api.BackendError as exc:
        await msg.answer(f"{exc.detail}\nKodni qayta kiriting yoki /start bosing.")
        return
    await state.clear()
    await msg.answer("✅ Telegram hisobingiz bog'landi.", reply_markup=MENU)
