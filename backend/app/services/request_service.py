"""Bandlik arizasi — biznes mantiq qatlami.

Bot va web SHU qatlamni ishlatadi; kanalga qarab alohida qoida yo'q (reja §6).

Holat o'tishlari (reja §6) — nomzodlik statuslaridan MUSTAQIL:

    DRAFT -> SUBMITTED -> IN_REVIEW -> NEEDS_INFO <-> IN_REVIEW
                                    -> ELIGIBLE_POOL
                                    -> CLOSED   (closure_reason MAJBURIY)
                        CLOSED      -> IN_REVIEW  (QAYTA OCHISH, izlar tozalanadi)

Xodim bera oladigan o'tishlarning YAGONA manbasi — `_TRANSITIONS` jadvali;
u `staff_review` da majburlanadi.

Uchta nozik joy izohlangan: qoralamani birlashtirish, idempotency kaliti va
yopish amali.
"""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime
from collections.abc import Sequence
from typing import Any

from fastapi import HTTPException
from sqlalchemy import desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import audit
from app.core.i18n import t
from app.models.catalog import CatalogItem
from app.models.enums import (
    CatalogItemType,
    NotificationChannel,
    RequestStatus,
    RequestType,
    WorkMode,
)
from app.models.event import StatusEvent
from app.models.placement import EmploymentRequest
from app.models.student import Student
from app.models.user import User
from app.schemas.request import RequestStaffReplyIn, RequestSubmitIn
from app.services import outbox_service, registry_service

logger = logging.getLogger("ttpu.request")

# Ariza YOPILMAGAN deb hisoblanadigan holatlar. `uq_active_request_per_student_type`
# qismli indeksi aynan shu to'plamni qoplaydi (`WHERE status <> 'CLOSED'`).
_OPEN_STATUSES = tuple(s for s in RequestStatus if s is not RequestStatus.CLOSED)

# Xodim BERA OLADIGAN holat o'tishlari (reja §6). Kalit — HOZIRGI holat.
#
# NEGA JADVAL: ilgari `staff_review` payloadda kelgan har qanday holatni
# TEKSHIRMASDAN qo'yardi. Ya'ni yopilgan arizani `IN_REVIEW` ga qaytarish
# mumkin edi, lekin `closed_at` va `closure_reason` ESKI qiymatda qolardi —
# hisobotlar uni "yopilgan" deb sanardi, navbat esa "ochiq" deb ko'rsatardi.
# Xuddi shunday, `DRAFT` ni to'g'ridan-to'g'ri `ELIGIBLE_POOL` ga o'tkazish
# ham mumkin edi (talaba hech narsa yubormagan bo'lsa ham).
#
# `NEEDS_INFO -> SUBMITTED` bu yerda YO'Q va bu ataylab: qayta yuborishni
# TALABA qiladi (`submit`), xodim emas.
#
# `CLOSED -> IN_REVIEW` — QAYTA OCHISHNING YAGONA yo'li: yopilgan ariza
# to'g'ridan-to'g'ri `ELIGIBLE_POOL` ga sakrab o'tmaydi, avval ko'rib
# chiqiladi. Qayta ochishda `closed_at`/`closure_reason` TOZALANADI.
_TRANSITIONS: dict[RequestStatus, frozenset[RequestStatus]] = {
    # Qoralama xodimga KO'RINMAYDI (`staff_queue` uni chiqarmaydi) — ya'ni
    # xodim yuborilmagan arizaga umuman teginmaydi.
    RequestStatus.DRAFT: frozenset(),
    RequestStatus.SUBMITTED: frozenset(
        {
            RequestStatus.IN_REVIEW,
            RequestStatus.NEEDS_INFO,
            RequestStatus.ELIGIBLE_POOL,
            RequestStatus.CLOSED,
        }
    ),
    RequestStatus.IN_REVIEW: frozenset(
        {RequestStatus.NEEDS_INFO, RequestStatus.ELIGIBLE_POOL, RequestStatus.CLOSED}
    ),
    RequestStatus.NEEDS_INFO: frozenset(
        {RequestStatus.IN_REVIEW, RequestStatus.ELIGIBLE_POOL, RequestStatus.CLOSED}
    ),
    RequestStatus.ELIGIBLE_POOL: frozenset(
        {RequestStatus.IN_REVIEW, RequestStatus.NEEDS_INFO, RequestStatus.CLOSED}
    ),
    RequestStatus.CLOSED: frozenset({RequestStatus.IN_REVIEW}),
}

# Talaba tahrirlashi mumkin bo'lgan holatlar. Boshqasida qoralamaga yozish 409:
# aks holda web'da yuborilgan arizadan keyin botning keyingi qadami hech kim
# o'qimaydigan ustunga yozib ketardi.
_EDITABLE = (RequestStatus.DRAFT, RequestStatus.NEEDS_INFO)

# Qoralama savollari TARTIBI — bot ham, web ham keyingi savolni SHUNDAN oladi.
# Bitta ro'yxat: aks holda ikki kanal boshqa-boshqa tartibda so'rab, bir xil
# ma'lumotni ikki marta so'rashi mumkin edi.
DRAFT_FIELDS: tuple[str, ...] = (
    "interests",
    "preferred_region_id",
    "work_mode",
    "available_from",
    "note",
)
# Yuborish uchun MAJBURIY qism (qolganlari ixtiyoriy).
REQUIRED_FIELDS: frozenset[str] = frozenset({"interests"})


