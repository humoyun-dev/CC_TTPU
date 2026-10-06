"""Talabaning roziligi — korxonaga ma'lumot ulashish uchun YAGONA asos (reja §8).

Bu modul bitta savolga javob beradi: **shu talabaning ma'lumotini shu korxonaga
(yoki shu vakansiya bo'yicha) hozir berish mumkinmi?**

Ro'yxat a'zoligi bu savolga javob EMAS (reja §8: "ro'yxat a'zoligi o'z-o'zidan
hujjat ulashish huquqini bermasin"). Shuning uchun rozilik ikki joyda QAYTA
tekshiriladi: taqdim etish amalida va hujjat/dosye yaratilganda. Bir joyda
tekshirib "keyin ishonaverish" — aynan shu naqsh rozilikni dekoratsiyaga
aylantiradi.
"""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import and_, false, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.placement import ConsentRecord
from app.models.user import User

logger = logging.getLogger("ttpu.consent")

# Talaba AYNAN QAYSI matnga rozi bo'lgani. Matn o'zgarsa bu versiya o'zgaradi va
# eski rozilik yangi matnni QOPLAMAYDI — yangi rozilik so'raladi.
TEXT_VERSION = "v1"

# Standart ruxsat etilgan maydonlar to'plami (qaror V).
#
# `match_score` va `ai_reasoning` bu ro'yxatda ATAYLAB YO'Q:
#   - ular AI ning ICHKI bahosi, xodim tasdiqlagan ma'lumot emas (qaror I:
#     korxonaga faqat `STAFF_VERIFIED` ma'lumot boradi);
#   - korxona "X bo'yicha kuchsiz" degan AI izohini o'qisa, bu talabaga ZARAR
#     yetkazadi va u bunga rozilik bermagan.
# Ular xodim panelida ko'rinadi — u yerda ichki baho o'z joyida.
DEFAULT_ALLOWED_FIELDS: tuple[str, ...] = (
    "name",
    "student_id_number",
    "program",
    "current_gpa",
    "graduation_year",
    "language_level",
    "verified_skills",
)


def _scope_filter(company_id: uuid.UUID | None, job_id: uuid.UUID | None):
    """Doira mosligi sharti (qaror U).

    Ikki xil rozilik bor va ular BIR XIL EMAS:
      - VAKANSIYA doirasi (`job_id` to'lgan) — faqat SHU vakansiya uchun;
      - KORXONA doirasi (`job_id IS NULL`, `company_id` to'lgan) — shu
        korxonaning har qanday vakansiyasi uchun.

    Vakansiya doirasidagi rozilik o'sha korxonaning BOSHQA vakansiyasini
    qoplamaydi. Aks holda talaba bitta vakansiyaga rozi bo'lib, o'zi
    ko'rmagan boshqa lavozimlarga ham "rozi" bo'lib qolardi.
    """
    branches = []
    if job_id is not None:
        # VAKANSIYA doirasi KORXONA bilan BIRGA tekshiriladi.
        #
        # Ilgari faqat `job_id` solishtirilardi va bu TESHIK edi: vakansiyaning
        # `company_id` maydoni tahrirlanadi (JobUpdate), ya'ni talaba A
        # korxonaga rozilik bergandan keyin vakansiya B korxonaga o'tkazilsa,
        # ESKI rozilik yangi korxona uchun ham kuchda deb hisoblanardi va
        # ma'lumot B ga eksport qilinardi.
        #
        # Endi korxona almashsa rozilik MOS KELMAYDI — tizim yopiq holatga
        # tushadi va qayta rozilik talab qilinadi. `job_service.update` esa
        # bunday almashtirishni umuman rad etadi (ikki qatlamli himoya).
        job_branch = ConsentRecord.job_id == job_id
        if company_id is not None:
            job_branch = and_(job_branch, ConsentRecord.company_id == company_id)
        branches.append(job_branch)
    if company_id is not None:
        branches.append(
            (ConsentRecord.job_id.is_(None)) & (ConsentRecord.company_id == company_id)
        )
    if not branches:
        # Doirasiz so'rov — "hammaga roziman" roziligi YO'Q (DB'da ham CHECK bor).
        # ANIQ `false()` qaytariladi: bo'sh shart qoldirilsa so'rov JIMGINA
        # hamma rozilikni qaytarib, doira tekshiruvi yo'qolardi.
        return false()
    return or_(*branches)


