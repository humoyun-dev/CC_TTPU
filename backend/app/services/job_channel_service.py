"""Ommaviy vakansiyani Telegram kanaliga joylash (reja §7).

Reja §7 qabul mezoni: "yopiq vakansiya kanalga publish qilinmaydi."

Bu yo'l ATAYLAB publish qo'riqchisi BILAN BIRGA yozildi: qo'riqchini keyin
qo'shish kechikadi, chunki publish oldin ishga tushib ketadi.

QO'RIQCHI UCH QATLAMDA (har biri boshqa nosozlikka qarshi):
  1. `visibility is PRIVATE` -> 409. Xodimga SABAB aytiladi;
  2. `ck_jobs_private_not_posted` CHECK — kodni o'zgartirgan har qanday
     kelajakdagi yo'l (yangi endpoint, qo'lda SQL, migratsiya) uchun;
  3. matn `Visibility.PUBLIC` bo'lmagan vakansiya uchun UMUMAN qurilmaydi
     (`_post_text` chaqirilmaydi) — ya'ni tasodifiy log yoki xato matnida
     ham yopiq vakansiya mazmuni chiqmaydi.

KANAL POSTI TILI: bitta — kanalning o'zi bitta. Uch tilli renderlash bu
yerda ma'nosiz: bir postni uch tilda yozib yuborsak kanal uch barobar
shovqinli bo'ladi, uch alohida kanal esa hozir yo'q. Universitet tili
o'zbekcha, shuning uchun post UZ katalogidan renderlanadi. Talaba batafsil
ma'lumotni O'Z TILIDA botda/portalda ko'radi — havola shu uchun bor.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import notifications
from app.core.config import settings
from app.core.delivery import SendResult
from app.core.i18n import t
from app.models.enums import JobStatus, UserLanguage, Visibility
from app.models.job import Job

logger = logging.getLogger("ttpu.job.channel")

_LANG = UserLanguage.UZ


def _deep_link(job: Job) -> str | None:
    """Botga o'tish havolasi. Username sozlanmagan bo'lsa `None`."""
    bot = settings.TELEGRAM_BOT_USERNAME.lstrip("@")
    if not bot:
        return None
    return f"https://t.me/{bot}?start=job_{job.id}"


def _post_text(job: Job, program_name: str) -> str:
    """Kanal posti matni. FAQAT PUBLIC vakansiya uchun chaqiriladi.

    Korxona nomi ATAYLAB KO'RINADI. `mask_job_context` (tashqi AI uchun)
    uni yashiradi, chunki u yerda maqsad — vakansiyani korxonaga bog'lab
    qo'ymaslik. Kanal posti esa ommaviy e'lon: korxona nomi e'lonning
    MA'NOSI, uni yashirish talabani chalg'itadi.
    """
    lines = [
        f"📢 {job.title}",
        f"🏢 {job.company_name}",
        f"🎓 {program_name}",
    ]
    if job.work_mode:
        lines.append(f"💼 {t(f'work_mode.{job.work_mode.value}', _LANG)}")
    if job.headcount:
        lines.append(f"👥 {t('channel.headcount', _LANG)}: {job.headcount}")
    if job.deadline:
        lines.append(f"🗓 {t('channel.deadline', _LANG)}: {job.deadline.isoformat()}")
    if job.min_language_level:
        lines.append(f"🗣 {job.min_language_level.value}")
    if job.required_skills:
        lines.append("🛠 " + ", ".join(job.required_skills[:8]))

    # Tavsif QISQARTIRILADI: Telegram matn limiti 4096 belgi va uzun post
    # kanalda o'qilmaydi. Batafsili botda/portalda.
    desc = " ".join(job.description.split())
    if len(desc) > 600:
        desc = desc[:600].rsplit(" ", 1)[0] + "…"
    lines += ["", desc, ""]

    link = _deep_link(job)
    lines.append(
        f"{t('channel.apply', _LANG)}: {link}" if link else t("channel.apply_no_link", _LANG)
    )
    return "\n".join(lines)


def _refuse(job: Job) -> str | None:
    """Publish MUMKIN EMASmi? Sabab matni yoki `None`."""
    if job.visibility is not Visibility.PUBLIC:
        # Reja §7 mezoni. Bu 404 EMAS: xodim vakansiyani ko'rish huquqiga
        # ega (u shu yerga yetib keldi), faqat AMAL man qilingan — 404
        # bergan bo'lsak, u vakansiya o'chib ketgan deb o'ylardi.
        return t("channel.refuse_private", _LANG)
    if job.status is not JobStatus.ACTIVE:
        # DRAFT hali tayyor emas, CLOSED/ARCHIVED esa endi qabul qilmaydi.
        # Ikkinchisi muhimroq: yopilgan vakansiyaga ariza kelsa, talaba
        # javob kutib qoladi va hech kim javob bermaydi.
        return t("channel.refuse_status", _LANG)
    if job.channel_message_id:
        # Idempotentlik: ikkinchi post talabalarga bir vakansiyani ikki
        # marta ko'rsatadi va biri eskirganda qaysi biri haqiqiy ekani
        # bilinmaydi.
        return t("channel.refuse_posted", _LANG)
    return None


async def publish(db: AsyncSession, job: Job, *, program_name: str) -> SendResult:
    """Vakansiyani kanalga joylaydi va `channel_message_id` ni yozadi.

    COMMIT QILMAYDI — chaqiruvchi (endpoint) audit qatori bilan birga
    commit qiladi.

    CHEGARA (noaniq natija): Telegram javobini kutib olmasak, post ketgan-
    ketmagani BILINMAYDI. Bunday holda ustun BO'SH qoladi (aks holda hech
    joylanmagan vakansiya "joylangan" bo'lib qolardi va uni qayta joylash
    imkonsiz bo'lardi), ya'ni xodim qayta bosganda TAKROR post ketishi
    mumkin. Shuning uchun `ambiguous` natija xodimga MATN bilan aytiladi —
    u avval kanalni ochib ko'radi.
    """
    if not settings.TELEGRAM_CHANNEL_ID:
        # Sozlanmagan holatda "OK" qaytarish eng yomon variant bo'lardi:
        # xodim e'lon ketdi deb o'ylab, talabalarni kutib o'tirardi.
        raise HTTPException(status_code=503, detail=t("channel.not_configured", _LANG))

    reason = _refuse(job)
    if reason:
        raise HTTPException(status_code=409, detail=reason)

    result = await notifications.send_message(
        settings.TELEGRAM_CHANNEL_ID, _post_text(job, program_name)
    )
    if not result.ok:
        logger.warning("kanalga joylanmadi (%s): %s", job.id, result.error)
        return result

    # 200 kelib message_id o'qilmagan holat: "joylandi, lekin ID yo'q".
    # Ustunni bo'sh qoldirsak xodim qayta bosib TAKROR post yuborardi.
    job.channel_message_id = result.message_id or "?"
    job.channel_posted_at = datetime.now(UTC)
    return result