async def _notify_student(
    db: AsyncSession,
    request: EmploymentRequest,
    *,
    template_key: str,
    dedup_suffix: str,
) -> None:
    """Talabaga bildirishnomani NAVBATGA qo'yadi (yubormaydi).

    Qator SHU tranzaksiyada yoziladi: ariza saqlanmasa xabar ham ketmaydi
    (reja §9). Yetkazishni beat chaqiradigan `drain_outbox` bajaradi.

    Kanal: Telegram bog'langan bo'lsa Telegram, aks holda pochta. `PLATFORM`
    bu bosqichda yetkazilmaydi (qaror S) — o'quvchi yo'q.
    """
    # `request.student` ATRIBUTIGA murojaat qilinmaydi: munosabat yuklanmagan
    # bo'lsa (masalan `submit` yangi yaratgan qator) lazy load chaqiriladi va
    # async sessiyada `MissingGreenlet` beradi. `if student is None` fallback'i
    # ham yordam bermaydi — istisno ayni atribut o'qishda ko'tariladi.
    # `db.get` identity map'dan oladi, ya'ni yuklangan bo'lsa qo'shimcha so'rov
    # ham qilmaydi.
    student = await db.get(Student, request.student_id)
    if student is None:
        return
    user = await db.get(User, student.user_id)
    if user is None:
        return
    channel = (
        NotificationChannel.TELEGRAM if user.telegram_id else NotificationChannel.EMAIL
    )
    await outbox_service.enqueue(
        db,
        channel=channel,
        recipient_user_id=user.id,
        template_key=template_key,
        # Bitta mantiqiy hodisa -> bitta xabar. Takroriy amal yangi ichki
        # hodisa yaratmaydi (reja §9).
        dedup_key=f"request:{request.id}:{dedup_suffix}",
        # Xom enum EMAS, tarjima kaliti (`outbox_service._KEY_PREFIX`):
        # talaba "(JOB)" emas, "(Ish)" deb ko'radi — va o'z tilida.
        payload={"type": f"@request.type.{request.type.value}"},
        language=user.language,
    )


async def _status_event_count(db: AsyncSession, entity_id: uuid.UUID) -> int:
    """Shu obyekt uchun yozilgan holat hodisalari soni.

    Dedup kaliti uchun barqaror ketma-ketlik beradi. Hodisa yozuvi hali
    flush qilinmagan bo'lsa ham sanaladi (`autoflush`).
    """
    return int(
        (
            await db.execute(
                select(func.count())
                .select_from(StatusEvent)
                .where(StatusEvent.entity_id == entity_id)
            )
        ).scalar_one()
    )


async def _load(db: AsyncSession, request_id: uuid.UUID) -> EmploymentRequest | None:
    return (
        await db.execute(
            select(EmploymentRequest).where(EmploymentRequest.id == request_id)
        )
    ).scalar_one_or_none()


def next_field(draft: dict[str, Any]) -> str | None:
    """Keyingi so'raladigan maydon — SERVER hisoblaydi.

    "So'ralganmi" = KALIT BORMI, qiymat bo'sh bo'lsa ham. Bo'sh qiymat
    "so'raldi va o'tkazib yuborildi" degani.

    Bu ataylab: agar bo'sh qiymat "javob berilmagan" deb sanalsa, o'tkazib
    yuborilgan ixtiyoriy maydon CHEKSIZ qayta so'ralardi — bot bir savolda
    aylanib qolardi. Majburiylikni `missing_required` alohida tekshiradi.

    Bot FSM'i faqat kursorni saqlaydi, shuning uchun web'da to'ldirilgan maydon
    botda qayta so'ralmaydi va aksincha (reja §6).
    """
    for field in DRAFT_FIELDS:
        if field not in draft:
            return field
    return None


def missing_required(draft: dict[str, Any]) -> list[str]:
    """Yuborish uchun yetishmayotgan MAJBURIY maydonlar (bo'sh qiymat = yo'q)."""
    return [f for f in DRAFT_FIELDS if f in REQUIRED_FIELDS and not draft.get(f)]


async def _find_open(
    db: AsyncSession, student_id: uuid.UUID, req_type: RequestType
) -> EmploymentRequest | None:
    """Shu tur bo'yicha YOPILMAGAN ariza (bo'lsa)."""
    return (
        await db.execute(
            select(EmploymentRequest)
            .where(
                EmploymentRequest.student_id == student_id,
                EmploymentRequest.type == req_type,
                EmploymentRequest.status.in_(_OPEN_STATUSES),
            )
            .order_by(desc(EmploymentRequest.created_at))
            .limit(1)
        )
    ).scalar_one_or_none()


