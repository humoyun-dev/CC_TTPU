"""Chiquvchi pochta — tasdiqlash havolasi (best-effort, sinxron SMTP threadpool'da).

MODUL NOMI `email.py` EMAS: u stdlib'ning `email` paketini soyalaydi va
`app/core/` sys.path'ga tushgan har qanday holatda (masalan modulni to'g'ridan
to'g'ri ishga tushirganda) `smtplib` -> `email.utils` importi yiqiladi.

`SMTP_HOST` bo'sh bo'lsa xat YUBORILMAYDI: havola `logger.warning` bilan yoziladi.
Bu dev uchun ataylab qilingan — tasdiqlash oqimi SMTP'siz ham uchidan-uchiga
sinaladi. Prodda `SMTP_HOST` berilishi SHART (docs/security-checklist.md).

Yangi bog'liqlik qo'shilmadi: stdlib `smtplib` + `run_in_threadpool`.
"""
from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.i18n import t

logger = logging.getLogger("ttpu.email")


def _send_sync(to: str, subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"] = settings.SMTP_FROM
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)

    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as smtp:
        if settings.SMTP_STARTTLS:
            smtp.starttls()
        if settings.SMTP_USER:
            smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        smtp.send_message(msg)


async def send(to: str, subject: str, body: str) -> bool:
    """Xat yuboradi. SMTP sozlanmagan yoki xato bo'lsa False (chaqiruvchi oqim buzilmaydi)."""
    if not settings.SMTP_HOST:
        # Havola 24 soatlik KIRISH KREDITI. Uni faqat development loglariga
        # chiqaramiz; staging/prod'da logga token tushmaydi (config.py prod'da
        # SMTP_HOST'siz umuman ko'tarilmaydi).
        if settings.is_dev:
            logger.warning("SMTP sozlanmagan — xat YUBORILMADI. %s uchun matn:\n%s", to, body)
        else:
            logger.error("SMTP sozlanmagan — %s ga xat yuborilmadi (havola logga YOZILMADI)", to)
        return False
    try:
        await run_in_threadpool(_send_sync, to, subject, body)
        return True
    except Exception as exc:  # noqa: BLE001 — pochta ixtiyoriy, ro'yxatdan o'tish buzilmasin
        logger.warning("SMTP xatosi (%s): %s", to, exc)
        return False


async def send_verification(to: str, link: str, lang: str | None = None) -> bool:
    return await send(
        to,
        t("email.verify_subject", lang),
        t("email.verify_body", lang, link=link, hours=settings.EMAIL_VERIFY_TTL_HOURS),
    )
