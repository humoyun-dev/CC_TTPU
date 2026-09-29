from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator

from app.models.enums import CEFRLevel, DepartmentType, EmploymentStatus, Gender
from app.schemas.catalog import CatalogRef
from app.schemas.common import ORMModel, TimestampedOut


class SkillIn(BaseModel):
    skill_name: str = Field(max_length=100)
    proficiency_level: str = Field(max_length=50)


class SkillOut(ORMModel):
    id: uuid.UUID
    skill_name: str
    proficiency_level: str
    is_verified: bool
    # Qayerdan kelgan (3-bosqich): SELF / CV / CERTIFICATE / STAFF. CV'dan
    # kelganini talaba ko'radi va noto'g'ri o'qilgan bo'lsa o'chiradi.
    source: str = "SELF"
    source_document_id: uuid.UUID | None = None
    created_at: datetime


class ProjectIn(BaseModel):
    """Loyiha — ko'nikmaning dalili (3-bosqich)."""

    title: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=4000)
    url: str | None = Field(default=None, max_length=500)
    skills: list[str] = Field(default_factory=list, max_length=30)


class ProjectOut(ORMModel):
    id: uuid.UUID
    title: str
    description: str | None = None
    url: str | None = None
    skills: list[str] = []
    created_at: datetime


class StudentOnboarding(BaseModel):
    """Birinchi kirishdan keyin to'ldiriladigan anketa (self-registration).

    Yo'nalish KATALOGDAN tanlanadi (`GET /catalog/PROGRAM/options`) — ro'yxat har
    yili o'zgarishi mumkin, shuning uchun enum emas.
    """

    student_id_number: str = Field(max_length=50)
    first_name: str = Field(max_length=100)
    last_name: str = Field(max_length=100)
    program_id: uuid.UUID

    @field_validator("student_id_number")
    @classmethod
    def _student_id_shape(cls, v: str) -> str:
        # Web, bot va web-ro'yxatdan o'tish shu sxemadan o'tadi — tekshiruv
        # bitta joyda (`registry_service.is_valid_student_id`).
        from app.services.registry_service import is_valid_student_id

        if not is_valid_student_id(v):
            raise ValueError("Talaba ID noto'g'ri: bo'shliqsiz, harf va raqamlardan iborat (masalan BA16008)")
        return v.strip()
    # IXTIYORIY (0022, egasi qarori): botda so'ralmaydi. Qaror M ("GPA majburiy")
    # sababi — `current_gpa >= min_gpa` filtri NULL'ni chiqarib tashlardi — endi
    # yo'q: saralash NULL'ni "ma'lumot yo'q" deb qoldiradi.
    current_gpa: float | None = Field(default=None, ge=0, le=5.0)  # 4.0 va 5.0 shkala
    graduation_year: int | None = Field(default=None, ge=2000, le=2100)
    course_year: int | None = Field(default=None, ge=1, le=5)
    phone_number: str | None = Field(default=None, max_length=20)
    # Reestr bilan solishtirish uchun (0022: ID + ism + sana). Web formasi uni
    # so'raydi; bot anketasida u alohida qadam. Ixtiyoriy — eski mijoz 422 olmasin,
    # lekin sanasiz hisob reestrdagi sanali qator bilan TASDIQLANMAYDI.
    birth_date: date | None = None
    bio: str | None = None

    # ── So'rovnoma javoblari (qaror K) ─────────────────────────────────────
    # BU MAYDONLAR `Student` USTUNI EMAS. Ular `EmploymentSurvey` qatoriga
    # ketadi, shuning uchun `onboard` ularni ALOHIDA oladi — ilgari u
    # `Student(**payload.model_dump())` qilardi va sxemaga ustun bo'lmagan
    # maydon qo'shilishi bilan `TypeError` berardi (bot oqimining OXIRGI
    # qadamida 500).
    employment_status: EmploymentStatus
    employment_company: str | None = Field(default=None, max_length=255)
    employment_position: str | None = Field(default=None, max_length=255)
    seeking_goal: str | None = None


class StudentProfileUpdate(BaseModel):
    """Talaba o'zgartira oladigan maydonlar (`student_id_number` o'zgarmas).

    `program_id` O'ZGARTIRILISHI MUMKIN, lekin faqat xodim tasdiqlaguncha:
    ma'lumot `SELF_REPORTED` bo'lsa talaba xatosini o'zi tuzatadi, `STAFF_VERIFIED`
    bo'lgandan keyin qulflanadi (servis 409 beradi). Ilgari yo'nalish umuman
    o'zgarmas edi — ya'ni xato tanlagan talaba uni hech qachon tuzata olmasdi va
    xodimda ham buni tuzatish yo'li yo'q edi.
    """

    program_id: uuid.UUID | None = None
    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    phone_number: str | None = Field(default=None, max_length=20)
    current_gpa: float | None = Field(default=None, ge=0, le=5.0)
    graduation_year: int | None = Field(default=None, ge=2000, le=2100)
    bio: str | None = None


class StudentOut(TimestampedOut):
    user_id: uuid.UUID
    student_id_number: str
    first_name: str
    last_name: str
    phone_number: str | None = None
    birth_date: date | None = None
    gender: Gender | None = None
    share_with_employers: bool | None = None
    program_id: uuid.UUID
    program: CatalogRef | None = None       # uchta nom — mijoz o'z tilini tanlaydi
    # MUZLATILGAN SNAPSHOT — 0006 dan keyin yaratilgan profilda NULL bo'ladi.
    # Faqat orqaga moslik uchun qoldirilgan; 0007 da olib tashlanadi.
    department: DepartmentType | None = None
    current_gpa: float | None = None
    graduation_year: int | None = None
    course_year: int | None = None          # hisoblanadi (0023): 1..4, 5 = bitirgan
    language_level: CEFRLevel | None = None
    bio: str | None = None
    skills: list[SkillOut] = []
    projects: list[ProjectOut] = []


class StudentPublicCard(ORMModel):
    """Korxona dosyesi uchun — PII minimal.

    ponytail: hozir hech qayerda QURILMAYDI (dosye yo'li `export.py` da oddiy
    dict yasaydi). Tipik moslik uchun yangilandi; ishlatilmasa 0007 da o'chirish
    kerak — "bir kun kerak bo'ladi" degan o'lik kod eng qimmat turi.
    """

    anon_token: str
    program: CatalogRef | None = None
    current_gpa: float | None = None
    graduation_year: int | None = None
    verified_skills: list[str] = []
