from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    case,
    func,
    literal,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core import academic
from app.core.config import settings
from app.models.base import Base, CreatedAtMixin, TimestampMixin, UUIDMixin, pg_enum
from app.models.enums import CEFRLevel, DataSource, DepartmentType, Gender, WorkMode

if TYPE_CHECKING:
    from app.models.application import Application
    from app.models.catalog import CatalogItem
    from app.models.document import StudentDocument
    from app.models.placement import ConsentRecord, EmploymentRequest, EmploymentSurvey
    from app.models.user import User

_DEPT_ENUM = Enum(
    DepartmentType, name="department_type", create_type=False,
    values_callable=lambda e: [m.value for m in e],
)
_CEFR_ENUM = Enum(
    CEFRLevel, name="cefr_level", create_type=False,
    values_callable=lambda e: [m.value for m in e],
)


class Student(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "students"

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"),
        unique=True, nullable=False,
    )
    student_id_number: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)

    # PII — universitet ichida qoladi, tashqi modelga UZATILMAYDI
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    phone_number: Mapped[str | None] = mapped_column(String(20))
    # 0022: ro'yxatdan o'tish anketasi. Sana reestr bilan solishtiriladi.
    birth_date: Mapped[date | None] = mapped_column(Date)
    gender: Mapped[Gender | None] = mapped_column(pg_enum(Gender, "gender_enum"))

    # MUZLATILGAN SNAPSHOT (0006). Hech kim YOZMAYDI va hech qaysi filtr
    # O'QIMAYDI — u faqat 0006 dan oldingi qatorlarda enum aynan nima deganini
    # saqlaydi. Yo'nalishning haqiqiy manbai — `program_id`. 0007 bu ustunni va
    # `TYPE department_type` ni o'chiradi.
    department: Mapped[DepartmentType | None] = mapped_column(_DEPT_ENUM)
    # Yo'nalish — KATALOGDAN. Ro'yxat har yili o'zgarishi mumkin, shuning uchun
    # ENUM emas (2026-09-18 qarori); administrator uni migratsiyasiz to'ldiradi.
    program_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("catalog_items.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # IXTIYORIY (0022): botda so'ralmaydi. NULL = "ma'lumot yo'q" — saralash
    # uni filtrdan CHIQARMAYDI va izohda UNKNOWN deb ko'rsatadi (qaror M
    # bekor qilindi: ilgari NULL talabani har ro'yxatdan jimgina chiqarardi).
    current_gpa: Mapped[float | None] = mapped_column(Numeric(4, 2))
    graduation_year: Mapped[int | None] = mapped_column(Integer)
    # Bitirganning ta'lim darajasi: BACHELOR | MASTER | PHD | DSC (0031). Bot "Bitirganman"
    # deganlardan o'quv yilidan keyin so'raydi; bitirmaganda NULL.
    degree_level: Mapped[str | None] = mapped_column(String(8))
    # 1-kursni boshlagan O'QUV YILI (0023). Kurs SAQLANMAYDI — `course_year`
    # undan hisoblanadi va har 1-sentabrda o'zi oshadi (`app/core/academic.py`).
    cohort_year: Mapped[int | None] = mapped_column(SmallInteger)
    # ESKI: yagona (eng YUQORI) tasdiqlangan til darajasi. Saralash SQL'i shuni
    # o'qiydi, shuning uchun saqlanadi; batafsil ro'yxat `StudentLanguage` da.
    # `services/lang_level.py` bu maydonni maksimum sifatida yuritadi.
    language_level: Mapped[CEFRLevel | None] = mapped_column(_CEFR_ENUM)
    bio: Mapped[str | None] = mapped_column(Text)

    # ── Vakansiyaga yo'naltirish uchun yig'iladigan ma'lumot (qaror H/J) ──
    region_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("catalog_items.id", ondelete="RESTRICT")
    )
    work_mode: Mapped[WorkMode | None] = mapped_column(pg_enum(WorkMode, "work_mode_enum"))
    available_from: Mapped[date | None] = mapped_column(Date)
    portfolio_url: Mapped[str | None] = mapped_column(String(500))

    # ── Ishonchlilik (qaror H/I) ──
    # TTPU'da talabalar reyestri YO'Q: `student_id_number`, GPA, kurs — hammasi
    # talaba o'zi aytgan gap. UNIQUE constraint faqat dublikatni to'xtatadi.
    # Korxonaga faqat STAFF_VERIFIED profil ketadi (reja §10).
    data_source: Mapped[DataSource] = mapped_column(
        pg_enum(DataSource, "data_source_enum"),
        nullable=False,
        server_default=DataSource.SELF_REPORTED.value,
    )
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # O'chirish EMAS — arxivlash (tarixiy nomzodliklar talabaga havola qiladi).
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Semantik qidiruv uchun profil embeddingi (o'lcham = settings.EMBEDDING_DIM)
    profile_embedding: Mapped[list[float] | None] = mapped_column(Vector(settings.EMBEDDING_DIM))
    # Vektor QAYTA HISOBLANISHI kerakmi (migratsiya 0013). Yozish
    # tranzaksiyasida belgilanadi, `embedding_tasks` worker'i tozalaydi —
    # AI chaqiruvi HTTP so'rovi ichida bo'lmasligi uchun.
    embedding_stale_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Vektor qurilgan MATNNING barmoq izi (migratsiya 0015). Worker matnni
    # quradi va iz mos kelsa AI'ga UMUMAN chiqmaydi — bulutli xizmatda
    # har chaqiruv pul turadi.
    embedding_hash: Mapped[str | None] = mapped_column(String(64))

    # ── Reestr mosligi (migratsiya 0016) ───────────────────────────────
    #
    # `data_source` dan ALOHIDA: u "kim aytdi" degan savolga javob beradi
    # va korxonaga nima ko'rsatilishini hal qiladi (qaror I). Reestr
    # mosligi esa boshqa fakt — "bu odam universitet ro'yxatida bor".
    # Aralashtirsak, reestrdan topilgan talabaning GPA'si ham tasdiqlangan
    # bo'lib ko'rinardi — GPA reestrda UMUMAN yo'q.
    #
    # `NULL` = tasdiqlanmagan: talaba ro'yxatdan o'tgan, lekin ro'yxatda
    # topilmagan yoki bir nechta qatorga mos kelgan. U bloklanmaydi —
    # unga "shaxsan kelib tasdiqlang" xabari ketadi.
    registry_matched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    registry_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("student_registry.id", ondelete="SET NULL")
    )
    # Reestrda topilmagan talabani markazda QO'LDA tasdiqlagan xodim (0022).
    # NULL + `registry_matched_at` to'la = reestr avtomatik tasdiqladi.
    registry_verified_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    # Korxonaga ma'lumot ulashishga roziligi (0022, ro'yxatdan o'tish anketasi).
    # FALSE = markaz yordam beradi, lekin nomzodlar ro'yxatiga TUSHMAYDI.
    # NULL = so'ralmagan (eski talaba) — nomzodlik rozilig'i hal qiladi.
    share_with_employers: Mapped[bool | None] = mapped_column()

    # `foreign_keys` MAJBURIY: `students` dan `users` ga ikki yo'l bor
    # (`user_id` — egasi, `verified_by` — tasdiqlagan xodim).
    user: Mapped["User"] = relationship(back_populates="student", foreign_keys=[user_id])
    verifier: Mapped["User | None"] = relationship(foreign_keys=[verified_by])
    # Munosabat SHART: aks holda har bir o'quvchi yo'nalish nomini olish uchun
    # o'zi JOIN yozadi — yoki async sessiyada lazy load'ga tushib MissingGreenlet
    # oladi. `selectinload(Student.program)` bilan yuklanadi.
    program: Mapped["CatalogItem"] = relationship(foreign_keys=[program_id])
    region: Mapped["CatalogItem | None"] = relationship(foreign_keys=[region_id])
    skills: Mapped[list["StudentSkill"]] = relationship(
        back_populates="student", cascade="all, delete-orphan"
    )
    documents: Mapped[list["StudentDocument"]] = relationship(
        back_populates="student", cascade="all, delete-orphan"
    )
    # KASKAD OLIB TASHLANDI: nomzodlik joylashish tarixi. Talabani o'chirish
    # urinishi DB'da RESTRICT bilan to'xtaydi — o'chirish o'rniga `archived_at`
    # qo'yiladi (reja §5: auditni kaskad bilan yo'qotma).
    applications: Mapped[list["Application"]] = relationship(back_populates="student")
    languages: Mapped[list["StudentLanguage"]] = relationship(
        back_populates="student", cascade="all, delete-orphan"
    )
    projects: Mapped[list["StudentProject"]] = relationship(
        back_populates="student", cascade="all, delete-orphan"
    )
    surveys: Mapped[list["EmploymentSurvey"]] = relationship(back_populates="student")
    requests: Mapped[list["EmploymentRequest"]] = relationship(back_populates="student")
    consents: Mapped[list["ConsentRecord"]] = relationship(back_populates="student")

    __table_args__ = (
        CheckConstraint("current_gpa >= 0.00", name="ck_students_gpa_non_negative"),
        # 0006 da `idx_students_department_gpa` o'rnini oldi. ORM'da ATAYLAB
        # e'lon qilingan: 0001 dagi indekslar faqat xom SQL'da bo'lgani uchun
        # `alembic revision --autogenerate` ularni "ortiqcha" deb o'chirishni
        # taklif qilardi.
        Index("idx_students_program_gpa", "program_id", "current_gpa"),
    )

    # ── Joriy kurs: 1..4, 5 = bitirgan — `cohort_year` dan HISOBLANADI ──
    # Python'da ham, SQL'da ham (filtr, hisobot guruhlash) bir xil qoida.
    @hybrid_property
    def course_year(self) -> int | None:
        return academic.course_of(self.cohort_year)

    @course_year.inplace.setter
    def _course_year_set(self, course: int | None) -> None:
        """Kurs AYTILGAN paytga nisbatan cohort'ga aylanadi (web onboarding, reestr)."""
        self.cohort_year = None if course is None else academic.cohort_from_course(course)

    @course_year.inplace.expression
    @classmethod
    def _course_year_expr(cls):
        # Joriy o'quv yili so'rov QURILAYOTGANDA Python'da hisoblanadi (Toshkent
        # vaqti) — SQL'dagi now() server vaqt zonasiga bog'liq bo'lib qolardi.
        diff = literal(academic.academic_year()) - cls.cohort_year + 1
        return case(
            (cls.cohort_year.is_(None), None),
            else_=func.greatest(1, func.least(diff, academic.GRADUATED)),
        )


