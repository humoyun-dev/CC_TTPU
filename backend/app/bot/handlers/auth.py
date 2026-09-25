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
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.bot import api_client as api
from app.bot.texts import MENU, close_buttons, lang_of, send_secret_link, tr
from app.core.config import settings

logger = logging.getLogger("ttpu.bot.auth")

router = Router(name="auth")

# Deep-link prefikslari. PREFIKSSIZ token = eski bog'lash havolasi (orqaga
# moslik): ilgari `/start <token>` har doim bog'lash deb qabul qilinardi.
_LINK_PREFIX = "lk_"
# 0017: brauzer boshlaydigan ikki oqim — ro'yxatdan o'tish va kirish.
_REGISTER_PREFIX = "reg_"
_LOGIN_PREFIX = "login_"

# Tasdiq tugmasi HAR IKKALA oqimda bor va u bezak emas. Havola BOSHQA odamdan
# kelgan bo'lishi mumkin: [Start] ning o'zi yetarli bo'lsa, begona odamning
# ro'yxatdan o'tishiga sizning Telegramingiz bog'lanib qolardi. Shuning uchun
# ogohlantirish bilan birga aniq "Ha/Yo'q" so'raladi.
#
# ponytail: tasdiqda ism/ID KO'RSATILMAYDI — buning uchun kutilayotgan
# ma'lumotni o'qiydigan alohida endpoint kerak bo'lardi. Ogohlantirish shu
# bosqich uchun yetarli; ism ko'rsatish kerak bo'lsa, `reg_peek` qo'shiladi.

_HOW_TO_LINK = (
    "Telegram hisobingiz TTPU profiliga bog'lanmagan.\n\n"
    "Bog'lash uchun:\n"
    f"1. {settings.PUBLIC_BASE_URL} manziliga kiring\n"
    "2. @turin.uz pochtangiz va parolingiz bilan tizimga kiring\n"
    "3. Profil bo'limidagi «Telegramni bog'lash» tugmasini bosing\n"
    "4. Chiqqan havolani oching — shu yerga qaytasiz\n\n"
    "Iltimos, parolingizni bu yerga yozmang."
)


@router.message(CommandStart(deep_link=True))
async def start_with_token(msg: Message, command: CommandObject, state: FSMContext) -> None:
    """`/start <arg>` — argument PREFIKSIGA qarab tarmoqlanadi.

    Ilgari har qanday argument bog'lash tokeni deb qabul qilinardi, ya'ni yangi
    turdagi deep-link qo'shilsa u "havola yaroqsiz" bo'lib o'lardi.
    """
    arg = (command.args or "").strip()
    if arg.startswith(_REGISTER_PREFIX):
        token = arg[len(_REGISTER_PREFIX):]
        if not token:
            await msg.answer(tr("reg.link_invalid", "UZ"))
            return
        await _ask_confirm(
            msg, f"rg:y:{token}", f"rg:n:{token}", tr("reg.confirm_web", "UZ")
        )
        return
    if arg.startswith(_LOGIN_PREFIX):
        token = arg[len(_LOGIN_PREFIX):]
        if not token:
            await msg.answer(tr("reg.link_invalid", "UZ"))
            return
        await _ask_confirm(
            msg, f"lg:y:{token}", f"lg:n:{token}", tr("reg.confirm_login", "UZ")
        )
        return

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
    await msg.answer(f"✅ {_already_text(me, lang)}", reply_markup=MENU(lang))


def _already_text(me: dict, lang: str) -> str:
    """"Hisobingiz bor" matni. Pochta 0017 dan keyin BO'LMASLIGI mumkin."""
    email = me.get("corporate_email")
    return (
        tr("reg.already", lang, email=email) if email
        else tr("reg.already_no_email", lang)
    )


async def _ask_confirm(msg: Message, yes: str, no: str, question: str) -> None:
    """Brauzerdan kelgan so'rovni tasdiqlashni so'raydi.

    `callback_data` chaqiruvchida TO'LIQ yoziladi, bu yerda qurilmaydi:
    `test_m28` manbadagi prefikslarni o'qib 64 baytlik Telegram chegarasini
    qo'riqlaydi, va hisoblangan prefiksni u ko'ra olmasdi.
    """
    kb = InlineKeyboardBuilder()
    kb.button(text=tr("common.yes", "UZ"), callback_data=yes)
    kb.button(text=tr("common.no", "UZ"), callback_data=no)
    kb.adjust(2)
    await msg.answer(question, reply_markup=kb.as_markup())


@router.callback_query(F.data.startswith("rg:"))
async def register_web_decision(cb: CallbackQuery, state: FSMContext) -> None:
    """Web'da to'ldirilgan forma: [Ha] bosilsa hisob YARATILADI."""
    try:
        _, decision, token = cb.data.split(":", 2)
    except ValueError:
        await cb.answer()
        return
    await cb.answer()
    # Qaror bir marta — tugmalar qolsa qayta bosilib "havola yaroqsiz" chiqardi.
    await close_buttons(cb)
    if decision != "y":
        await cb.message.answer(tr("reg.cancelled", "UZ"))
        return
    try:
        await api.register_web_confirm(token, cb.from_user.id)
    except api.BackendError as exc:
        await cb.message.answer(exc.detail)
        return
    # Oqim o'rtasida botda ham ro'yxatdan o'tayotgan bo'lsa, u endi keraksiz.
    await state.clear()
    me = await api.get_me(cb.from_user.id)
    lang = me.get("language", "UZ")
    await cb.message.answer(tr("reg.web_done", lang), reply_markup=MENU(lang))


@router.callback_query(F.data.startswith("lg:"))
async def telegram_login_decision(cb: CallbackQuery) -> None:
    """"Telegram orqali kirish": [Ha] bosilsa brauzer JWT oladi."""
    try:
        _, decision, token = cb.data.split(":", 2)
    except ValueError:
        await cb.answer()
        return
    await cb.answer()
    # Qaror bir marta — tugmalar qolsa qayta bosilib "havola yaroqsiz" chiqardi.
    await close_buttons(cb)
    if decision != "y":
        await cb.message.answer(tr("reg.cancelled", "UZ"))
        return
    try:
        result = await api.telegram_login_confirm(token, cb.from_user.id)
    except api.BackendError as exc:
        await cb.message.answer(exc.detail)
        return
    await cb.message.answer(result["detail"])

# ── Parol o'rnatishni tasdiqlash (qaror E/Q) ───────────────────────────────

@router.callback_query(F.data.startswith("pw:"))
async def password_decision(cb: CallbackQuery, state: FSMContext) -> None:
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

    await close_buttons(cb)
    try:
        result = await api.password_confirm(token, cb.from_user.id, decision == "y")
    except api.BackendError as exc:
        await cb.answer()
        await cb.message.answer(exc.detail)
        return

    await cb.answer()
    if "link" not in result:  # rad etildi — havola yo'q
        await cb.message.answer(result["detail"])
        return
    await send_secret_link(
        cb.message, result["detail"], result["link"],
        await lang_of(state, cb.from_user.id),
    )
