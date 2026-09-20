"""Nomzodlik bosqichlari va QO'LDA natija qaydi (reja §8 bosqichlari, §9 natijasi).

Ikki narsa bu modulda yig'ilgan, chunki ikkisi bir xil qoidaga tayanadi:

1. **Ruxsat etilgan o'tishlar.** Reja §8: INTERNAL → INVITED →
   CONSENTED/DECLINED → SHARED → INTERVIEW → OFFERED → STARTED, va uchta
   terminal holat. Ilgari bu ketma-ketlik HECH QAYERDA yozilmagan edi: har
   joyda `candidacy.candidacy_status = X` qo'lda qo'yilardi, ya'ni
   `DECLINED` dan `SHARED` ga ham o'tib ketish mumkin edi va buni hech narsa
   to'xtatmasdi.

2. **Bosqichni o'tkazib yuborish.** Reja §8: "Xodim asosli holda bosqichni
   o'tkazib yuborsa, sabab va audit talab qil." Ya'ni o'tkazib yuborish
   TAQIQLANMAYDI — hayotda korxona to'g'ridan-to'g'ri ish taklif qilishi
   mumkin — lekin sababsiz o'tkazib yuborilmaydi.

`STARTED` uchun reja §9 alohida ma'lumot talab qiladi: korxona, lavozim,
boshlash sanasi, natija manbai va qayd etgan xodim. Ustunlar `applications` da
allaqachon bor (0005), lekin ularni YOZADIGAN kod yo'q edi.
"""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import audit
from app.services import survey_service
from app.models.application import Application
from app.models.company import Company
from app.models.enums import CandidacyStatus as CS
from app.models.enums import EmploymentStatus, SurveySource
from app.models.user import User
from app.schemas.survey import SurveyIn

logger = logging.getLogger("ttpu.candidacy")

# Odatdagi (ketma-ket) o'tishlar. Bu ro'yxatda YO'Q o'tish "o'tkazib yuborish"
# deb hisoblanadi va SABAB talab qiladi — taqiqlanmaydi.
NORMAL: dict[CS, frozenset[CS]] = {
    CS.INTERNAL: frozenset({CS.INVITED, CS.CANCELLED}),
    CS.INVITED: frozenset({CS.CONSENTED, CS.DECLINED, CS.CANCELLED}),
    CS.CONSENTED: frozenset({CS.SHARED, CS.WITHDRAWN, CS.CANCELLED}),
    CS.SHARED: frozenset({CS.INTERVIEW, CS.REJECTED, CS.WITHDRAWN, CS.CANCELLED}),
    CS.INTERVIEW: frozenset({CS.OFFERED, CS.REJECTED, CS.WITHDRAWN, CS.CANCELLED}),
    CS.OFFERED: frozenset({CS.STARTED, CS.REJECTED, CS.WITHDRAWN, CS.CANCELLED}),
    # STARTED — yakuniy muvaffaqiyat. Undan keyin bosqich yo'q; xato qayd
    # etilgan bo'lsa yangi qator emas, tuzatish kerak (audit tarixda qoladi).
    CS.STARTED: frozenset(),
    CS.DECLINED: frozenset(),
    CS.REJECTED: frozenset(),
    CS.WITHDRAWN: frozenset(),
    CS.CANCELLED: frozenset(),
}

# Yakunlangan holatlar: bulardan HECH QAYOQQA o'tilmaydi (o'tkazib yuborish
# bilan ham). Aks holda "talaba rad etdi" dan keyin xodim uni `SHARED` qilib
# qo'yishi mumkin bo'lardi — ya'ni rad etishning ma'nosi qolmasdi.
TERMINAL: frozenset[CS] = frozenset(
    {CS.STARTED, CS.DECLINED, CS.REJECTED, CS.WITHDRAWN, CS.CANCELLED}
)

