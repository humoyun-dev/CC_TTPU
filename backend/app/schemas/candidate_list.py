"""Nomzodlar ro'yxati va rozilik sxemalari (reja §8).

Bu yerda XODIM ko'rinishi va TALABA ko'rinishi alohida: ro'yxatning ichki
izohi, kim qo'shgani va "bloklangan a'zolar" ma'lumoti talabaga KETMAYDI.
Ikki sxema bir-biridan meros OLMAYDI — `CompanyOut`/`CompanyPublicOut` bilan
bir xil sabab: modelga qo'shilgan yangi ichki maydon avtomatik sizib
ketmasligi kerak.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import CandidacyStatus, ListStatus
from app.schemas.approval import PendingApprovalOut
from app.schemas.common import ORMModel


class CandidateListIn(BaseModel):
    company_id: uuid.UUID
    title: str = Field(min_length=1, max_length=255)
    # Vakansiya ixtiyoriy: ro'yxat rejalashtirish uchun bo'sh boshlanishi
    # mumkin. Lekin rozilik so'rashdan OLDIN belgilanishi shart (servis 409).
    job_id: uuid.UUID | None = None
    internal_notes: str | None = None


class MemberIn(BaseModel):
    student_id: uuid.UUID


class MemberRemoveIn(BaseModel):
    reason: str = Field(min_length=1, description="olib tashlash sababi — majburiy")


class ListCloseIn(BaseModel):
    reason: str = Field(min_length=1, description="yopish sababi — majburiy")


class MemberOut(ORMModel):
    """XODIM ko'rinishidagi a'zo qatori."""

    id: uuid.UUID
    student_id: uuid.UUID
    full_name: str
    student_id_number: str
    course_year: int | None = None      # hisoblangan (0023): 1..4, 5 = bitirgan
    candidacy_id: uuid.UUID | None = None
    candidacy_status: CandidacyStatus | None = None
    # Rozilik HOZIR kuchdami. Bu maydon a'zolik holatidan ALOHIDA hisoblanadi:
    # nomzodlik `CONSENTED` bo'lib, rozilik keyin bekor qilingan bo'lishi
    # mumkin — xodim aynan shu nomuvofiqlikni ko'rishi kerak.
    has_active_consent: bool = False
    # Korxonaga yuborilganiga 7+ kun bo'ldi, javob yo'q — yon ustundagi
    # "Nomzod ro'yxatlari" soni aynan shu a'zolar (`workbench_service`).
    awaiting_employer: bool = False
    removed_at: datetime | None = None
    removal_reason: str | None = None


class CandidateListOut(ORMModel):
    id: uuid.UUID
    company_id: uuid.UUID
    company_name: str
    job_id: uuid.UUID | None = None
    job_title: str | None = None
    title: str
    status: ListStatus
    owner_id: uuid.UUID | None = None
    shared_at: datetime | None = None
    closed_at: datetime | None = None
    closure_reason: str | None = None
    internal_notes: str | None = None
    members: list[MemberOut] = []
    created_at: datetime
    updated_at: datetime
    # Taqdim etish rahbar tasdig'ini kutmoqda (0025).
    pending_approval: PendingApprovalOut | None = None


class ShareResult(BaseModel):
    shared: int
    # Rozilik yo'qligi sababli TAQDIM ETILMAGAN a'zolar. Jimgina tushib
    # qolmasligi kerak — xodim kim qolganini bilishi shart.
    blocked: list[uuid.UUID] = []
    # Rahbar tasdig'i kerak bo'lsa amal BAJARILMAGAN (shared=0) va so'rov shu yerda.
    pending_approval: PendingApprovalOut | None = None


class ConsentRequestResult(BaseModel):
    invited: int
    skipped: int


# ── Talaba tomoni ──────────────────────────────────────────────────────────

class ConsentRespondIn(BaseModel):
    accept: bool
    note: str | None = Field(default=None, max_length=500)
    # Talaba QAYSI hujjatlarini korxona ocha olishini o'zi tanlaydi.
    #
    # Standart — BO'SH: rozilik bergan bilan "CV'mni ham bering" degani BIR
    # XIL EMAS (reja §10: "Birinchi relizda roziliksiz asl CV'ni ochma").
    # Tanlanmasa korxona faqat maydonlarni ko'radi, faylni emas.
    #
    # Faqat XODIM TASDIQLAGAN hujjat tanlanishi mumkin — servis tekshiradi.
    document_ids: list[uuid.UUID] = Field(default_factory=list)


class ConsentOut(ORMModel):
    """Talaba o'z roziliklarini ko'radi va bekor qila oladi."""

    id: uuid.UUID
    company_id: uuid.UUID | None = None
    # Nomlar SHART: faqat ID bilan talaba "Korxona: —" degan foydasiz qator
    # ko'rardi va qaysi rozilikni bekor qilayotganini bilmasdi.
    company_name: str | None = None
    job_id: uuid.UUID | None = None
    job_title: str | None = None
    allowed_fields: list[str] = []
    text_version: str
    granted_at: datetime
    revoked_at: datetime | None = None
    channel: str | None = None
