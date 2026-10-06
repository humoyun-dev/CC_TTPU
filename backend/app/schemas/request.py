"""Bandlik arizasi sxemalari.

TALABA va XODIM javoblari ALOHIDA (reja §6: "ichki izohlar API javobiga
chiqmasin"). Ular bitta sxemadan meros olmaydi va `from_attributes` bilan ORM
obyektidan to'liq nusxa ko'chirmaydi — maydonlar ANIQ sanab beriladi.

Nega bu tuzilmaviy, intizomiy emas: agar bitta `RequestOut` bo'lib, xodim
varianti undan meros olsa, `EmploymentRequest` ga yangi ichki maydon
qo'shilishi bilan u TALABA javobiga ham chiqib ketardi va buni hech narsa
to'xtatmasdi. Ikki alohida ro'yxat + `FORBIDDEN_FOR_STUDENT` qo'riqchisi buni
oldini oladi.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.enums import DocStatus, DocType, RequestStatus, RequestType, WorkMode
from app.schemas.approval import PendingApprovalOut
from app.schemas.catalog import CatalogRef
from app.schemas.common import ORMModel

# Talaba javobida HECH QACHON bo'lmasligi kerak bo'lgan maydonlar.
# `tests` shu ro'yxat bo'yicha tekshiradi — yangi ichki maydon qo'shilsa,
# uni bu yerga qo'shish ham majburiy bo'ladi.
FORBIDDEN_FOR_STUDENT = frozenset({
    "internal_notes",   # xodimning ichki izohi
    "assigned_to",      # kim ishlayotgani talabaga ko'rsatilmaydi
    "idempotency_key",  # ichki mexanika
    "draft_data",       # xom FSM holati
})


class RequestDraftPatch(BaseModel):
    """Qoralamaga qism-qism yozish (bot har qadamdan keyin chaqiradi).

    `patch` SERVERDA mavjud qoralama bilan QO'SHILADI (almashtirilmaydi) — bot
    FSM'i eskirgan bo'lsa ham web'dagi tahrirni yo'q qilmaydi.
    """

    patch: dict[str, Any] = Field(default_factory=dict)


class RequestSubmitIn(BaseModel):
    """Arizani yuborish. Maydonlar reja §6 dagi ro'yxat."""

    type: RequestType
    interests: str | None = None
    preferred_region_id: uuid.UUID | None = None
    work_mode: WorkMode | None = None
    available_from: date | None = None
    note: str | None = None
    # `idempotency_key` MIJOZDAN OLINMAYDI: server uni `{student_id}:{type}`
    # shaklida quradi. Aks holda ikki talaba bir xil kalit yuborsa (umumiy
    # mijoz kodi) butun jadval bo'yicha UNIQUE indeks ikkinchisini 500 bilan
    # rad etardi. Kalitda tasodifiy qism YO'Q — bir talabada bir tur bo'yicha
    # bitta yuborilgan ariza bo'ladi; yopilganda kalit bo'shatiladi
    # (`request_service.close`).


class RequestStaffReplyIn(BaseModel):
    """Xodimning ko'rib chiqish amali."""

    status: RequestStatus
    staff_reply: str | None = None      # TALABAGA KO'RINADI
    internal_notes: str | None = None   # talabaga KO'RINMAYDI
    closure_reason: str | None = None   # CLOSED uchun MAJBURIY
    due_at: datetime | None = None


class RequestAssignIn(BaseModel):
    """Boshqa xodimga biriktirish — faqat bo'lim rahbari (qaror R)."""

    assigned_to: uuid.UUID


class RequestOut(ORMModel):
    """TALABA ko'radigan ariza. Ichki maydonlar YO'Q."""

    id: uuid.UUID
    type: RequestType
    status: RequestStatus
    interests: str | None = None
    preferred_region: CatalogRef | None = None
    work_mode: WorkMode | None = None
    available_from: date | None = None
    note: str | None = None
    # Xodimning TASHQI javobi — talabaga ko'rsatiladi (reja §6).
    staff_reply: str | None = None
    submitted_at: datetime | None = None
    closed_at: datetime | None = None
    closure_reason: str | None = None
    created_at: datetime
    updated_at: datetime


class RequestDocOut(BaseModel):
    """Arizani ko'rib chiqayotgan xodimga ko'rinadigan hujjat.

    `download_url` PRESIGNED havola (review queue bilan bir xil yo'l).
    Saqlash xizmati javob bermasa `None` bo'ladi va ariza sahifasi
    baribir OCHILADI — hujjat havolasi butun ekranni yiqitmasligi kerak.
    """

    id: uuid.UUID
    doc_type: DocType
    status: DocStatus
    is_shareable: bool
    download_url: str | None = None
    created_at: datetime


class RequestStaffOut(ORMModel):
    """XODIM ko'radigan ariza — ichki maydonlar bilan."""

    id: uuid.UUID
    student_id: uuid.UUID
    student_name: str | None = None
    student_id_number: str | None = None
    program: CatalogRef | None = None
    type: RequestType
    status: RequestStatus
    interests: str | None = None
    work_mode: WorkMode | None = None
    available_from: date | None = None
    note: str | None = None
    staff_reply: str | None = None
    internal_notes: str | None = None
    assigned_to: uuid.UUID | None = None
    submitted_at: datetime | None = None
    due_at: datetime | None = None
    closed_at: datetime | None = None
    closure_reason: str | None = None
    created_at: datetime
    updated_at: datetime
    # Talabaning hujjatlari — FAQAT tafsilot yo'lida to'ldiriladi.
    #
    # NEGA KERAK: xodim arizani ko'rib chiqayotganda talabaning CV'sini
    # UMUMAN ko'rmasdi — u alohida hujjat navbatida yotardi va xodim
    # "qiziqishlar" matniga qarab qaror qabul qilishga majbur edi.
    #
    # NEGA NAVBATDA BO'SH: har qator uchun presigned havola yasash
    # (N ta tarmoq chaqiruvi) navbatni sekinlashtirardi va o'sha
    # havolalarning 99% hech qachon bosilmasdi.
    documents: list[RequestDocOut] = []
    # Yopish rahbar tasdig'ini kutmoqda (0025) — koordinator tugmani o'chiradi.
    pending_approval: PendingApprovalOut | None = None
    # Talaba haqida — qaror uchun navbatning o'zida (egasi, 2026-10-06): ilgari
    # faqat ism va ID bor edi, profilni ochish uchun alohida qidirish kerak edi.
    course_year: int | None = None
    current_gpa: float | None = None
    phone_number: str | None = None
    language_level: str | None = None
    registry_verified: bool = False
    has_telegram: bool = False
    assignee_name: str | None = None
    preferred_region: CatalogRef | None = None


class DraftOut(BaseModel):
    """Qoralama holati — bot va web IKKALASI ham shundan keyingi savolni oladi.

    `next_field` SERVER hisoblaydi: bot FSM'i faqat kursorni saqlaydi, ya'ni
    web'da to'ldirilgan maydonni bot qayta so'ramaydi va aksincha (reja §6:
    "bir xil ma'lumotni qayta so'rama").
    """

    request_id: uuid.UUID
    type: RequestType
    status: RequestStatus
    draft_data: dict[str, Any] = {}
    next_field: str | None = None
    missing: list[str] = []