# Natija manbai (reja §9). `applications.outcome_source` — `VARCHAR(20)`,
# DB'da CHECK yo'q, shuning uchun tekshiruv SHU YERDA va Pydantic sxemasida.
# ponytail: PG enum qilib migratsiya yozilmadi — qiymatlar ro'yxati kengayishi
# mumkin (masalan `EMPLOYER_LINK` Bosqich 6 da) va har safar `ALTER TYPE`
# yozishdan arzon. Chegara: xom SQL bilan yozilgan qator tekshirilmaydi.
OUTCOME_SOURCES: frozenset[str] = frozenset({"STAFF", "STUDENT", "EMPLOYER"})

# Bu holatlarga o'tilganda kuzatuv vazifalari TO'XTATILADI (reja §11).
# `TERMINAL` ning o'zi ishlatilmaydi: u "bu holatdan chiqib bo'lmaydi" degan
# boshqa qoida va ikkisi kelajakda ajralishi mumkin.
_STOPS_FOLLOWUP = TERMINAL


async def get_or_404(db: AsyncSession, candidacy_id: uuid.UUID) -> Application:
    row = (
        await db.execute(
            select(Application)
            .options(selectinload(Application.job), selectinload(Application.student))
            .where(Application.id == candidacy_id)
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Nomzodlik topilmadi")
    return row


def is_skip(old: CS, new: CS) -> bool:
    """O'tish odatdagi ketma-ketlikdan CHETGA chiqadimi."""
    return new not in NORMAL.get(old, frozenset())


async def record_outcome(
    db: AsyncSession,
    officer: User,
    candidacy: Application,
    *,
    new_status: CS,
    reason: str | None = None,
    outcome_source: str = "STAFF",
    started_on: date | None = None,
    started_company_id: uuid.UUID | None = None,
    started_position: str | None = None,
    ip: str | None = None,
) -> Application:
    """Xodim natijani QO'LDA qayd etadi (reja §9).

    IDEMPOTENT: holat allaqachon shunday bo'lsa yangi hodisa YARATILMAYDI
    (reja §9 qabul mezoni: "takroriy amal yangi ichki hodisa yaratmaydi").
    """
    old = candidacy.candidacy_status
    if old is new_status:
        # Takroriy amal — jimgina qaytadi. `status_event` yozilmaydi, aks holda
        # xodim tugmani ikki marta bosganda tarixda ikkita bir xil hodisa
        # paydo bo'lardi va "necha marta suhbatga chaqirildi" degan hisobot
        # yolg'on chiqardi.
        return candidacy

    if old in TERMINAL:
        raise HTTPException(
            status_code=409,
            detail=f"Nomzodlik yakunlangan ({old.value}) — holat o'zgartirilmaydi",
        )
    if outcome_source not in OUTCOME_SOURCES:
        raise HTTPException(
            status_code=422,
            detail=f"Natija manbai noto'g'ri: {outcome_source}",
        )

    skipped = is_skip(old, new_status)
    if skipped and not (reason or "").strip():
        # Reja §8: "Xodim asosli holda bosqichni o'tkazib yuborsa, sabab va
        # audit talab qil." Taqiqlamaymiz — hayotda korxona to'g'ridan-to'g'ri
        # ish taklif qilishi mumkin — lekin sababsiz emas.
        raise HTTPException(
            status_code=422,
            detail=f"{old.value} → {new_status.value} — bosqich o'tkazib "
                   "yuborilmoqda, SABAB majburiy",
        )

    if new_status is CS.STARTED:
        # Reja §9: STARTED uchun korxona, lavozim, boshlash sanasi, manba va
        # qayd etgan xodim SAQLANSIN. Yarim to'ldirilgan "ish boshladi" qaydi
        # hisobotda son bo'lib turadi-yu, "qayerda ishlaydi" savoliga javob
        # bermaydi — shuning uchun uchalasi MAJBURIY.
        missing = [
            name
            for name, value in (
                ("started_on", started_on),
                ("started_company_id", started_company_id),
                ("started_position", (started_position or "").strip() or None),
            )
            if value is None
        ]
        if missing:
            raise HTTPException(
                status_code=422,
                detail="Ish boshlash qaydi uchun majburiy maydonlar: "
                       + ", ".join(missing),
            )
        if started_on > date.today():
            # Kelajakdagi sana "boshladi" degani emas. Reja §3: "yuborildi",
            # "o'qildi", "javob berdi" ni aralashtirma — bu ham shu qoida:
            # "boshlaydi" va "boshladi" boshqa narsalar.
            raise HTTPException(
                status_code=422,
                detail="Boshlash sanasi kelajakda — hali ish boshlanmagan",
            )
        company = await db.get(Company, started_company_id)
        if company is None:
            raise HTTPException(status_code=422, detail="Korxona topilmadi")
        candidacy.started_on = started_on
        candidacy.started_company_id = started_company_id
        candidacy.started_position = started_position.strip()

        # BANDLIK HOLATI SNAPSHOT'i (reja §12, `SurveySource.PLACEMENT`).
        #
        # Busiz talaba ish boshlaganidan keyin ham so'rovnomasida `SEEKING`
        # bo'lib qolardi: `GET /admin/students?employment_status=SEEKING`
        # filtri uni "ish izlayotgan" deb ko'rsatib, xodim uni YANGI
        # ro'yxatlarga qo'shib yurardi. Enum izohi (`SurveySource.PLACEMENT` —
        # "STARTED nomzodlikdan avtomatik") bu halqani DA'VO qilardi, lekin
        # chaqiruvchi kod yo'q edi.
        #
        # `recorded_by` — xodim: hisobotda "o'zi bildirgan" bandlik bilan
        # "markaz tasdiqlagan" joylashish shu bilan ajratiladi (reja §12).
        await survey_service.record(
            db,
            candidacy.student_id,
            SurveyIn(
                status=EmploymentStatus.EMPLOYED,
                company_name=company.name,
                position=candidacy.started_position,
                # Bir nomzodlik uchun BITTA snapshot: qayd ikki marta
                # yuborilsa yangi so'rovnoma qatori paydo bo'lmaydi.
                idempotency_key=f"placement:{candidacy.id}",
            ),
            source=SurveySource.PLACEMENT,
            recorded_by=officer.id,
        )

    candidacy.candidacy_status = new_status
    candidacy.status_reason = (reason or "").strip() or None
    candidacy.outcome_source = outcome_source
    candidacy.outcome_recorded_by = officer.id
    candidacy.outcome_recorded_at = datetime.now(UTC)

    # Terminal holat sababsiz bo'lsa `status_event` `ValueError` beradi —
    # jimgina o'tib ketmaydi.
    audit.status_event(
        db,
        entity_type="application",
        entity_id=candidacy.id,
        old_status=old.value,
        new_status=new_status.value,
        source="web",
        actor=officer,
        reason=reason,
        meta={"outcome_source": outcome_source, "skipped_stage": skipped},
    )
    audit.record(
        db,
        action="candidacy.outcome",
        actor=officer,
        target_type="application",
        target_id=candidacy.id,
        meta={
            "from": old.value,
            "to": new_status.value,
            "skipped_stage": skipped,
            "outcome_source": outcome_source,
        },
        ip=ip,
    )
    if new_status in _STOPS_FOLLOWUP:
        # Reja §11: "Nomzodlik yopilsa yoki bekor qilinsa qolgan vazifalarni
        # to'xtat." `STARTED` ham shu yerda — maqsadga yetildi, savol
        # qolmadi. Aks holda rad etilgan nomzoddan "ishni boshladingizmi?"
        # deb so'rab turardi.
        #
        # Lokal import: `followup_service` ham `candidacy_service` ni
        # chaqiradi (talabaning «ha» javobi holatni yozadi) — modul
        # darajasidagi import aylanma bog'liqlik berardi.
        from app.services import followup_service

        stopped = await followup_service.stop_for_candidacy(
            db, candidacy.id, reason=f"nomzodlik yakunlandi: {new_status.value}"
        )
        if stopped:
            logger.info("nomzodlik %s: %s kuzatuv vazifasi to'xtatildi", candidacy.id, stopped)

    await db.flush()
    await db.refresh(candidacy, ["created_at", "updated_at"])
    return candidacy
