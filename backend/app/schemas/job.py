from __future__ import annotations

import uuid
from datetime import date, datetime

from typing import Literal

from pydantic import BaseModel, Field

from app.models.enums import (
    CandidacyStatus,
    CEFRLevel,
    DepartmentType,
    JobStatus,
    Visibility,
    WorkMode,
)
from app.schemas.alumni import AlumniProfileOut
from app.schemas.assessment import ExplanationOut
from app.schemas.hiring import FeedbackOut, InterviewOut
from app.schemas.catalog import CatalogRef
from app.schemas.common import ORMModel, TimestampedOut


class ShortlistResult(BaseModel):
    job_id: uuid.UUID
    scored: int
    shortlisted: int
    # AI ishlamagani uchun BALLANMAGAN nomzodlar soni (reja §13: "ma'lumot
    # yetishmasa buni ko'rsat"). Nol bo'lmasa Top-N to'liq emas va xodim
    # buni BILISHI kerak — aks holda "AI shunday qaror qildi" deb o'ylardi.
    skipped_no_ai: int
    # Fon jarayonda bajarilsa (reja §13) — kuzatish uchun.
    task_id: str | None = None
    state: str | None = None


class ShortlistStatus(BaseModel):
    """Fon saralash holati.

    `PENDING` IKKI ma'noda: "navbatda" va "bunday task yo'q". Celery ularni
    ajratmaydi, shuning uchun `note` da aniq yozilади.
    """

    task_id: str
    state: str
    result: dict | None = None
    note: str | None = None
    # Bajarilish darajasi — FAQAT `PROGRESS` holatida to'ladi.
    #
    # Foiz SERVERDA hisoblanadi: mijoz `done/total` ni o'zi bo'lsa nolga
    # bo'lish yoki yakunlashni turlicha ko'rsatish xatosi paydo bo'lardi.
    done: int | None = None
    total: int | None = None
    percent: int | None = None


class JobCreate(BaseModel):
    company_name: str = Field(max_length=255)
    # Korxona reestridan. `company_name` matn sifatida ham saqlanadi (snapshot).
    company_id: uuid.UUID | None = None
    title: str = Field(max_length=255)
    # Yo'nalish katalogdan (`GET /catalog/PROGRAM/options`) — enum emas.
    target_program_id: uuid.UUID
    min_gpa: float = Field(default=0.0, ge=0)
    min_language_level: CEFRLevel | None = None
    # MAJBURIY va AFZAL (3-bosqich). Ikkalasi katalog orqali kanonik nomga
    # keltiriladi ("python3" -> "Python").
    required_skills: list[str] = []
    preferred_skills: list[str] = []
    description: str
    # ── Reja §7 ──
    # Ko'rinish HAYOT TSIKLIDAN alohida: `CLOSED` = yakunlangan, `PRIVATE` = yopiq.
    # Standart PUBLIC — ya'ni yopiqlik ANIQ tanlanadi, tasodifan emas.
    visibility: Visibility = Visibility.PUBLIC
    headcount: int | None = Field(default=None, ge=1)
    deadline: date | None = None
    region_id: uuid.UUID | None = None
    work_mode: WorkMode | None = None
    owner_id: uuid.UUID | None = None


class JobUpdate(BaseModel):
    title: str | None = None
    company_id: uuid.UUID | None = None
    target_program_id: uuid.UUID | None = None
    min_gpa: float | None = Field(default=None, ge=0)
    min_language_level: CEFRLevel | None = None
    required_skills: list[str] | None = None
    preferred_skills: list[str] | None = None
    description: str | None = None
    status: JobStatus | None = None
    visibility: Visibility | None = None
    headcount: int | None = Field(default=None, ge=1)
    deadline: date | None = None
    region_id: uuid.UUID | None = None
    work_mode: WorkMode | None = None
    owner_id: uuid.UUID | None = None


