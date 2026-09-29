"""Telegram push-bildirishnomalari — yupqa wrapper (best-effort).

Bot alohida jarayon (aiogram polling), lekin oddiy xabar yuborish uchun to'liq
bot kerak emas — Telegram Bot API ga to'g'ridan-to'g'ri HTTP POST yetarli.
Xato bo'lsa faqat log — chaqiruvchi oqim (verifikatsiya) buzilmaydi.
"""
from __future__ import annotations

import logging

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.delivery import SendResult, clip
from app.models.document import StudentDocument
from app.models.enums import DocStatus, NotificationChannel
from app.models.user import User

logger = logging.getLogger("ttpu.notify")

_API = "https://api.telegram.org"


async def send_message(
    chat_id: int | str, text: str, *, reply_markup: dict | None = None
) -> SendResult:
    """Bot API'ga to'g'ridan-to'g'ri POST — bot jarayoni kerak emas.

    `reply_markup` inline klaviatura uchun (qaror E: "Bu siz bo'ldingizmi?"
    tasdiqlash tugmalari). Tugma bosilganda callback BOT jarayoniga tushadi.

    `SendResult` qaytaradi, `bool` emas (reja §9): `message_id` va HAQIQIY xato
    matni saqlanishi kerak. `__bool__` aniqlangani uchun eski `if not sent:`
    ko'rinishidagi chaqiruvlar o'zgarishsiz ishlaydi.

    TIMEOUT ALOHIDA: Telegram javobini kutib olmasak, xabar ketgan-ketmagani
    BILINMAYDI. Bunday natija `ambiguous=True` bilan qaytadi va qayta urinish
    TAKRORIY xabarga olib kelishi mumkin — exactly-once yo'q va da'vo ham
    qilinmaydi.
    """
    payload: dict = {"chat_id": chat_id, "text": text}
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(
                f"{_API}/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage",
                json=payload,
            )
    except httpx.TimeoutException as exc:
        logger.warning("Telegram sendMessage TIMEOUT: %s", exc)
        return SendResult.failed(
            clip(f"NOANIQ (timeout): xabar ketgan bo'lishi MUMKIN — {exc}"),
            ambiguous=True,
        )
    except Exception as exc:  # noqa: BLE001 — bildirishnoma ixtiyoriy
        # Ulanish uzilishi ham noaniq: so'rov serverga yetib borgan bo'lishi
        # mumkin. Shuning uchun bu ham `ambiguous`.
        logger.warning("Telegram sendMessage xatosi: %s", exc)
        return SendResult.failed(clip(f"NOANIQ (transport): {exc}"), ambiguous=True)

    if r.status_code != 200:
        # Telegram xato sababini JSON'da beradi (`description`) — u operatorga
        # kerak. Ilgari bu faqat logga tushib, `last_error` ga umumiy matn
        # yozilardi.
        detail = r.text[:300]
        try:
            detail = r.json().get("description") or detail
        except Exception:  # noqa: BLE001 — JSON bo'lmasa xom matn qoladi
            pass
        logger.warning("Telegram sendMessage %s: %s", r.status_code, detail)
        return SendResult.failed(clip(f"Telegram {r.status_code}: {detail}"))

    # `result.message_id` — reja §9 talab qiladigan "provider message ID".
    message_id = None
    try:
        message_id = str(r.json()["result"]["message_id"])
    except Exception:  # noqa: BLE001
        # 200 kelgan, lekin ID o'qilmadi: yuborilgan deb hisoblaymiz (aks holda
        # qator qayta urinib, talaba xabarni ikki marta olardi), lekin ID yo'q.
        logger.warning("Telegram 200 qaytardi, lekin message_id o'qilmadi")
    return SendResult.sent(message_id)


_RESULT_KEYS = {
    DocStatus.AI_VERIFIED: "notify.doc_verified",
    DocStatus.NEEDS_REVIEW: "notify.doc_review",
    DocStatus.REJECTED: "notify.doc_rejected",
}


async def notify_document_result(db: AsyncSession, user: User, doc: StudentDocument) -> None:
    """Tekshiruv natijasini talabaga NAVBATGA qo'yadi — hujjat bilan BIR tranzaksiyada.

    Ilgari to'g'ridan-to'g'ri Telegramga yuborilardi: Telegram o'sha payt javob
    bermasa xabar YO'QOLARDI (qayta urinish yo'q) va saytdagi «Bildirishnomalar»da
    umuman ko'rinmasdi (jonli sinov, 2026-09-26). Navbat ikkalasini hal qiladi.
    """
    from app.services import outbox_service  # lokal: core -> services aylanmasin

    key = _RESULT_KEYS.get(doc.status)
    if key is None:
        return
    await outbox_service.enqueue(
        db,
        channel=NotificationChannel.TELEGRAM if user.telegram_id else NotificationChannel.EMAIL,
        recipient_user_id=user.id,
        template_key=key,
        # Bitta hujjat, bitta natija -> bitta xabar (worker qayta urinsa ham).
        dedup_key=f"document:{doc.id}:{doc.status.value}",
        # Hujjat turi tarjima KALITI bilan — talaba o'z tilida ko'radi.
        payload={"doc_type": f"@doctype.{doc.doc_type.value}", "reason": doc.review_notes or "—"},
        language=user.language,
    )
