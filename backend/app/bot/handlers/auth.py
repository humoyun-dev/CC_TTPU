"""Deep-link oqimlari: hisobni bog'lash va parol o'rnatishni tasdiqlash.

Ro'yxatdan o'tish BU YERDA EMAS — u `handlers/registration.py` da va u
dispetcherga BIRINCHI ulanadi (bare `/start` o'sha yerda hal qilinadi).

Bog'lash oqimi (mavjud hisobni Telegramga ulash):
  1. Talaba web'da parol bilan kiradi va "Telegramni bog'lash" tugmasini bosadi.
  2. Frontend `POST /auth/telegram/link` dan `t.me/<bot>?start=lk_<token>` oladi.
  3. Talaba havolani bosadi -> bot `/start lk_<token>` ni oladi.
  4. Bot tokenni backend'da ISHLATADI (bir martalik) va Telegram ID bog'lanadi.

Parol o'rnatish oqimi (qaror E):
  1. Talaba web'da "parolni tiklash" ni bosadi.
  2. Backend BOTGA tasdiqlash so'rovini yuboradi (inline tugmalar,
     `callback_data = pw:y:<token>` / `pw:n:<token>`).
  3. Tasdiqlansa bot web havolasini qaytaradi; rad etilsa token o'chiriladi.

Parol bot orqali HECH QACHON so'ralmaydi — u Telegram chat tarixida qolardi.
"""
from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot import api_client as api
from app.bot.texts import MENU, tr
from app.core.config import settings

logger = logging.getLogger("ttpu.bot.auth")

router = Router(name="auth")

# Deep-link prefikslari. PREFIKSSIZ token = eski bog'lash havolasi (orqaga
# moslik): ilgari `/start <token>` har doim bog'lash deb qabul qilinardi.
_LINK_PREFIX = "lk_"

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
    """`/start <arg>` — argument PREFIKSIGA qarab tarmoqlanadi.

    Ilgari har qanday argument bog'lash tokeni deb qabul qilinardi, ya'ni yangi
    turdagi deep-link qo'shilsa u "havola yaroqsiz" bo'lib o'lardi.
    """
    arg = (command.args or "").strip()
    token = arg[len(_LINK_PREFIX):] if arg.startswith(_LINK_PREFIX) else arg
    if not token:
        await msg.answer(_HOW_TO_LINK)
        return

    try:
        me = await api.link_telegram(token, msg.from_user.id)
    except api.BackendError as exc:
        if exc.status in (400, 404):
            await msg.answer(f"{exc.detail}\n\n{_HOW_TO_LINK}")
        else:
            await msg.answer(exc.detail)
        return

    # `state.clear()` faqat MUVAFFAQIYAT tarmog'ida: xato bo'lganda talabaning
    # yarim to'ldirilgan oqimi (masalan anketa) yo'q qilinmasin.
    await state.clear()
    lang = me.get("language", "UZ")
    await msg.answer(
        f"✅ {tr('reg.already', lang, email=me['corporate_email'])}",
        reply_markup=MENU(lang),
    )


# ── Parol o'rnatishni tasdiqlash (qaror E/Q) ───────────────────────────────

@router.callback_query(F.data.startswith("pw:"))
async def password_decision(cb: CallbackQuery) -> None:
    """[Ha]/[Yo'q] tugmalari. Tokenni backend tekshiradi.

    `telegram_id` tokenning egasiga mos kelishini BACKEND tekshiradi (qaror Q):
    `require_bot_service` bot jarayonini autentifikatsiya qiladi, foydalanuvchini
    aniqlamaydi — shuning uchun bu yerda ishonch hosil qilib bo'lmaydi.
    """
    try:
        _, decision, token = cb.data.split(":", 2)
    except ValueError:
        await cb.answer()
        return

    try:
        result = await api.password_confirm(token, cb.from_user.id, decision == "y")
    except api.BackendError as exc:
        await cb.answer()
        await cb.message.answer(exc.detail)
        return

    await cb.answer()
    await cb.message.answer(result["detail"])
