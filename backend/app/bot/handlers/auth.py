"""/start — hisobni bog'lash (deep-link tokeni orqali) va asosiy menyu.

Bog'lash oqimi:
  1. Talaba web/TWA'da parol bilan kiradi va "Telegramni bog'lash" tugmasini bosadi.
  2. Frontend `POST /auth/telegram/link` dan `t.me/<bot>?start=<token>` oladi.
  3. Talaba havolani bosadi -> bot `/start <token>` ni oladi.
  4. Bot tokenni backend'da ISHLATADI (bir martalik) va Telegram ID bog'lanadi.

Parol bot orqali HECH QACHON so'ralmaydi — u Telegram chat tarixida qolib ketardi.

Bot chrome (menyu yozuvlari) hozircha faqat o'zbekcha — AI javoblari,
bildirishnomalar va API xabarlari foydalanuvchi tiliga bo'ysunadi.
ponytail: kerak bo'lsa yozuvlarni t() ga o'rash.
"""
from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import KeyboardButton, Message, ReplyKeyboardMarkup

from app.bot import api_client as api
from app.core.config import settings

router = Router(name="auth")
# Faqat 1:1 chat: guruhda bot korporativ pochtani oshkor qilardi va `/start <token>`
# ni tokenni ko'rgan har kim bosib, hisobni o'ziga bog'lab olardi. Deep-link
# t.me orqali har doim shaxsiy chatda ochiladi, shuning uchun bu hech narsani buzmaydi.
router.message.filter(F.chat.type == "private")

MENU = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="💼 Vakansiyalar"), KeyboardButton(text="📝 Arizalarim")],
        [KeyboardButton(text="📄 Hujjatlarim"), KeyboardButton(text="⬆️ Hujjat yuklash")],
        [KeyboardButton(text="💬 Karyera maslahati"), KeyboardButton(text="🌐 Til")],
    ],
    resize_keyboard=True,
)

_HOW_TO_LINK = (
    "Telegram hisobingiz TTPU profiliga bog'lanmagan.\n\n"
    "Bog'lash uchun:\n"
    f"1. {settings.PUBLIC_BASE_URL} manziliga kiring\n"
    "2. @turin.uz pochtangiz va parolingiz bilan tizimga kiring\n"
    "3. Profil bo'limidagi «Telegramni bog'lash» tugmasini bosing\n"
    "4. Chiqqan havolani oching — shu yerga qaytasiz\n\n"
    "Parolingizni bu yerga YOZMANG."
)


@router.message(CommandStart(deep_link=True))
async def start_with_token(msg: Message, command: CommandObject, state: FSMContext) -> None:
    await state.clear()
    token = (command.args or "").strip()
    try:
        me = await api.link_telegram(token, msg.from_user.id)
    except api.BackendError as exc:
        if exc.status in (400, 404):
            await msg.answer(f"{exc.detail}\n\n{_HOW_TO_LINK}")
        elif exc.status == 409:
            await msg.answer(exc.detail)
        else:
            await msg.answer("Vaqtincha xatolik. Birozdan so'ng qayta urinib ko'ring.")
        return
    await msg.answer(
        f"✅ Hisobingiz bog'landi: {me['corporate_email']}", reply_markup=MENU
    )


@router.message(CommandStart())
async def start(msg: Message, state: FSMContext) -> None:
    await state.clear()
    try:
        me = await api.get_me(msg.from_user.id)
    except api.BackendError as exc:
        if exc.status in (401, 403, 404):
            await msg.answer(_HOW_TO_LINK)
        else:
            await msg.answer("Vaqtincha xatolik. Birozdan so'ng /start bosing.")
        return
    await msg.answer(f"Xush kelibsiz, {me['corporate_email']}!", reply_markup=MENU)