class StudentSkill(UUIDMixin, CreatedAtMixin, Base):
    __tablename__ = "student_skills"

    student_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), nullable=False
    )
    skill_name: Mapped[str] = mapped_column(String(100), nullable=False)
    proficiency_level: Mapped[str] = mapped_column(String(50), nullable=False)
    is_verified: Mapped[bool] = mapped_column(nullable=False, server_default="false")
    # Qayerdan kelgan (migratsiya 0019, `SkillSource`). CV'dan kelganini
    # talaba ko'radi va noto'g'ri o'qilgan bo'lsa o'chiradi.
    source: Mapped[str] = mapped_column(String(16), nullable=False, server_default="SELF")
    # Ko'nikmani tasdiqlagan sertifikat — izohli saralashdagi DALIL.
    source_document_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("student_documents.id", ondelete="SET NULL")
    )

    student: Mapped["Student"] = relationship(back_populates="skills")

    __table_args__ = (
        UniqueConstraint("student_id", "skill_name", name="uq_student_skill"),
    )


class StudentLanguage(UUIDMixin, TimestampMixin, Base):
    """Talabaning tillari va darajalari (qaror L).

    `Student.language_level` bitta maydon — ingliz + rus + boshqa tilni saqlay
    olmaydi. Bu jadval batafsil ro'yxatni yuritadi; `Student.language_level` esa
    tasdiqlangan darajalarning MAKSIMUMI bo'lib qoladi, chunki M3 saralash SQL'i
    uni PG `cefr_level` enum TARTIBI bilan solishtiradi
    (`shortlisting_tasks.py:89`) — bu yerda enum haqiqatan ham kerak.

    `is_verified` faqat sertifikat verifikatsiyasidan keyin TRUE bo'ladi —
    korxonaga faqat tasdiqlangan daraja ko'rsatiladi (reja §10).
    """

    __tablename__ = "student_languages"

    student_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), nullable=False
    )
    # ISO 639-1 ("en", "ru", "uz", "de", ...) — katalog emas, standart kod yetadi.
    language_code: Mapped[str] = mapped_column(String(8), nullable=False)
    level: Mapped[CEFRLevel] = mapped_column(_CEFR_ENUM, nullable=False)
    is_verified: Mapped[bool] = mapped_column(nullable=False, server_default="false")
    # Darajani tasdiqlagan hujjat (sertifikat). NULL = talaba o'zi aytgan.
    source_document_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("student_documents.id", ondelete="SET NULL")
    )

    student: Mapped["Student"] = relationship(back_populates="languages")

    __table_args__ = (
        UniqueConstraint("student_id", "language_code", name="uq_student_language"),
    )