async def active_for(
    db: AsyncSession,
    student_id: uuid.UUID,
    *,
    company_id: uuid.UUID | None = None,
    job_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> ConsentRecord | None:
    """Hozir KUCHDA bo'lgan rozilik yoki `None`.

    Bekor qilingan (`revoked_at`) rozilik qaytarilmaydi — reja §8: "rozilik
    bekor qilinsa keyingi kirishni to'xtat".
    """
    moment = now or datetime.now(UTC)
    rows = (
        await db.execute(
            select(ConsentRecord)
            .where(
                ConsentRecord.student_id == student_id,
                ConsentRecord.revoked_at.is_(None),
                ConsentRecord.granted_at <= moment,
                _scope_filter(company_id, job_id),
            )
            # Vakansiya doirasi aniqroq — u birinchi qaytadi.
            .order_by(ConsentRecord.job_id.is_(None), ConsentRecord.granted_at.desc())
        )
    ).scalars()
    return next(iter(rows), None)


async def active_for_many(
    db: AsyncSession,
    student_ids: list[uuid.UUID],
    *,
    company_id: uuid.UUID | None = None,
    job_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> dict[uuid.UUID, ConsentRecord]:
    """Bir nechta talaba uchun bitta so'rovda.

    Dosyeda 50 nomzod bo'lishi mumkin — har biriga alohida so'rov (N+1) PDF
    yaratishni sekinlashtirardi va bu hech qanday xavfsizlik bermaydi.
    """
    if not student_ids:
        return {}
    moment = now or datetime.now(UTC)
    rows = list(
        (
            await db.execute(
                select(ConsentRecord)
                .where(
                    ConsentRecord.student_id.in_(student_ids),
                    ConsentRecord.revoked_at.is_(None),
                    ConsentRecord.granted_at <= moment,
                    _scope_filter(company_id, job_id),
                )
                .order_by(ConsentRecord.job_id.is_(None), ConsentRecord.granted_at.desc())
            )
        ).scalars()
    )
    out: dict[uuid.UUID, ConsentRecord] = {}
    for row in rows:
        # Tartib tufayli BIRINCHI topilgan eng aniq rozilik — keyingilari
        # ustiga yozilmaydi.
        out.setdefault(row.student_id, row)
    return out


async def grant(
    db: AsyncSession,
    student_id: uuid.UUID,
    *,
    company_id: uuid.UUID | None = None,
    job_id: uuid.UUID | None = None,
    channel: str,
    ip: str | None = None,
    allowed_fields: list[str] | None = None,
    allowed_document_ids: list[str] | None = None,
) -> ConsentRecord:
    """Rozilik yozadi. IDEMPOTENT: shu doirada kuchda rozilik bo'lsa u qaytadi.

    Nega idempotent: talaba botda tugmani ikki marta bossa (yoki web va bot
    ikkalasidan javob bersa) ikkita rozilik qatori paydo bo'lardi va bekor
    qilish BITTASINI bekor qilib, ikkinchisi kuchda qolardi — ya'ni "bekor
    qildim" tugmasi jimgina ishlamas edi.
    """
    if company_id is None and job_id is None:
        # DB'da ham CHECK bor, lekin bu yerda tushunarli xato beriladi.
        raise ValueError("rozilik doirasi SHART: company_id yoki job_id")

    existing = await active_for(db, student_id, company_id=company_id, job_id=job_id)
    if existing is not None and existing.text_version == TEXT_VERSION:
        # Yangi tanlangan hujjatlar QO'SHILADI (ilgari jimgina tashlanardi:
        # talaba "tanladim" derdi, korxona esa ko'rmasdi). Avval ruxsat
        # berilganlari olinmaydi — rozilikni toraytirish bekor qilish orqali.
        added = [d for d in (allowed_document_ids or []) if d not in (existing.allowed_document_ids or [])]
        # Faqat AYNAN shu vakansiya doirasidagi roziliga: korxona darajasidagi
        # rozilikka qo'shilsa, bitta vakansiya uchun tanlangan hujjat korxonaning
        # BARCHA vakansiyalariga ochilib qolardi (qaror U — doira).
        if added and existing.job_id == job_id:
            existing.allowed_document_ids = [*(existing.allowed_document_ids or []), *added]
            await db.flush()
        return existing

    consent = ConsentRecord(
        student_id=student_id,
        company_id=company_id,
        job_id=job_id,
        allowed_fields=list(allowed_fields or DEFAULT_ALLOWED_FIELDS),
        allowed_document_ids=list(allowed_document_ids or []),
        text_version=TEXT_VERSION,
        granted_at=datetime.now(UTC),
        channel=channel,
        ip=ip,
    )
    db.add(consent)
    await db.flush()
    await db.refresh(consent, ["created_at", "updated_at"])
    return consent


async def revoke(
    db: AsyncSession, consent: ConsentRecord, *, actor: User | None = None
) -> ConsentRecord:
    """Rozilikni bekor qiladi.

    KAFOLAT CHEGARASI (reja §8): bu keyingi kirishni to'xtatadi. Korxona
    ALLAQACHON yuklab olgan PDF yoki ko'rgan ma'lumotni qaytarib olish
    KAFOLATLANMAYDI — UI matnida ham shunday yozilishi shart, aks holda talaba
    "o'chirildi" deb tushunardi.
    """
    if consent.revoked_at is not None:
        return consent
    consent.revoked_at = datetime.now(UTC)
    consent.revoked_by = actor.id if actor else None
    await db.flush()
    return consent


def filter_for_employer(payload: dict, consent: ConsentRecord) -> dict:
    """Korxonaga ketadigan lug'atni rozilikdagi maydonlar bilan CHEKLAYDI.

    Bu funksiya rozilikni "dekoratsiya" bo'lishdan saqlaydi: `allowed_fields`
    saqlanib, lekin hech qayerda o'qilmasa, talaba nimaga rozi bo'lgani
    ahamiyatsiz bo'lib qolardi.

    Nomaʼlum kalit JIMGINA tushib qolmaydi — chaqiruvchi to'plamni o'zi
    bilishi kerak; shuning uchun ro'yxatga kirmagan kalit shunchaki
    o'tkazilmaydi va bu holat logga yoziladi (rivojlanish paytida sezilsin).
    """
    allowed = set(consent.allowed_fields or ())
    dropped = [k for k in payload if k not in allowed]
    if dropped:
        logger.debug("rozilik %s: %s maydonlari chiqarilmadi", consent.id, dropped)
    return {k: v for k, v in payload.items() if k in allowed}