async def _return_fresh(
    db: AsyncSession, request: EmploymentRequest
) -> EmploymentRequest:
    """Flushdan keyin vaqt maydonlarini QAYTA O'QIYDI va qatorni qaytaradi.

    NEGA KERAK: `updated_at` da `onupdate=func.now()` bor, ya'ni qiymatni
    SERVER hisoblaydi. UPDATE dan keyin SQLAlchemy uni EXPIRED deb
    belgilaydi va keyingi murojaatda SELECT qiladi.

    Bu SELECT esa FastAPI javobni `RequestOut` ga o'girayotganda, ya'ni
    SINXRON kodda sodir bo'ladi — natijada `MissingGreenlet` va
    foydalanuvchiga 500. Xato SERVISDA emas, SERIALIZATSIYADA chiqadi,
    shuning uchun servisni to'g'ridan-to'g'ri chaqiruvchi testlar buni
    TUTMAYDI (ular atributni async kontekstda o'qiydi va lazy load
    muvaffaqiyatli ishlaydi).

    Brauzer sinovida topilgan: `POST /requests/me` 500 qaytardi va
    talaba "Xatolik yuz berdi" degan hech narsa aytmaydigan xabar oldi.
    """
    await db.refresh(request, ["created_at", "updated_at"])
    return request

async def find_open_draft(
    db: AsyncSession, student: Student, req_type: RequestType
) -> EmploymentRequest | None:
    """Mavjud ochiq arizani qaytaradi. HECH NARSA YARATMAYDI.

    O'QISH YOZMASLIGI KERAK. Ilgari web forma ochilganda
    `get_or_create_draft` chaqirilardi va sahifani KO'RISHNING O'ZI DB'ga
    qator yozardi — har tur uchun bittadan. Natijada talabaning "mening
    arizalarim" ro'yxati u yaratmagan qoralamalar bilan to'lardi (brauzer
    sinovida aynan shu ko'rindi) va har sahifa ko'rishda INSERT bo'lardi.

    Tahrirlanmaydigan holat (masalan `SUBMITTED`, `IN_REVIEW`) uchun 409 —
    `get_or_create_draft` dagi bilan AYNI qoida, shuning uchun u ham shu
    funksiyani chaqiradi (qoida ikki joyda ajralib ketmasin).
    """
    existing = await _find_open(db, student.id, req_type)
    if existing is not None and existing.status not in _EDITABLE:
        raise HTTPException(
            status_code=409,
            detail=t("request.locked"),
        )
    return existing


async def get_or_create_draft(
    db: AsyncSession, student: Student, req_type: RequestType, *, created_by: uuid.UUID
) -> EmploymentRequest:
    """Ochiq arizani qaytaradi, bo'lmasa yangi qoralama yaratadi.

    GET-OR-CREATE ataylab: `uq_active_request_per_student_type` qismli indeksi
    bitta talabada har tur bo'yicha bitta YOPILMAGAN arizaga ruxsat beradi, va
    `DRAFT` ham "ochiq" hisoblanadi. Shu sababli "har safar yangi yarat" mantig'i
    web'da ariza ochilganda botdagi qoralama tufayli IntegrityError berardi.

    Ochiq ariza allaqachon tahrirlanmaydigan holatda bo'lsa (masalan
    `IN_REVIEW`) — 409, chunki uni qoralama sifatida davom ettirib bo'lmaydi.
    """
    existing = await find_open_draft(db, student, req_type)
    if existing is not None:
        return existing

    student_id = student.id

    request = EmploymentRequest(
        student_id=student_id,
        type=req_type,
        status=RequestStatus.DRAFT,
        created_by=created_by,
        draft_data={},
    )
    try:
        # SAVEPOINT, `db.rollback()` emas: rollback CHAQIRUVCHINING butun
        # tranzaksiyasini va sessiyadagi har obyektni (expire -> keyingi
        # murojaatda `MissingGreenlet`) bekor qilardi.
        async with db.begin_nested():
            db.add(request)
            await db.flush()
    except IntegrityError:
        # Parallel so'rov (bot va web bir vaqtda) bizdan oldin yaratdi —
        # qismli indeks yakuniy hakam. Mavjudini qaytaramiz, 500 emas.
        again = (
            await db.execute(
                select(EmploymentRequest).where(
                    EmploymentRequest.student_id == student_id,
                    EmploymentRequest.type == req_type,
                    EmploymentRequest.status.in_(_OPEN_STATUSES),
                )
            )
        ).scalar_one_or_none()
        if again is None:
            raise
        return again
    return request


async def save_draft(
    db: AsyncSession, request: EmploymentRequest, patch: dict[str, Any]
) -> EmploymentRequest:
    """Qoralamaga qism-qism yozadi. `patch` MAVJUDI bilan QO'SHILADI.

    IKKI nozik joy:

    1. YANGI LUG'AT tayinlanadi (`{**eski, **patch}`), joyida o'zgartirilmaydi.
       SQLAlchemy JSONB ustunining ichki o'zgarishini KUZATMAYDI: `req.draft_data
       ["x"] = 1` UPDATE ham yaratmaydi, `updated_at` triggeri ham ishlamaydi —
       xato ham, log ham chiqmaydi. Ma'lumot jimgina yo'qoladi.

    2. Faqat mavjud KALITLAR qo'shiladi, butun lug'at almashtirilmaydi: bot FSM'i
       eskirgan bo'lsa (talaba orada web'da tahrirlagan) u web'dagi javobni
       o'chirib yubormaydi.
    """
    if request.status not in _EDITABLE:
        raise HTTPException(
            status_code=409, detail=t("request.not_editable")
        )
    clean = {k: v for k, v in patch.items() if k in DRAFT_FIELDS}
    request.draft_data = {**(request.draft_data or {}), **clean}
    await db.flush()
    return await _return_fresh(db, request)


