"""Telegram push-bildirishnomalari — yupqa wrapper (best-effort).

Bot alohida jarayon (aiogram polling), lekin oddiy xabar yuborish uchun to'liq
bot kerak emas — Telegram Bot API ga to'g'ridan-to'g'ri HTTP POST yetarli.
Xato bo'lsa faqat log — chaqiruvchi oqim (verifikatsiya) buzilmaydi.
"""
from __future__ import annotations

import logging

import httpx

from app.core.config import settings
from app.core.i18n import t
from app.models.enums import DocStatus, DocType, UserLanguage
from app.models.user import User

logger = logging.getLogger("ttpu.notify")

_API = "https://api.telegram.org"


async def send_message(chat_id: int, text: str) -> bool:
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(
                f"{_API}/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage",
                json={"chat_id": chat_id, "text": text},
            )
        if r.status_code != 200:
            logger.warning("Telegram sendMessage %s: %s", r.status_code, r.text[:200])
            return False
        return True
    except Exception as exc:  # noqa: BLE001 — bildirishnoma ixtiyoriy
        logger.warning("Telegram sendMessage xatosi: %s", exc)
        return False


def _doc_label(doc_type: DocType, lang: UserLanguage) -> str:
    return t(f"doctype.{doc_type.value}", lang)


async def notify_document_result(
    user: User, doc_type: DocType, status: DocStatus, reason: str | None = None
) -> None:
    """Verifikatsiya natijasini talabaga yuboradi (agar Telegram bog'langan bo'lsa)."""
    if not user.telegram_id:
        return
    lang = user.language
    label = _doc_label(doc_type, lang)
    key = {
        DocStatus.AI_VERIFIED: "notify.doc_verified",
        DocStatus.NEEDS_REVIEW: "notify.doc_review",
        DocStatus.REJECTED: "notify.doc_rejected",
    }.get(status)
    if key is None:
        return
    text = t(key, lang, doc_type=label, reason=reason or "—")
    await send_message(user.telegram_id, text)