class StudentProject(UUIDMixin, TimestampMixin, Base):
    """Talaba loyihasi — ko'nikmaning DALILI (reja 3-bosqich, migratsiya 0019).

    Sertifikat kabi TASDIQLANMAYDI: u "talaba o'zi aytgan"dan kuchliroq
    (aniq ish ko'rsatilgan, havola bor), lekin xodim tasdig'idan kuchsiz.
    Izohli saralashda shunday ko'rsatiladi.
    """

    __tablename__ = "student_projects"

    student_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(String(500))
    skills: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False, server_default="{}")

    student: Mapped["Student"] = relationship(back_populates="projects")


class AlumniProfile(TimestampMixin, Base):
    """Bitiruvchi (alumni) haqida xodim yuritadigan ma'lumot (migratsiya 0030).

    Bu talabaning o'zi aytgan ma'lumot EMAS — xodim bitiruvchi bilan bog'lanib
    yozadi (ish joyi, magistr/PhD, izoh), shuning uchun alohida jadval:
    talaba profiliga aralashmaydi va AI/korxona ko'rinishiga chiqmaydi.
    """

    __tablename__ = "alumni_profiles"

    student_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), primary_key=True
    )
    workplace: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    position: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    contact: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    study_place: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    # "Dostup belgilab": bitiruvchi platformadan foydalanishga ruxsat berilganmi.
    access_granted: Mapped[bool] = mapped_column(nullable=False, default=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
