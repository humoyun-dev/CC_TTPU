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
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import audit
from app.core.academic import TZ
from app.core.i18n import t
from app.services import survey_service
from app.models.application import Application, Interview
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

# Muvaffaqiyat zanjiri tartibi — "oldinga" degan savol uchun.
CHAIN: tuple[CS, ...] = (
    CS.INTERNAL, CS.INVITED, CS.CONSENTED, CS.SHARED, CS.INTERVIEW, CS.OFFERED, CS.STARTED,
)

# Taklif, rozilik va ulashish oqimining O'Z holatlari: ular rozilik qatori,
# `invited_at`/`shared_at` va kuzatuvni ham yozadi. Qo'lda qayd etish ularni
# (sabab bilan ham) qo'ysa, rozilik tekshiruvi chetlab o'tilardi.
# `INTERNAL` — ro'yxatga qo'shish oqimi: unga qo'lda qaytarilgan nomzodlikni
# `request_consent` qayta taklif qilib, `invited_at` ni surardi (boshqa kogorta).
_FLOW_OWNED: frozenset[CS] = frozenset({CS.INTERNAL, CS.INVITED, CS.CONSENTED, CS.SHARED})


def is_forward(old: CS, new: CS) -> bool:
    """`new` zanjirda `old` dan KEYIN keladimi (terminal holatlar — yo'q)."""
    return old in CHAIN and new in CHAIN and CHAIN.index(new) > CHAIN.index(old)

# Natija manbai (reja §9). `applications.outcome_source` — `VARCHAR(20)`,
# DB'da CHECK yo'q, shuning uchun tekshiruv SHU YERDA va Pydantic sxemasida.
# ponytail: PG enum qilib migratsiya yozilmadi — qiymatlar ro'yxati kengayishi
# mumkin (masalan `EMPLOYER_LINK` Bosqich 6 da) va har safar `ALTER TYPE`
# yozishdan arzon. Chegara: xom SQL bilan yozilgan qator tekshirilmaydi.
OUTCOME_SOURCES: frozenset[str] = frozenset({"STAFF", "STUDENT", "EMPLOYER"})