class JobOut(TimestampedOut):
    """TALABA ko'radigan vakansiya.

    `visibility` bu yerda ATAYLAB YO'Q. Bu sxema talaba lentasida ham
    ishlatiladi, ya'ni maydon qo'shilsa talaba o'ziga ko'rsatilgan vakansiya
    YOPIQ ekanini bilib olardi — bu ham ma'lumot. Xodim ko'rinishi —
    `JobStaffOut`, va u BU SXEMADAN MEROS OLMAYDI (aks holda modelga qo'shilgan
    har qanday yangi maydon talabaga ham chiqib ketardi).
    """

    created_by: uuid.UUID
    company_name: str
    title: str
    target_program_id: uuid.UUID
    target_program: CatalogRef | None = None
    # MUZLATILGAN SNAPSHOT — 0006 dan keyingi vakansiyalarda NULL.
    target_department: DepartmentType | None = None
    min_gpa: float
    min_language_level: CEFRLevel | None = None
    required_skills: list[str] = []
    preferred_skills: list[str] = []
    description: str
    status: JobStatus
    # Talabaga foydali va sir emas:
    headcount: int | None = None
    deadline: date | None = None
    work_mode: WorkMode | None = None
    # KO'RUVCHINING o'z holati: shu talaba ariza berganmi.
    #
    # `FORBIDDEN_FOR_STUDENT` ga zid EMAS — u vakansiyaning YASHIRIN
    # xossalari haqida (`visibility`, `owner_id`), bu esa talabaning
    # o'zi haqida. Busiz sahifa yangilangandan keyin tugma yana "Ariza
    # topshirish" deb turardi va talaba bosib 409 olardi.
    applied: bool = False


# Talaba javobida HECH QACHON bo'lmasligi kerak bo'lgan maydonlar.
FORBIDDEN_FOR_STUDENT = frozenset({"visibility", "owner_id", "internal_notes"})


class JobStaffOut(ORMModel):
    """XODIM ko'radigan vakansiya — ko'rinish va mas'ul bilan.

    `JobOut` dan meros OLMAYDI (yuqoridagi izohga qarang).
    """

    id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    created_by: uuid.UUID
    owner_id: uuid.UUID | None = None
    company_id: uuid.UUID | None = None
    company_name: str
    title: str
    target_program_id: uuid.UUID
    target_program: CatalogRef | None = None
    min_gpa: float
    min_language_level: CEFRLevel | None = None
    required_skills: list[str] = []
    preferred_skills: list[str] = []
    description: str
    status: JobStatus
    visibility: Visibility
    headcount: int | None = None
    deadline: date | None = None
    region_id: uuid.UUID | None = None
    work_mode: WorkMode | None = None
    # Kanalga joylanganmi (reja §7). Bo'sh = hali joylanmagan; UI shu
    # asosda tugmani yoqadi yoki "joylangan" deb ko'rsatadi.
    channel_message_id: str | None = None
    channel_posted_at: datetime | None = None
    # Nomzodlik bosqichlari soni (`CandidacyStatus.value -> soni`, nollarsiz).
    # Faqat ro'yxatda to'ldiriladi — alohida "konveyer" sahifasi o'rniga.
    stage_counts: dict[str, int] = {}
    # Signal: ko'rilmagan korxona fikri va natijasi yozilmagan o'tgan suhbat.
    feedback_new: int = 0
    interviews_overdue: int = 0


class ApplicationOut(TimestampedOut):
    job_id: uuid.UUID
    student_id: uuid.UUID
    match_score: float | None = None
    ai_reasoning: str | None = None
    # `status` -> `candidacy_status` (0005). AI bahosi biznes holatidan ajratildi.
    candidacy_status: CandidacyStatus


class MyApplicationOut(ApplicationOut):
    """Talabaning "arizalarim" ko'rinishi — qaysi vakansiya ekani ko'rinsin."""

    job_title: str
    company_name: str
    # Rejalashtirilgan suhbat (4-bosqich): vaqt, format, joy — talaba botdan
    # tashqari web'da ham ko'rsin.
    next_interview: InterviewOut | None = None


class ShortlistRow(ORMModel):
    student_id: uuid.UUID
    anon_token: str
    match_score: float
    ai_reasoning: str
    matched_skills: list[str] = []
    missing_skills: list[str] = []


