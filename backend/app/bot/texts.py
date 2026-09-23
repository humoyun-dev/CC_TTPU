"""Bot matnlari va klaviaturalari.

Matnlar ALOHIDA katalogda emas — backend `app/core/i18n.t()` ishlatiladi
(`app/locales/*.json`). Sabab: ikkinchi katalog ikkinchi paritet testini talab
qilardi, va bot bilan API bir xil tushunchalarni turlicha atab qo'yishi mumkin
edi. Mavjud `test_locale_files_have_identical_keys` endi bot matnlarini ham
qoplaydi.

Ilgari bot chrome'i faqat o'zbekcha edi. Endi til hisob yaratilishidan OLDIN
tanlanadi (ro'yxatdan o'tish oqimining birinchi qadami), shuning uchun har bir
yozuv tilga bog'liq.
"""
from __future__ import annotations

import html
import re

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)

from app.core.i18n import t as tr

__all__ = ["MENU", "md_to_html", "send_secret_link", "tr"]

# (tarjima kaliti, emoji) — tugma matni `emoji + tarjima`.
# Handlerlar tugmani MATNI bo'yicha tanigani uchun (`F.text == ...`) mos
# tekshiruv `is_menu(text, key)` orqali qilinadi: uchta tilda uchta matn bor.
_MENU_ITEMS = (
    ("menu.jobs", "💼"),
    ("menu.request", "🙋"),
    ("menu.my_requests", "📋"),
    ("menu.applications", "📝"),
    ("menu.followups", "🔔"),
    ("menu.consents", "🔐"),
    ("menu.documents", "📄"),
    ("menu.upload", "⬆️"),
    ("menu.assistant", "💬"),
    ("menu.language", "🌐"),
    ("menu.web_password", "🔑"),
    ("menu.next_steps", "🧭"),
)


def menu_label(key: str, lang: str) -> str:
    emoji = dict(_MENU_ITEMS)[key]
    return f"{emoji} {tr(key, lang)}"


def MENU(lang: str = "UZ") -> ReplyKeyboardMarkup:  # noqa: N802 — klaviatura fabrikasi
    """Asosiy menyu — foydalanuvchi tilida."""
    rows = [
        [KeyboardButton(text=menu_label("menu.request", lang)),
         KeyboardButton(text=menu_label("menu.my_requests", lang))],
        [KeyboardButton(text=menu_label("menu.jobs", lang)),
         KeyboardButton(text=menu_label("menu.applications", lang))],
        [KeyboardButton(text=menu_label("menu.followups", lang)),
         KeyboardButton(text=menu_label("menu.consents", lang))],
        [KeyboardButton(text=menu_label("menu.documents", lang)),
         KeyboardButton(text=menu_label("menu.upload", lang))],
        [KeyboardButton(text=menu_label("menu.assistant", lang)),
         KeyboardButton(text=menu_label("menu.language", lang))],
        # Web'ga kirish uchun parol. Botdan ro'yxatdan o'tgan talabada pochta
        # YO'Q (0017), ya'ni `/auth/password/reset` (pochta bilan ishlaydi)
        # unga yaramaydi — bu tugma uning yagona yo'li.
        [KeyboardButton(text=menu_label("menu.next_steps", lang)),
         KeyboardButton(text=menu_label("menu.web_password", lang))],
    ]
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def is_menu(text: str | None, key: str) -> bool:
    """Tugma bosilganini ANIQLAYDI — uchala tilda ham.

    `F.text == "💼 Vakansiyalar"` bilan taqqoslash faqat o'zbekcha ishlardi:
    RU/EN foydalanuvchi tugmani bosganda bot javob bermasdi. Til foydalanuvchi
    profilida, handler esa uni bilishidan OLDIN xabarni tanishi kerak, shuning
    uchun uchala variant bilan solishtiramiz.
    """
    if not text:
        return False
    return text in {menu_label(key, lang) for lang in ("UZ", "RU", "EN")}


async def lang_of(state, telegram_id: int) -> str:
    """Foydalanuvchi tili — avval FSM'dan, bo'lmasa backenddan (va keshlanadi).

    Menyuni qayta yuborishda har safar `GET /auth/me` chaqirish ortiqcha, lekin
    standart "UZ" ga tushib qolish RU/EN foydalanuvchiga o'zbekcha tugmalarni
    ko'rsatardi. Shuning uchun bir marta so'ralib FSM'ga yoziladi.
    """
    data = await state.get_data()
    cached = data.get("language")
    if cached:
        return cached
    from app.bot import api_client as api  # lokal import: aylanma bog'liqlik bo'lmasin

    try:
        lang = (await api.get_me(telegram_id)).get("language", "UZ")
    except api.BackendError:
        return "UZ"
    await state.update_data(language=lang)
    return lang


def menu_btn(key: str):
    """Menyu tugmasi filtri — UCHALA tilda ham tanilsin.

    `F.text == "💼 Vakansiyalar"` faqat o'zbekcha ishlardi: tilini RU/EN qilgan
    talaba tugmani bosganda bot UMUMAN javob bermasdi (xato ham chiqmasdi —
    handler shunchaki mos kelmasdi).
    """
    def _matches(message) -> bool:
        return is_menu(getattr(message, "text", None), key)

    return _matches


async def send_secret_link(message: Message, text: str, url: str, lang: str) -> None:
    """Maxfiy havolani matnda emas, "Ochish" TUGMASI ichida yuboradi.

    Yalang'och URL chatda ko'rinib turadi va nusxalanadi. `protect_content`
    xabarni forward/saqlashni ham yopadi: parol havolasi boshqa chatga
    o'tib ketmasin.

    Telegram TLD'siz hostni (`localhost`) URL deb tan olmaydi — tugma rad
    etiladi, matndagi havola esa bosilmaydi. `127.0.0.1` o'tadi, shuning
    uchun dev'da almashtiramiz; prod'da PUBLIC_BASE_URL haqiqiy domen.
    """
    url = url.replace("://localhost", "://127.0.0.1", 1)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=tr("common.open", lang), url=url)]]
    )
    try:
        await message.answer(text, reply_markup=kb, protect_content=True)
    except TelegramBadRequest:
        # Boshqa TLD'siz host (masalan `http://server:8080`) — tugmasiz bo'lsa
        # ham havola yetib borsin, aks holda talaba parol qo'ya olmaydi.
        await message.answer(f"{text}\n\n{url}", protect_content=True)


_BOLD = re.compile(r"\*\*(.+?)\*\*")
# Faqat belgili ro'yxat: raqamli ("1. Savol") raqami bilan qoladi — tartib ma'noli.
_BULLET = re.compile(r"^\s*[*\-•]\s+", re.M)
_HEADING = re.compile(r"^\s*#{1,6}\s*(.+)$", re.M)


def md_to_html(text: str) -> str:
    """AI Markdown javobi -> Telegram HTML (bot `parse_mode=HTML` da ishlaydi).

    AVVAL ekranlash: AI javobidagi `<` yoki `&` ("a < b", "R&D") Telegram'da
    "can't parse entities" xatosi bilan BUTUN xabarni yiqitardi. Keyin
    faqat uchta shakl: sarlavha va `**qalin**` -> <b>, ro'yxat belgisi -> •.
    Qolgani oddiy matn bo'lib qoladi — to'liq Markdown parser kerak emas.
    """
    out = html.escape(text, quote=False)
    out = _HEADING.sub(r"<b>\1</b>", out)
    out = _BOLD.sub(r"<b>\1</b>", out)
    return _BULLET.sub("• ", out)