# Rad / voz kechish SABABI KODLARI (reja 4-bosqich, migratsiya 0020). Erkin
# matn (`reason`) "nima bo'ldi"ni aytadi, kod esa TAHLIL uchun: "nomzodlar
# ko'pincha nimaga rad etiladi" savoliga matndan javob topib bo'lmaydi.
# ponytail: PG enum emas — ro'yxat kengayadi; chegara `OUTCOME_SOURCES` bilan bir xil.
REASON_CODES: frozenset[str] = frozenset({
    "SKILLS_GAP", "EXPERIENCE", "LANGUAGE", "EDUCATION", "POSITION_FILLED",
    "SALARY", "LOCATION", "SCHEDULE", "NO_SHOW", "OTHER_OFFER", "STUDY",
    "NO_RESPONSE", "OTHER",
})
# Sabab kodi MAJBURIY bo'lgan holatlar: korxona rad etdi / talaba chiqdi.
_REASON_CODE_REQUIRED = frozenset({CS.REJECTED, CS.WITHDRAWN})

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
    reason_code: str | None = None,
    offer_details: dict | None = None,
    source: str = "web",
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
    if new_status in _FLOW_OWNED:
        raise HTTPException(
            status_code=422, detail=t("outcome.flow_owned", status=new_status.value)
        )
    if new_status not in TERMINAL and not is_forward(old, new_status):
        # "O'tkazib yuborish" faqat OLDINGA: sabab bilan ham orqaga qaytish
        # (masalan OFFERED -> INTERVIEW) voronka va kuzatuvni buzardi.
        raise HTTPException(
            status_code=409,
            detail=t("outcome.backward", old=old.value, new=new_status.value),
        )
    if outcome_source not in OUTCOME_SOURCES:
        raise HTTPException(
            status_code=422,
            detail=f"Natija manbai noto'g'ri: {outcome_source}",
        )

    if reason_code is not None and reason_code not in REASON_CODES:
        raise HTTPException(status_code=422, detail=f"Sabab kodi noto'g'ri: {reason_code}")
    if new_status in _REASON_CODE_REQUIRED and reason_code is None:
        # Reja 4-bosqich: "taklif va rad sababi". Kodsiz rad etish tahlilda
        # "noma'lum" bo'lib qolardi — nimani yaxshilash kerakligi ko'rinmasdi.
        raise HTTPException(
            status_code=422,
            detail=f"{new_status.value} uchun sabab kodi (reason_code) majburiy",
        )
    if offer_details is not None and new_status is not CS.OFFERED:
        raise HTTPException(status_code=422, detail="Taklif tafsiloti faqat OFFERED uchun")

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
    # Terminal o'tish sababi: erkin matn bo'lmasa — sabab KODI. Ikkalasi ham
    # yo'q bo'lsa tushunarli 422; ilgari `audit.status_event` dagi `ValueError`
    # o'zgarishlardan KEYIN ko'tarilib 500 berardi.
    event_reason = (reason or "").strip() or reason_code
    if new_status in TERMINAL and new_status is not CS.STARTED and not event_reason:
        raise HTTPException(status_code=422, detail=t("request.close_reason_required"))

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
            # Maydon NOMI emas, odam tilidagi nomi (ilgari "started_company_id").
            raise HTTPException(
                status_code=422,
                detail=t(
                    "outcome.started_missing",
                    fields=", ".join(t(f"outcome.field.{n}") for n in missing),
                ),
            )
        # "Bugun" — TOSHKENT sanasi. `date.today()` server (UTC) sanasi edi:
        # Toshkentda 00:00–05:00 orasida bugun boshlagan ish "kelajak" deb
        # rad etilardi.
        if started_on > datetime.now(TZ).date():
            # Kelajakdagi sana "boshladi" degani emas. Reja §3: "yuborildi",
            # "o'qildi", "javob berdi" ni aralashtirma — bu ham shu qoida:
            # "boshlaydi" va "boshladi" boshqa narsalar.
            raise HTTPException(
                status_code=422,
                detail=t("outcome.started_in_future"),
            )
        company = await db.get(Company, started_company_id)
        if company is None:
            raise HTTPException(status_code=422, detail=t("outcome.company_not_found"))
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
        # MANBA — kim tasdiqlagani (qaror JZ): `PLACEMENT` hisobotda "markaz
        # tasdiqlagan" deb sanaladi, shuning uchun faqat xodimning O'Z qaydi
        # (`STAFF`). Talaba yoki korxona aytgani ham snapshot bo'ladi (aks
        # holda talaba `SEEKING` da qolardi), lekin TASDIQLANMAGAN — `SURVEY`.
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
            source=(
                SurveySource.PLACEMENT if outcome_source == "STAFF" else SurveySource.SURVEY
            ),
            recorded_by=officer.id,
        )

    candidacy.candidacy_status = new_status
    candidacy.status_reason = (reason or "").strip() or None
    candidacy.outcome_reason_code = reason_code
    if offer_details is not None:
        candidacy.offer_details = offer_details
    candidacy.outcome_source = outcome_source
    candidacy.outcome_recorded_by = officer.id
    candidacy.outcome_recorded_at = datetime.now(UTC)

    # Terminal holat sababsiz bo'lsa `status_event` `ValueError` beradi —
    # jimgina o'tib ketmaydi (yuqorida 422 bilan oldi olingan).
    audit.status_event(
        db,
        entity_type="application",
        entity_id=candidacy.id,
        old_status=old.value,
        new_status=new_status.value,
        source=source,
        actor=officer,
        reason=event_reason,
        meta={
            "outcome_source": outcome_source,
            "skipped_stage": skipped,
            **({"reason_code": reason_code} if reason_code else {}),
            **({"offer": offer_details} if offer_details else {}),
        },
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

        # Rejalashtirilgan suhbatlar ham BEKOR: aks holda talabaga eslatma
        # ketib turardi va ish joyida "natijani yozing" kechikkan ishi bo'lib
        # osilib qolardi. Talabaga alohida xabar yo'q — natija o'zi aytadi.
        cancelled = (await db.execute(
            update(Interview)
            .where(Interview.application_id == candidacy.id, Interview.status == "SCHEDULED")
            .values(status="CANCELLED")
            .returning(Interview.id)
        )).scalars().all()
        if cancelled:
            logger.info("nomzodlik %s: %s suhbat bekor qilindi", candidacy.id, len(cancelled))

    await db.flush()
    await db.refresh(candidacy, ["created_at", "updated_at"])
    return candidacy