class CandidateRow(BaseModel):
    """Mas'ul xodim ko'radigan nomzod qatori (de-anonimlashtirilgan)."""

    application_id: uuid.UUID
    student_id: uuid.UUID
    student_name: str
    student_id_number: str
    program: CatalogRef | None = None
    current_gpa: float | None = None
    graduation_year: int | None = None
    course_year: int | None = None      # hisoblangan (0023): 1..4, 5 = bitirgan
    language_level: CEFRLevel | None = None
    verified_skills: list[str] = []
    match_score: float | None = None
    ai_reasoning: str | None = None
    # AI bahosi QACHON olingan — izoh esa har so'rovda joriy profildan.
    ai_shortlisted_at: datetime | None = None
    candidacy_status: CandidacyStatus
    # Izohli saralash (3-bosqich): har talab, dalil, yetishmayotgan ma'lumot.
    explanation: ExplanationOut | None = None
    # Ishga olish jarayoni (4-bosqich): suhbatlar va korxona fikri.
    interviews: list[InterviewOut] = []
    employer_feedback: list[FeedbackOut] = []
    outcome_reason_code: str | None = None
    offer_details: dict | None = None


class OfferDetails(BaseModel):
    """Ish taklifi tafsiloti (reja 4-bosqich)."""

    position: str | None = Field(default=None, max_length=255)
    salary: str | None = Field(default=None, max_length=100)   # "5 000 000 so'm" — erkin matn
    start_date: date | None = None


class OutcomeIn(BaseModel):
    """Xodimning qo'lda natija qaydi (reja §9).

    `reason` — bosqich o'tkazib yuborilsa YOKI terminal holatga o'tilsa
    majburiy (servis tekshiradi, sxema emas: majburiylik HOLATGA bog'liq).
    """

    new_status: CandidacyStatus
    reason: str | None = Field(default=None, max_length=2000)
    # Kim aytdi: xodim o'zi bilib qayd etdi / talaba aytdi / korxona aytdi.
    # Reja §9 "natija manbai" aynan shu.
    outcome_source: Literal["STAFF", "STUDENT", "EMPLOYER"] = "STAFF"
    # Rad / voz kechish sabab kodi (4-bosqich) — REJECTED/WITHDRAWN da majburiy.
    reason_code: str | None = Field(default=None, max_length=32)
    # Faqat `OFFERED` uchun: lavozim, maosh, boshlash sanasi.
    offer_details: OfferDetails | None = None
    # Faqat `STARTED` uchun — servis majburiyligini tekshiradi.
    started_on: date | None = None
    started_company_id: uuid.UUID | None = None
    started_position: str | None = Field(default=None, max_length=255)


class CandidacyOut(ORMModel):
    """Nomzodlik — xodim ko'rinishi, natija maydonlari bilan."""

    id: uuid.UUID
    job_id: uuid.UUID
    student_id: uuid.UUID
    candidacy_status: CandidacyStatus
    status_reason: str | None = None
    invited_at: datetime | None = None
    shared_at: datetime | None = None
    started_on: date | None = None
    started_company_id: uuid.UUID | None = None
    started_position: str | None = None
    outcome_source: str | None = None
    outcome_recorded_by: uuid.UUID | None = None
    outcome_recorded_at: datetime | None = None
    match_score: float | None = None
    created_at: datetime
    updated_at: datetime


class StudentSearchRow(BaseModel):
    """Ro'yxatga qo'shish uchun talaba qatori (reja §8 qidiruvi).

    `CandidateRow` dan meros OLMAYDI: u nomzodlikka bog'langan (AI bahosi,
    `application_id`), bu esa hali hech qanday nomzodligi yo'q talaba ham
    bo'lishi mumkin.
    """

    student_id: uuid.UUID
    student_name: str
    student_id_number: str
    program: CatalogRef | None = None
    current_gpa: float | None = None
    graduation_year: int | None = None
    degree_level: str | None = None
    course_year: int | None = None
    language_level: CEFRLevel | None = None
    verified_skills: list[str] = []
    unverified_skills: list[str] = []
    # Admin «Talabalar» bo'limi uchun (0022).
    phone_number: str | None = None
    region: CatalogRef | None = None
    employment_status: str | None = None
    created_at: datetime | None = None
    # Dekan varag'i: ro'yxatda guruh (reestrdan) va bitiruvchining xodim kiritgan ma'lumoti (0030).
    group_name: str | None = None
    alumni: AlumniProfileOut | None = None
    # Universitet ro'yxatida topildimi (0016). Xodim uchun MUHIM: korxonaga
    # taqdim etiladigan ro'yxatga tasdiqlanmagan talabani qo'shish oldidan
    # buni ko'rishi kerak.
    registry_verified: bool = False