def _resolve_fields(payload: RequestSubmitIn, draft: dict[str, Any]) -> dict[str, Any]:
    """Payload + qoralama -> yakuniy qiymatlar (payload ustun).

    Qoralama JSONB'da hamma narsa MATN bo'lib turadi (`work_mode` — enum nomi,
    `available_from` — ISO sana, `preferred_region_id` — UUID matni), shuning
    uchun fallback qiymatlari qaytarib o'giriladi. Buzuq matn `None` bo'ladi:
    qoralama — talaba kiritgan xom ma'lumot, unga ishonib 500 berib bo'lmaydi.
    """
    def _uuid(raw) -> uuid.UUID | None:
        try:
            return uuid.UUID(str(raw))
        except (ValueError, AttributeError, TypeError):
            return None

    def _mode(raw) -> WorkMode | None:
        try:
            return WorkMode(str(raw))
        except ValueError:
            return None

    def _date(raw) -> date | None:
        try:
            return date.fromisoformat(str(raw))
        except ValueError:
            return None

    # ATAYLAB YUBORILGAN qiymat ustun — BO'SH bo'lsa ham.
    #
    # Ilgari shart `payload.X or draft.get(X)` edi, ya'ni bo'sh qiymat
    # "yuborilmagan" bilan bir xil sanalardi va qoralamadan ESKI qiymat
    # qaytib kelardi. Talaba izohni O'CHIRIB yuborsa, o'chirilgan izoh
    # arizada qayta paydo bo'lardi (tashqi tekshiruv topilmasi).
    #
    # Farq `model_fields_set` orqali: bot qoralamani bosqichma-bosqich
    # to'ldirib, YUBORISHDA qisman payload beradi — o'sha maydonlar
    # qoralamadan olinishi kerak. Web esa formadagi HAMMA maydonni
    # yuboradi, ya'ni u ko'rsatgan holat AYNAN saqlanadi.
    sent = payload.model_fields_set

    def pick(name: str, from_draft):
        return getattr(payload, name) if name in sent else from_draft

    return {
        "interests": pick("interests", draft.get("interests")) or None,
        "preferred_region_id": pick(
            "preferred_region_id", _uuid(draft.get("preferred_region_id"))
        ),
        "work_mode": pick("work_mode", _mode(draft.get("work_mode"))),
        "available_from": pick("available_from", _date(draft.get("available_from"))),
        "note": pick("note", draft.get("note")) or None,
    }


async def _validate_region(db: AsyncSession, region_id: uuid.UUID | None) -> None:
    if region_id is None:
        return
    ok = (
        await db.execute(
            select(CatalogItem.id).where(
                CatalogItem.id == region_id,
                CatalogItem.type == CatalogItemType.REGION,
                CatalogItem.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    if ok is None:
        # FK o'zi ham to'xtatadi, lekin u TURNI tekshirmaydi: yo'nalish ID'si
        # viloyat maydoniga sig'ib ketardi.
        raise HTTPException(status_code=422, detail=t("catalog.region_inactive"))


async def submit(
    db: AsyncSession,
    student: Student,
    payload: RequestSubmitIn,
    *,
    actor: User,
    source: str,
) -> EmploymentRequest:
    """Arizani yuboradi. Takroriy yuborish DUBLIKAT YARATMAYDI (reja §6).

    Idempotency kaliti SERVERDA quriladi: `{student_id}:{type}`. Mijozdan
    olinmaydi, chunki `employment_requests.idempotency_key` butun jadval bo'yicha
    UNIQUE — umumiy mijoz kodi bir xil kalit yuborsa ikkinchi talabaning arizasi
    500 bilan rad etilardi.

    Kalitda `nonce` YO'Q va bu ATAYLAB: bir talabada bir tur bo'yicha bitta
    yuborilgan ariza bo'ladi. Yopilgandan keyin yangisini ochish uchun kalit
    bo'shatiladi (`close()` ga qarang).
    """
    # IDEMPOTENCY shu yerda, `get_or_create_draft` DAN OLDIN: u `SUBMITTED`
    # arizani "tahrirlab bo'lmaydi" deb 409 bilan rad etadi, ya'ni takroriy
    # yuborish xato bo'lib chiqardi. Tarmoq uzilib mijoz qayta yuborsa, talaba
    # arizasi O'TGAN bo'lsa ham xato ko'rardi — bu aynan idempotency yo'qligi.
    # Tasdiqlanmagan talaba arizani YUBORMAYDI (0017). Qoralama esa ochiq
    # qoladi: uni to'ldirish hech kimga zarar bermaydi va talaba tasdiqlangach
    # darhol yuboradi.
    await registry_service.require_verified(db, student, detail_key="registry.readonly_student")
    existing = await _find_open(db, student.id, payload.type)
    if existing is not None and existing.status is RequestStatus.SUBMITTED:
        logger.info("request: takroriy submit e'tiborsiz qoldirildi (%s)", existing.id)
        return existing
    if existing is not None and existing.status not in _EDITABLE:
        # IN_REVIEW / ELIGIBLE_POOL — xodim ustida ishlayapti, qayta yuborib
        # bo'lmaydi va bu haqiqiy ziddiyat (takroriy urinish emas).
        raise HTTPException(
            status_code=409, detail=t("request.in_review")
        )

    request = await get_or_create_draft(db, student, payload.type, created_by=actor.id)

    # Payload USTUN, lekin unda yo'q maydon QORALAMADAN olinadi.
    #
    # Busiz: bot qoralamaga bosqichma-bosqich yozib, keyin qisman payload bilan
    # yuborsa, `None` qiymatlar ustunlarni TOZALAB yuborardi — talaba javob
    # bergan, lekin arizada bo'sh turardi. Fallback ikkala kanalni bir xil
    # qiladi (reja §6: kanalga qarab alohida qoida yo'q).
    draft = request.draft_data or {}
    resolved = _resolve_fields(payload, draft)
    await _validate_region(db, resolved["preferred_region_id"])

    merged = {
        "interests": resolved["interests"],
        "preferred_region_id": (
            str(resolved["preferred_region_id"]) if resolved["preferred_region_id"] else None
        ),
        "work_mode": resolved["work_mode"].value if resolved["work_mode"] else None,
        "available_from": (
            resolved["available_from"].isoformat() if resolved["available_from"] else None
        ),
        "note": resolved["note"],
    }
    merged = {k: v for k, v in merged.items() if v}
    if lacking := missing_required(merged):
        raise HTTPException(
            status_code=422,
            detail=t(
                "request.required_missing",
                fields=", ".join(t(f"request.field.{f}") for f in lacking),
            ),
        )

    old = request.status.value
    request.draft_data = merged
    request.interests = resolved["interests"]
    request.preferred_region_id = resolved["preferred_region_id"]
    request.work_mode = resolved["work_mode"]
    request.available_from = resolved["available_from"]
    request.note = resolved["note"]
    request.status = RequestStatus.SUBMITTED
    # BIRINCHI yuborilish vaqti saqlanadi: `NEEDS_INFO` dan qayta yuborish
    # uni surmaydi. Hisobotlar arizani `submitted_at` bo'yicha davrga
    # ajratadi va ko'rib chiqish/yopish vaqtini shundan o'lchaydi — surilsa
    # ariza keyingi davrga ko'chib, vaqtlar qisqarib ko'rinardi. Navbat
    # tartibi ham shu: uzoq kutgan ariza oldinda qoladi.
    request.submitted_at = request.submitted_at or datetime.now(UTC)
    request.idempotency_key = f"{student.id}:{payload.type.value}"

    audit.status_event(
        db, entity_type="employment_request", entity_id=request.id,
        old_status=old, new_status=request.status.value, source=source, actor=actor,
    )
    await _notify_student(
        db, request, template_key="notify.request_submitted", dedup_suffix="submitted"
    )
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=409, detail=t("request.already_submitted")
        ) from None
    return await _return_fresh(db, request)


async def close(
    db: AsyncSession,
    request: EmploymentRequest,
    *,
    reason: str,
    actor: User,
    source: str,
) -> EmploymentRequest:
    """Arizani yopadi — status, sabab va vaqt BIRGA.

    Uchtasi bitta funksiyada, chunki `ck_requests_closed_needs_reason` CHECK'i
    flush paytida ishlaydi: statusni bir joyda, sababni boshqa joyda qo'yadigan
    kod portlaydi. CHECK `closed_at` ni TALAB QILMAYDI — uni unutgan yo'l
    hisobotlarda arizani abadiy "yopilmagan" deb sanardi.

    `idempotency_key` BO'SHATILADI: u butun jadval bo'yicha UNIQUE, va yopilgan
    ariza kalitni band qilib turса talaba shu turda YANGI ariza yubora olmasdi.
    """
    if not (reason or "").strip():
        raise HTTPException(status_code=422, detail=t("request.close_reason_required"))
    old = request.status.value
    request.status = RequestStatus.CLOSED
    request.closure_reason = reason.strip()
    request.closed_at = datetime.now(UTC)
    request.idempotency_key = None
    audit.status_event(
        db, entity_type="employment_request", entity_id=request.id,
        old_status=old, new_status=RequestStatus.CLOSED.value,
        source=source, actor=actor, reason=reason,
    )
    # Ketma-ketlik bilan (`NEEDS_INFO`/`ELIGIBLE_POOL` dagi kabi): outbox
    # `dedup_key` butun jadval bo'yicha UNIQUE, ya'ni doimiy kalit bilan
    # yopish -> qayta ochish -> yopishdagi IKKINCHI xabar jimgina tushib qolardi.
    seq = await _status_event_count(db, request.id)
    await _notify_student(
        db, request, template_key="notify.request_closed", dedup_suffix=f"closed:{seq}"
    )
    await db.flush()
    return await _return_fresh(db, request)


async def _check_transition(
    db: AsyncSession, request: EmploymentRequest, new: RequestStatus
) -> None:
    """Holat o'tishini RAD ETADI yoki qayta ochishga tayyorlaydi.

    Bir xil holat — o'tish emas: xodim faqat javobini yoki ichki izohini
    yangilayotgan bo'lishi mumkin.
    """
    if new is request.status:
        return
    if new not in _TRANSITIONS[request.status]:
        raise HTTPException(
            status_code=409,
            detail=(
                f"'{request.status.value}' holatidan '{new.value}' ga "
                "o'tib bo'lmaydi"
            ),
        )
    if request.status is not RequestStatus.CLOSED:
        return

    # QAYTA OCHISH. `uq_active_request_per_student_type` qismli indeksi
    # (WHERE status <> 'CLOSED') bir talabada bir tur bo'yicha BITTA ochiq
    # arizaga ruxsat beradi. Talaba yopilgandan keyin yangisini yuborgan
    # bo'lsa, eskisini qayta ochish indeksni buzib 500 berardi — shuning
    # uchun bu yerda TUSHUNARLI 409 qaytariladi.
    other = await _find_open(db, request.student_id, request.type)
    if other is not None and other.id != request.id:
        raise HTTPException(
            status_code=409,
            detail=(
                "Bu talabada shu turdagi ochiq ariza allaqachon bor — "
                "avval o'shani yoping"
            ),
        )
    # Yopilish izlari TOZALANADI: aks holda ariza navbatda "ochiq", lekin
    # hisobotlarda "yopilgan" bo'lib qolardi (tashqi tekshiruv topilmasi).
    request.closed_at = None
    request.closure_reason = None
    # `idempotency_key` TIKLANMAYDI: u butun jadval bo'yicha UNIQUE va
    # talaba yopilgandan keyin yangi ariza yuborgan bo'lsa kalit band.
    # Ochiq arizaning o'zi takroriy yuborishni `submit` da to'xtatadi.


async def validate_close(
    db: AsyncSession, request: EmploymentRequest, reason: str | None
) -> None:
    """Yopishni TEKSHIRADI, yopmaydi — rahbar tasdig'i so'ralishidan oldin
    (`approval_service.request_closure`): bajarib bo'lmaydigan amal rahbarga
    yetib bormasin. Qaror paytida `staff_review` hammasini qayta tekshiradi."""
    await _check_transition(db, request, RequestStatus.CLOSED)
    if not (reason or "").strip():
        raise HTTPException(status_code=422, detail=t("request.close_reason_required"))


async def staff_review(
    db: AsyncSession,
    request: EmploymentRequest,
    payload: RequestStaffReplyIn,
    *,
    actor: User,
) -> EmploymentRequest:
    """Xodimning ko'rib chiqishi: holat, tashqi javob, ichki izoh, muddat."""
    await _check_transition(db, request, payload.status)
    if payload.status is RequestStatus.CLOSED:
        if payload.staff_reply is not None:
            request.staff_reply = payload.staff_reply
        if payload.internal_notes is not None:
            request.internal_notes = payload.internal_notes
        if request.status is RequestStatus.CLOSED:
            # Yopilgan arizani TAHRIRLASH — qayta yopish emas: `closed_at`
            # (hisobotdagi yopilish vaqti) qayta yozilmaydi, CLOSED -> CLOSED
            # hodisasi va ikkinchi xabar yo'q. Sabab ixtiyoriy: bo'sh bo'lsa
            # eskisi qoladi (ilgari har tahrirda qayta yozish majbur edi).
            if (payload.closure_reason or "").strip():
                request.closure_reason = payload.closure_reason.strip()
            await db.flush()
            return await _return_fresh(db, request)
        return await close(
            db, request, reason=payload.closure_reason or "", actor=actor, source="web"
        )

    old = request.status.value
    request.status = payload.status
    if payload.staff_reply is not None:
        request.staff_reply = payload.staff_reply
    if payload.internal_notes is not None:
        request.internal_notes = payload.internal_notes
    if payload.due_at is not None:
        request.due_at = payload.due_at

    if old != payload.status.value:
        audit.status_event(
            db, entity_type="employment_request", entity_id=request.id,
            old_status=old, new_status=payload.status.value, source="web", actor=actor,
        )
        if payload.status is RequestStatus.NEEDS_INFO:
            # Talaba HARAKAT qilishi kerak — u buni bilishi shart.
            #
            # Dedup kaliti holat o'zgarishlari KETMA-KETLIGIDAN olinadi, ya'ni
            # har yangi "ma'lumot kerak" alohida xabar bo'ladi, lekin bir
            # o'zgarish ikki xabar bermaydi. `updated_at` ISHLATILMAYDI: u
            # `onupdate=func.now()` ustuni, flushdan keyin SQLAlchemy uni
            # ESKIRGAN deb belgilaydi va o'qish qo'shimcha SELECT chaqirib
            # async sessiyada `MissingGreenlet` berardi.
            seq = await _status_event_count(db, request.id)
            await _notify_student(
                db, request, template_key="notify.request_needs_info",
                dedup_suffix=f"needs_info:{seq}",
            )
        elif payload.status is RequestStatus.ELIGIBLE_POOL:
            # Bu ariza bo'yicha xodim ishining NATIJASI — talaba bilishi kerak.
            #
            # Yuborilganda ketgan xabar "Ko'rib chiqilgach xabar beramiz" deb
            # VA'DA qiladi. Ilgari faqat `NEEDS_INFO` va `CLOSED` xabar
            # yuborardi, ya'ni navbatga olingan talaba HECH NARSA olmasdi va
            # va'da bajarilmasdi (brauzer sinovida aniqlandi). Xodim yozgan
            # `staff_reply` ham o'qilmasdan turardi.
            #
            # `IN_REVIEW` ATAYLAB xabar yubormaydi: u oraliq holat, talabadan
            # harakat talab qilmaydi va har o'tishda xabar yuborish navbatni
            # shovqinga aylantirardi.
            seq = await _status_event_count(db, request.id)
            await _notify_student(
                db, request, template_key="notify.request_eligible",
                dedup_suffix=f"eligible:{seq}",
            )
    await db.flush()
    return await _return_fresh(db, request)


async def assign_to_self(
    db: AsyncSession, request: EmploymentRequest, *, officer: User
) -> EmploymentRequest:
    """Xodim arizani O'ZIGA oladi.

    `assigned_to` MAJBURAN chaqiruvchining id'si — mijoz yuborgan qiymat
    ishlatilmaydi. Boshqa odamga tayinlash alohida vakolat (`STAFF_TASK_ASSIGN`,
    bo'lim rahbari) va alohida amal (qaror R).

    Yopilgan va qoralama ariza OLINMAYDI (ommaviy `claim` bilan bir xil):
    ular navbatda yo'q, "meniki" ro'yxatini esa chalkashtirardi.
    """
    if request.status in (RequestStatus.CLOSED, RequestStatus.DRAFT):
        raise HTTPException(status_code=409, detail=t("request.not_open"))
    request.assigned_to = officer.id
    await db.flush()
    return await _return_fresh(db, request)


async def list_mine(
    db: AsyncSession, student: Student, *, limit: int = 50, offset: int = 0
) -> list[EmploymentRequest]:
    return list(
        (
            await db.execute(
                select(EmploymentRequest)
                .options(selectinload(EmploymentRequest.student))
                .where(EmploymentRequest.student_id == student.id)
                .order_by(desc(EmploymentRequest.created_at))
                .limit(limit)
                .offset(offset)
            )
        ).scalars()
    )


async def get_for_student(
    db: AsyncSession, student: Student, request_id: uuid.UUID
) -> EmploymentRequest:
    """Talabaning O'Z arizasi. Boshqasiniki — 404, 403 EMAS.

    403 "bunday ariza bor, lekin sizniki emas" degan ma'lumotni beradi; 404 esa
    hech narsa oshkor qilmaydi (reja §14 IDOR tekshiruvi).
    """
    request = await _load(db, request_id)
    if request is None or request.student_id != student.id:
        raise HTTPException(status_code=404, detail=t("request.not_found"))
    return request


async def staff_queue(
    db: AsyncSession,
    *,
    status: RequestStatus | None = None,
    assigned_to: uuid.UUID | None = None,
    req_type: RequestType | None = None,
    req_types: Sequence[RequestType] | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[EmploymentRequest]:
    """Xodim navbati — filtrlangan (reja §6). `search` — ism yoki talaba ID qismi.

    Qoralamalar CHIQMAYDI: ular hali yuborilmagan va talabaning shaxsiy ishi.
    """
    q = (
        select(EmploymentRequest)
        .options(
            selectinload(EmploymentRequest.student).selectinload(Student.program)
        )
        .where(EmploymentRequest.status != RequestStatus.DRAFT)
    )
    if status is not None:
        q = q.where(EmploymentRequest.status == status)
    if assigned_to is not None:
        q = q.where(EmploymentRequest.assigned_to == assigned_to)
    if req_type is not None:
        q = q.where(EmploymentRequest.type == req_type)
    if req_types:
        q = q.where(EmploymentRequest.type.in_(req_types))
    if search and search.strip():
        term = search.strip()
        q = q.join(Student, Student.id == EmploymentRequest.student_id).where(
            func.concat(Student.first_name, " ", Student.last_name).icontains(term, autoescape=True)
            | func.concat(Student.last_name, " ", Student.first_name).icontains(term, autoescape=True)
            | Student.student_id_number.icontains(term, autoescape=True)
        )
    # Eng eski yuborilgan birinchi — navbat, stack emas.
    q = q.order_by(EmploymentRequest.submitted_at.asc().nulls_last()).limit(limit).offset(offset)
    return list((await db.execute(q)).scalars())


# Arizalar eksporti (qaror LN): bir ariza = bir qator; talaba + ariza + ro'yxatdan o'tish anketasi.
EXPORT_COLUMNS = (
    # talaba
    "student_id_number", "first_name", "last_name", "birth_date", "age", "gender", "phone_number",
    "email", "program", "course_year", "region", "current_gpa", "language_level",
    "registry_verified", "has_telegram",
    # ariza
    "req_type", "req_status", "interests", "work_mode", "preferred_region", "available_from",
    "note", "staff_reply", "internal_notes", "assignee", "submitted_at", "due_at", "closed_at",
    "closure_reason",
    # anketa (oxirgi so'rovnoma)
    "survey_status", "company_name", "position", "wants_help", "share_with_employers",
    "other_note", "suggestion",
)
EXPORT_CAP = 20_000   # ponytail: bitta so'rovda xotiraga; oshsa sahifalab yoziladi


async def export_rows(
    db: AsyncSession,
    *,
    status: RequestStatus | None = None,
    assigned_to: uuid.UUID | None = None,
    req_type: RequestType | None = None,
    req_types: Sequence[RequestType] | None = None,
    search: str | None = None,
    actor: User,
    lang: str = "uz",
) -> list[dict]:
    """Navbat bilan BIR XIL filtr (`staff_queue`), lekin sahifalarsiz; har qatorda talabaning
    barcha ma'lumoti, arizaning barcha maydoni va oxirgi anketa javoblari."""
    from app.core.academic import TZ
    from app.services import export_service as ex
    from app.services import student_service

    reqs = await staff_queue(
        db, status=status, assigned_to=assigned_to, req_type=req_type, req_types=req_types,
        search=search,
        limit=EXPORT_CAP, offset=0,
    )
    student_ids = list({r.student_id for r in reqs})
    students = {}
    if student_ids:
        students = {
            s.id: s
            for s in (
                await db.execute(
                    select(Student)
                    .options(
                        selectinload(Student.user), selectinload(Student.program),
                        selectinload(Student.region),
                    )
                    .where(Student.id.in_(student_ids))
                )
            ).scalars()
        }
    surveys = await student_service.latest_surveys(db, student_ids)
    staff_ids = {r.assigned_to for r in reqs if r.assigned_to}
    names = dict((await db.execute(
        select(User.id, func.coalesce(User.full_name, User.username, User.corporate_email))
        .where(User.id.in_(staff_ids))
    )).all()) if staff_ids else {}
    region_ids = {r.preferred_region_id for r in reqs if r.preferred_region_id}
    regions = {c.id: c for c in (await db.execute(
        select(CatalogItem).where(CatalogItem.id.in_(region_ids))
    )).scalars()} if region_ids else {}

    today = datetime.now(TZ).date()
    out: list[dict] = []
    for r in reqs:
        s = students.get(r.student_id)
        sv = surveys.get(r.student_id)
        a = sv.answers if sv is not None else {}
        out.append({
            "student_id_number": s.student_id_number if s else None,
            "first_name": s.first_name if s else None,
            "last_name": s.last_name if s else None,
            "birth_date": s.birth_date if s else None,
            "age": ex.age_years(s.birth_date, today) if s else None,
            "gender": ex.val_label("gender", s.gender, lang) if s else None,
            "phone_number": s.phone_number if s else None,
            "email": s.user.corporate_email if s and s.user else None,
            "program": s.program.label(lang) if s and s.program else None,
            "course_year": ex.course_label(s.course_year, lang) if s else None,
            "region": s.region.label(lang) if s and s.region else None,
            "current_gpa": float(s.current_gpa) if s and s.current_gpa is not None else None,
            "language_level": s.language_level.value if s and s.language_level else None,
            "registry_verified": ex.yes_no(bool(s.registry_matched_at), lang) if s else None,
            "has_telegram": ex.yes_no(bool(s.user and s.user.telegram_id), lang) if s else None,
            "req_type": ex.val_label("rtype", r.type, lang),
            "req_status": ex.val_label("rstatus", r.status, lang),
            "interests": r.interests,
            "work_mode": ex.val_label("wmode", r.work_mode, lang),
            "preferred_region": regions[r.preferred_region_id].label(lang)
            if r.preferred_region_id in regions else None,
            "available_from": r.available_from,
            "note": r.note,
            "staff_reply": r.staff_reply,
            "internal_notes": r.internal_notes,
            "assignee": names.get(r.assigned_to),
            "submitted_at": ex.local_dt(r.submitted_at),
            "due_at": ex.local_dt(r.due_at),
            "closed_at": ex.local_dt(r.closed_at),
            "closure_reason": r.closure_reason,
            "survey_status": ex.val_label("estatus", sv.status, lang) if sv else None,
            "company_name": sv.company_name if sv else None,
            "position": sv.position if sv else None,
            "wants_help": ex.yes_no(a.get("wants_help"), lang)
            if isinstance(a.get("wants_help"), bool) else None,
            "share_with_employers": ex.yes_no(a.get("share_with_employers"), lang)
            if isinstance(a.get("share_with_employers"), bool) else None,
            "other_note": a.get("other_note"),
            "suggestion": a.get("suggestion"),
        })
    audit.record(
        db, action="request.export", actor=actor, target_type="request_batch", target_id=None,
        meta={
            "count": len(out), "format": "xlsx",
            "filters": [k for k, v in (("status", status), ("assigned_to", assigned_to),
                                       ("type", req_type), ("types", req_types), ("q", search)) if v],
        },
    )
    return out


async def get_or_404(db: AsyncSession, request_id: uuid.UUID) -> EmploymentRequest:
    request = (
        await db.execute(
            select(EmploymentRequest)
            .options(
                selectinload(EmploymentRequest.student).selectinload(Student.program)
            )
            .where(EmploymentRequest.id == request_id)
        )
    ).scalar_one_or_none()
    if request is None:
        raise HTTPException(status_code=404, detail=t("request.not_found"))
    return request
