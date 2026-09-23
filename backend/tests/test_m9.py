"""Bosqich 1 (bandlik CRM ma'lumotlar modeli) self-check.

    docker compose run --rm api pytest -q tests/test_m9.py

Reja §5 qabul mezonlari:
  1. Eski ma'lumotli test bazasi migratsiyadan o'tadi  -> Faza 1
  2. Ruxsatsiz read/write rad etiladi                  -> Faza 2
  3. Eski API xatti-harakati saqlanadi/hujjatlashtiriladi -> Faza 1 + Faza 4

DIQQAT: Faza 1 sxemani 0004 ga tushiradi va qaytaradi. Shu sababli u FAQAT
raw SQL ishlatadi — 0004 holatida ORM modellari sxemaga mos kelmaydi. Fayl nomi
`test_m9` ataylab: pytest fayllarni alifbo bo'yicha yuritadi, ya'ni bu eng
oxirida ishlaydi va boshqa testlarga xalaqit bermaydi.

DIQQAT-2 (YON TA'SIR): 0004 ga tushish `employment_surveys`, `companies`,
`employment_requests`, `notification_outbox` va 0005/0006 da yaratilgan boshqa
jadvallarni O'CHIRADI. Ya'ni SEED QILINGAN bazada bu testni ishlatish o'sha
jadvallardagi ma'lumotni yo'q qiladi (talabalar va foydalanuvchilar qoladi —
ular 0001 dan). `scripts/seed.py` buni bilib turadi va qayta ishga
tushirilganda yetishmagan so'rovnomani TIKLAYDI. Prod bazada bu testni
ishlatish MUMKIN EMAS.
"""
from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from _helpers import program_id  # noqa: E402

from app.core.config import settings  # noqa: E402


@pytest.fixture(autouse=True)
async def _reset_loop_bound_singletons():
    """pytest-asyncio har testga yangi loop beradi; global async engine/redis
    klient pooli eskisiga bog'lanib qolmasin (test_m8.py dagi bilan bir xil)."""
    yield
    from app.core import tokens
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


def _alembic(*args: str) -> None:
    """Alembic'ni alohida jarayonda yuritadi.

    `alembic/env.py` ichida `asyncio.run(...)` bor — uni ishlayotgan event loop
    ichidan chaqirib bo'lmaydi, shuning uchun subprocess.
    """
    res = subprocess.run(
        ["alembic", *args], cwd=BACKEND_DIR, capture_output=True, text=True
    )
    assert res.returncode == 0, f"alembic {args} muvaffaqiyatsiz:\n{res.stdout}\n{res.stderr}"


# ── Faza 1: ESKI MA'LUMOTLI migratsiya ──────────────────────────────────────

# 0004 sxemasidagi qatorlar. Ataylab shunday tanlangan:
#  - ikkita vakansiya BIR XIL korxonani boshqa registr/bo'sh joy bilan yozgan
#    -> backfill ularni BITTA `companies` qatoriga yig'ishi kerak
#  - bitta talabada `language_level` bor, boshqasida yo'q
#  - beshta nomzodlik — har bir eski `app_status_enum` qiymati uchun bittasi
#
# Nomlarga `tag` qo'shiladi: aks holda tozalash bu qatorlarni topa olmaydi va
# bazada qolib ketadi.
def _company_variants(tag: str) -> tuple[str, str, str]:
    """Bir xil korxonaning ikki yozilishi + boshqa korxona.

    Birinchi ikkitasi FAQAT registr va ICHKI bo'sh joy bilan farq qiladi —
    backfill ularni bitta qatorga yig'ishi kerak.
    """
    return (f"EPAM Systems {tag}", f"  epam   systems   {tag}  ", f"Artel {tag}")


@pytest.mark.asyncio
async def test_migration_preserves_old_data() -> None:
    tag = uuid.uuid4().hex[:8]
    engine = create_async_engine(settings.DATABASE_URL)
    try:
        # ── 0004 ga tushamiz va o'sha davr ma'lumotini yozamiz ──────────────
        _alembic("downgrade", "0004")

        async with engine.begin() as c:
            officer_id = (
                await c.execute(
                    text(
                        "INSERT INTO users (corporate_email, role, language, is_active,"
                        " email_verified) VALUES (:e, 'PLACEMENT_OFFICER', 'UZ', TRUE, TRUE)"
                        " RETURNING id"
                    ),
                    {"e": f"officer.{tag}@turin.uz"},
                )
            ).scalar_one()

            student_ids = []
            for i, (dept, lang) in enumerate(
                [("COMPUTER_ENGINEERING", "B2"), ("CIVIL_ENGINEERING", None)]
            ):
                uid = (
                    await c.execute(
                        text(
                            "INSERT INTO users (corporate_email, role, language, is_active,"
                            " email_verified) VALUES (:e, 'STUDENT', 'UZ', TRUE, TRUE)"
                            " RETURNING id"
                        ),
                        {"e": f"stu.{i}.{tag}@turin.uz"},
                    )
                ).scalar_one()
                sid = (
                    await c.execute(
                        text(
                            "INSERT INTO students (user_id, student_id_number, first_name,"
                            " last_name, department, current_gpa, graduation_year,"
                            " language_level) VALUES (:u, :n, 'Test', 'Talaba', :d, 3.50,"
                            " 2026, :l) RETURNING id"
                        ),
                        {"u": uid, "n": f"S{tag}{i}", "d": dept, "l": lang},
                    )
                ).scalar_one()
                student_ids.append(sid)

            job_ids = []
            for name in _company_variants(tag):
                jid = (
                    await c.execute(
                        text(
                            "INSERT INTO jobs (created_by, company_name, title,"
                            " target_department, description, status) VALUES (:cb, :cn,"
                            " 'Muhandis', 'COMPUTER_ENGINEERING', 'tavsif', 'ACTIVE')"
                            " RETURNING id"
                        ),
                        {"cb": officer_id, "cn": name},
                    )
                ).scalar_one()
                job_ids.append(jid)

            old_statuses = {
                (job_ids[0], student_ids[0]): "APPLIED",
                (job_ids[0], student_ids[1]): "SHORTLISTED",
                (job_ids[1], student_ids[0]): "RECOMMENDED",
                (job_ids[1], student_ids[1]): "ACCEPTED",
                (job_ids[2], student_ids[0]): "REJECTED",
            }
            for (jid, sid), st in old_statuses.items():
                await c.execute(
                    text(
                        "INSERT INTO applications (job_id, student_id, status, match_score)"
                        " VALUES (:j, :s, :st, 80.0)"
                    ),
                    {"j": jid, "s": sid, "st": st},
                )

        # ── Migratsiya ──────────────────────────────────────────────────────
        _alembic("upgrade", "head")

        async with engine.begin() as c:
            # 1. Korxona backfill: registr/bo'sh joy farqi BITTA qatorga yig'ildi
            same = (
                await c.execute(
                    text(
                        "SELECT count(DISTINCT company_id), count(*) FROM jobs"
                        " WHERE id = ANY(:ids)"
                    ),
                    {"ids": job_ids[:2]},
                )
            ).one()
            assert same == (1, 2), f"bir xil korxona ikkiga bo'linib ketdi: {same}"

            artel_name = (
                await c.execute(
                    text("SELECT c.name FROM jobs j JOIN companies c ON c.id = j.company_id"
                         " WHERE j.id = :j"),
                    {"j": job_ids[2]},
                )
            ).scalar_one()
            assert artel_name == f"Artel {tag}"

            # Hech bir vakansiya korxonasiz qolmadi
            orphan = (
                await c.execute(
                    text("SELECT count(*) FROM jobs WHERE company_id IS NULL")
                )
            ).scalar_one()
            assert orphan == 0

            # Backfill O'YLAB TOPILGAN hamkorlik holatini yozmaydi
            statuses = set(
                (
                    await c.execute(
                        text("SELECT DISTINCT partnership_status FROM companies")
                    )
                ).scalars()
            )
            assert statuses == {"PROSPECT"}, statuses

            # 2. Eski vakansiyalar OMMAVIY bo'lib qoldi (eski xatti-harakat)
            vis = set(
                (await c.execute(text("SELECT DISTINCT visibility FROM jobs"))).scalars()
            )
            assert vis == {"PUBLIC"}, vis

            # 3. `department` enumi katalogga xaritalandi, ENUM ustuni JOYIDA
            prog = (
                await c.execute(
                    text(
                        "SELECT ci.code FROM students s JOIN catalog_items ci"
                        " ON ci.id = s.program_id WHERE s.id = :s"
                    ),
                    {"s": student_ids[0]},
                )
            ).scalar_one()
            assert prog == "COMPUTER_ENGINEERING"
            assert (
                await c.execute(
                    text("SELECT department::text FROM students WHERE id = :s"),
                    {"s": student_ids[0]},
                )
            ).scalar_one() == "COMPUTER_ENGINEERING"

            # 4. `language_level` -> `student_languages` (ingliz tili, tasdiqlangan)
            rows = (
                await c.execute(
                    text(
                        "SELECT language_code, level::text, is_verified FROM student_languages"
                        " WHERE student_id = ANY(:ids)"
                    ),
                    {"ids": student_ids},
                )
            ).all()
            assert rows == [("en", "B2", True)], rows  # NULL darajali talaba qator yaratmaydi

            # 5. Nomzodlik statusi xaritasi + AI maydonlari ajratilgani
            got = {
                (r.job_id, r.student_id): (
                    r.candidacy_status, r.ai_shortlisted_at is not None,
                    r.shared_at is not None,
                )
                for r in (
                    await c.execute(
                        text(
                            "SELECT job_id, student_id, candidacy_status::text AS"
                            " candidacy_status, ai_shortlisted_at, shared_at FROM applications"
                            " WHERE job_id = ANY(:ids)"
                        ),
                        {"ids": job_ids},
                    )
                ).all()
            }
            # `shared_at` ustuni 0007 dan keyin: taqdim etilgan yoki undan
            # keyin ilgarilagan HAR QANDAY nomzodlikda vaqt bo'lishi SHART
            # (`ck_applications_shared_needs_time`). Ish taklifi berilgan
            # nomzod albatta taqdim etilgan, shuning uchun 0007 `OFFERED`
            # qatoriga ham taxminiy vaqt (`updated_at`) qo'yadi — aniq payt
            # eski ma'lumotda yo'q, lekin NULL qoldirish nomuvofiq qator
            # yaratardi va kuzatuv navbati (reja §11) uni ko'rmasdi.
            assert got == {
                (job_ids[0], student_ids[0]): ("INTERNAL", False, False),   # APPLIED
                (job_ids[0], student_ids[1]): ("INTERNAL", True, False),    # SHORTLISTED
                (job_ids[1], student_ids[0]): ("SHARED", True, True),       # RECOMMENDED
                (job_ids[1], student_ids[1]): ("OFFERED", False, True),     # ACCEPTED (0007)
                (job_ids[2], student_ids[0]): ("REJECTED", False, False),   # REJECTED
            }, got

            # `ACCEPTED -> OFFERED` (STARTED emas): eski ma'lumot ish boshlaganini
            # tasdiqlamaydi, shuning uchun natija maydonlari bo'sh qolishi kerak.
            started = (
                await c.execute(
                    text(
                        "SELECT count(*) FROM applications WHERE job_id = ANY(:ids)"
                        " AND (started_on IS NOT NULL OR candidacy_status = 'STARTED')"
                    ),
                    {"ids": job_ids},
                )
            ).scalar_one()
            assert started == 0

            # 6. 0006: yo'nalish katalog FK'siga ko'chdi
            prog_link = (
                await c.execute(
                    text(
                        "SELECT ci.code FROM jobs j JOIN catalog_items ci"
                        " ON ci.id = j.target_program_id WHERE j.id = ANY(:ids)"
                    ),
                    {"ids": job_ids},
                )
            ).scalars().all()
            assert set(prog_link) == {"COMPUTER_ENGINEERING"}, prog_link
            # Ikkala ustun ham NOT NULL bo'ldi
            nullable = dict(
                (
                    await c.execute(
                        text(
                            "SELECT table_name || '.' || column_name, is_nullable"
                            " FROM information_schema.columns WHERE"
                            " (table_name='students' AND column_name IN ('program_id','department'))"
                            " OR (table_name='jobs' AND column_name IN"
                            "     ('target_program_id','target_department'))"
                        )
                    )
                ).all()
            )
            assert nullable == {
                "students.program_id": "NO",
                "jobs.target_program_id": "NO",
                # Muzlatilgan snapshot -> NULLABLE (yangi qatorlarda bo'sh qoladi)
                "students.department": "YES",
                "jobs.target_department": "YES",
            }, nullable
            # Eski qatorlarda snapshot SAQLANDI (ma'lumot yo'qolmadi)
            assert (
                await c.execute(
                    text("SELECT department::text FROM students WHERE id = :s"),
                    {"s": student_ids[0]},
                )
            ).scalar_one() == "COMPUTER_ENGINEERING"
            # Indekslar ishlatiladigan ustunga ko'chdi
            idx = set(
                (
                    await c.execute(
                        text(
                            "SELECT indexname FROM pg_indexes WHERE indexname IN"
                            " ('idx_students_department_gpa','idx_students_program_gpa',"
                            "  'idx_jobs_status_dept','idx_jobs_status_program')"
                        )
                    )
                ).scalars()
            )
            assert idx == {"idx_students_program_gpa", "idx_jobs_status_program"}, idx

            # 7. Eski ustun olib tashlandi, TURI esa downgrade uchun qoldi
            assert (
                await c.execute(
                    text(
                        "SELECT count(*) FROM information_schema.columns"
                        " WHERE table_name='applications' AND column_name='status'"
                    )
                )
            ).scalar_one() == 0
            assert (
                await c.execute(
                    text("SELECT count(*) FROM pg_type WHERE typname='app_status_enum'")
                )
            ).scalar_one() == 1

        # Tozalash — RESTRICT sababli tartib muhim
        async with engine.begin() as c:
            await c.execute(
                text("DELETE FROM applications WHERE job_id = ANY(:ids)"), {"ids": job_ids}
            )
            await c.execute(text("DELETE FROM jobs WHERE id = ANY(:ids)"), {"ids": job_ids})
            await c.execute(
                text("DELETE FROM students WHERE id = ANY(:ids)"), {"ids": student_ids}
            )
            await c.execute(
                text("DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE corporate_email LIKE :p)"),
                {"p": f"%{tag}@turin.uz"},
            )
            await c.execute(
                text("DELETE FROM users WHERE corporate_email LIKE :p"),
                {"p": f"%{tag}@turin.uz"},
            )
            await c.execute(text("DELETE FROM companies WHERE name LIKE :p"), {"p": f"%{tag}"})
    finally:
        # Sxema qanday bo'lsa, shunday qoldirilsin — keyingi ishga tushishga xalaqit qilmasin.
        _alembic("upgrade", "head")
        await engine.dispose()


# ── Faza 2: ruxsat matritsasi ───────────────────────────────────────────────

def test_technical_admin_has_no_business_powers() -> None:
    """Reja §5: texnik adminning biznes vakolati AVTOMATIK kengaymasin."""
    from app.core.permissions import MATRIX, Perm, has_perm
    from app.models.enums import UserRole

    for perm in (
        Perm.JOB_WRITE, Perm.CANDIDATE_READ, Perm.SHORTLIST_RUN, Perm.DOCUMENT_REVIEW,
        Perm.DOSSIER_EXPORT, Perm.LIST_SHARE, Perm.CANDIDACY_OUTCOME,
        Perm.REQUEST_REVIEW, Perm.PROFILE_VERIFY, Perm.COMPANY_WRITE, Perm.LIST_MANAGE,
    ):
        assert not has_perm(UserRole.SUPER_ADMIN, perm), perm
    # Texnik vakolat esa unda bo'lishi kerak
    assert has_perm(UserRole.SUPER_ADMIN, Perm.USER_ADMIN)
    assert has_perm(UserRole.SUPER_ADMIN, Perm.AUDIT_READ)
    # Har bir Perm matritsada bor — unutilgani jimgina 403 bo'lib qolmasin
    assert set(MATRIX) == set(Perm)


def test_student_role_has_no_staff_permission() -> None:
    from app.core.permissions import Perm, has_perm
    from app.models.enums import UserRole

    for perm in Perm:
        assert not has_perm(UserRole.STUDENT, perm), perm


def test_department_head_reads_reports_but_cannot_write_jobs() -> None:
    from app.core.permissions import Perm, has_perm
    from app.models.enums import UserRole

    assert has_perm(UserRole.DEPARTMENT_HEAD, Perm.REPORT_READ)
    assert has_perm(UserRole.DEPARTMENT_HEAD, Perm.CLOSURE_APPROVE)
    # Yo'nalish ro'yxati akademik tuzilma -> rahbar yozadi (2026-09-18 qarori)
    assert has_perm(UserRole.DEPARTMENT_HEAD, Perm.CATALOG_WRITE)
    assert not has_perm(UserRole.PLACEMENT_OFFICER, Perm.CATALOG_WRITE)
    assert not has_perm(UserRole.DEPARTMENT_HEAD, Perm.JOB_WRITE)
    assert not has_perm(UserRole.DEPARTMENT_HEAD, Perm.SHORTLIST_RUN)


# ── Faza 3: DB cheklovlari ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_db_constraints_enforce_plan_rules() -> None:
    """Qismli unikallik, rozilik doirasi va yopish sababi DB darajasida."""
    from sqlalchemy.exc import IntegrityError

    tag = uuid.uuid4().hex[:8]
    engine = create_async_engine(settings.DATABASE_URL)
    try:
        async with engine.begin() as c:
            uid = (
                await c.execute(
                    text(
                        "INSERT INTO users (corporate_email, role, language, is_active,"
                        " email_verified) VALUES (:e, 'STUDENT', 'UZ', TRUE, TRUE)"
                        " RETURNING id"
                    ),
                    {"e": f"c.{tag}@turin.uz"},
                )
            ).scalar_one()
            sid = (
                await c.execute(
                    text(
                        "INSERT INTO students (user_id, student_id_number, first_name,"
                        " last_name, program_id, current_gpa, graduation_year) VALUES"
                        " (:u, :n, 'A', 'B',"
                        "  (SELECT id FROM catalog_items"
                        "   WHERE type = 'PROGRAM' AND code = 'COMPUTER_ENGINEERING'),"
                        "  3.0, 2026) RETURNING id"
                    ),
                    {"u": uid, "n": f"C{tag}"},
                )
            ).scalar_one()

        # 1. Bir talabada har tur bo'yicha bitta YOPILMAGAN ariza (reja §6)
        async with engine.begin() as c:
            await c.execute(
                text("INSERT INTO employment_requests (student_id, type, status)"
                     " VALUES (:s, 'JOB', 'SUBMITTED')"),
                {"s": sid},
            )
        with pytest.raises(IntegrityError):
            async with engine.begin() as c:
                await c.execute(
                    text("INSERT INTO employment_requests (student_id, type, status)"
                         " VALUES (:s, 'JOB', 'DRAFT')"),
                    {"s": sid},
                )
        # Boshqa TUR esa bloklanmaydi
        async with engine.begin() as c:
            await c.execute(
                text("INSERT INTO employment_requests (student_id, type, status)"
                     " VALUES (:s, 'INTERNSHIP', 'DRAFT')"),
                {"s": sid},
            )

        # 2. CLOSED bo'lsa sabab MAJBURIY (reja §6)
        with pytest.raises(IntegrityError):
            async with engine.begin() as c:
                await c.execute(
                    text("INSERT INTO employment_requests (student_id, type, status)"
                         " VALUES (:s, 'TRAINEESHIP', 'CLOSED')"),
                    {"s": sid},
                )

        # 3. Rozilik doirasi majburiy: korxona YOKI vakansiya (reja §8)
        with pytest.raises(IntegrityError):
            async with engine.begin() as c:
                await c.execute(
                    text(
                        "INSERT INTO consent_records (student_id, text_version, granted_at)"
                        " VALUES (:s, 'v1', NOW())"
                    ),
                    {"s": sid},
                )

        # 4. Talabani o'chirish nomzodlik tarixini yo'q qilmaydi (reja §5)
        async with engine.begin() as c:
            jid = (
                await c.execute(
                    text(
                        "INSERT INTO jobs (created_by, company_name, title,"
                        " target_program_id, description) VALUES (:cb, :cn, 'T',"
                        "  (SELECT id FROM catalog_items"
                        "   WHERE type = 'PROGRAM' AND code = 'COMPUTER_ENGINEERING'),"
                        "  'd') RETURNING id"
                    ),
                    {"cb": uid, "cn": f"Co {tag}"},
                )
            ).scalar_one()
            await c.execute(
                text("INSERT INTO applications (job_id, student_id) VALUES (:j, :s)"),
                {"j": jid, "s": sid},
            )
        with pytest.raises(IntegrityError):
            async with engine.begin() as c:
                await c.execute(text("DELETE FROM students WHERE id = :s"), {"s": sid})
        with pytest.raises(IntegrityError):
            async with engine.begin() as c:
                await c.execute(text("DELETE FROM jobs WHERE id = :j"), {"j": jid})

        # Tozalash
        async with engine.begin() as c:
            await c.execute(text("DELETE FROM applications WHERE job_id = :j"), {"j": jid})
            await c.execute(text("DELETE FROM jobs WHERE id = :j"), {"j": jid})
            await c.execute(
                text("DELETE FROM employment_requests WHERE student_id = :s"), {"s": sid}
            )
            await c.execute(text("DELETE FROM students WHERE id = :s"), {"s": sid})
            await c.execute(text("DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE id = :u)"), {"u": uid})
            await c.execute(text("DELETE FROM users WHERE id = :u"), {"u": uid})
    finally:
        await engine.dispose()


# ── Faza 4: INTERNAL nomzodlik talabaga KO'RINMAYDI ─────────────────────────

@pytest.mark.asyncio
async def test_internal_candidacy_hidden_from_student() -> None:
    """Reja §8: "INTERNAL hech qanday 'yuborildi' xabarini chiqarmaydi".

    AI saralashi yaratgan nomzodlik `invited_at IS NULL` bo'ladi va talabaning
    "arizalarim" ro'yxatida CHIQMASLIGI kerak.
    """
    from app.core.database import AsyncSessionLocal
    from app.models.application import Application
    from app.models.enums import CandidacyStatus
    from app.models.job import Job
    from app.models.student import Student
    from app.models.user import User
    from app.services import job_service

    tag = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        user = User(corporate_email=f"i.{tag}@turin.uz", email_verified=True)
        db.add(user)
        await db.flush()
        student = Student(
            user_id=user.id, student_id_number=f"I{tag}", first_name="A", last_name="B",
            program_id=await program_id(db), current_gpa=3.0, graduation_year=2026,
        )
        job = Job(
            created_by=user.id, company_name=f"Co {tag}", title="T",
            target_program_id=await program_id(db), description="d",
        )
        db.add_all([student, job])
        await db.flush()

        internal = Application(
            job_id=job.id, student_id=student.id,
            candidacy_status=CandidacyStatus.INTERNAL,  # invited_at = NULL
        )
        db.add(internal)
        await db.commit()

        # ID'lar oddiy o'zgaruvchiga olinadi: commitdan keyin ORM atributiga
        # murojaat qilish lazy refresh chaqiradi, u esa async kontekstda ishlamaydi.
        job_id, student_id, user_id = job.id, student.id, user.id

        try:
            mine = await job_service.list_my_applications(db, student)
            assert mine == [], "ichki nomzodlik talabaga ko'rinib qoldi"

            # Taklif yuborilgandan keyin esa KO'RINADI
            from datetime import UTC, datetime

            internal.candidacy_status = CandidacyStatus.INVITED
            internal.invited_at = datetime.now(UTC)
            await db.commit()
            mine = await job_service.list_my_applications(db, student)
            assert len(mine) == 1
            assert mine[0].candidacy_status is CandidacyStatus.INVITED
        finally:
            await db.execute(
                text("DELETE FROM applications WHERE job_id = :j"), {"j": job_id}
            )
            await db.execute(text("DELETE FROM jobs WHERE id = :j"), {"j": job_id})
            await db.execute(text("DELETE FROM students WHERE id = :s"), {"s": student_id})
            await db.execute(text("DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE id = :u)"), {"u": user_id})
            await db.execute(text("DELETE FROM users WHERE id = :u"), {"u": user_id})
            await db.commit()


@pytest.mark.asyncio
async def test_private_job_hidden_from_student_feed() -> None:
    """Reja §7: PRIVATE vakansiya ommaviy ro'yxatda CHIQMAYDI."""
    from app.core.database import AsyncSessionLocal
    from app.models.enums import Visibility
    from app.models.job import Job
    from app.models.user import User
    from app.services import job_service

    tag = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        user = User(corporate_email=f"p.{tag}@turin.uz", email_verified=True)
        db.add(user)
        await db.flush()
        pid = await program_id(db)
        public = Job(
            created_by=user.id, company_name=f"Pub {tag}", title=f"PUB-{tag}",
            target_program_id=pid, description="d", visibility=Visibility.PUBLIC,
        )
        private = Job(
            created_by=user.id, company_name=f"Priv {tag}", title=f"PRIV-{tag}",
            target_program_id=pid, description="d", visibility=Visibility.PRIVATE,
        )
        db.add_all([public, private])
        await db.commit()
        job_ids, user_id = [public.id, private.id], user.id

        try:
            titles = {j.title for j in await job_service.list_active(db, limit=500)}
            assert f"PUB-{tag}" in titles
            assert f"PRIV-{tag}" not in titles, "yopiq vakansiya lentaga chiqib ketdi"
        finally:
            await db.execute(
                text("DELETE FROM jobs WHERE id = ANY(:ids)"), {"ids": job_ids}
            )
            await db.execute(text("DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE id = :u)"), {"u": user_id})
            await db.execute(text("DELETE FROM users WHERE id = :u"), {"u": user_id})
            await db.commit()


# ── Faza 5: katalog — "keyinchalik to'ldiriladigan o'rin" ───────────────────

@pytest.mark.asyncio
async def test_catalog_can_be_filled_without_migration() -> None:
    """Yo'nalishlar ro'yxati HAR YILI o'zgarishi mumkin (2026-09-18 qarori).

    Shu sababli yangi yo'nalish qo'shish va eskisini nofaol qilish MIGRATSIYASIZ
    ishlashi kerak. Nofaol yozuv tanlov ro'yxatiga chiqmaydi, lekin unga
    bog'langan qatorlar buzilmaydi.
    """
    from fastapi import HTTPException

    from app.core.database import AsyncSessionLocal
    from app.models.enums import CatalogItemType
    from app.schemas.catalog import CatalogItemIn, CatalogItemUpdate
    from app.services import catalog_service

    tag = uuid.uuid4().hex[:6].upper()
    async with AsyncSessionLocal() as db:
        created = await catalog_service.create(
            db,
            CatalogItemIn(
                type=CatalogItemType.PROGRAM,
                code=f"NEW_{tag}",
                name_uz="Yangi yo'nalish",
                name_ru="Новое направление",
                name_en="New Programme",
                sort_order=99,
            ),
        )
        await db.commit()
        new_id = created.id
        try:
            # 1. Tanlov ro'yxatida ko'rinadi, til bo'yicha nom bilan
            opts = await catalog_service.options(db, CatalogItemType.PROGRAM, "RU")
            row = next(o for o in opts if o.code == f"NEW_{tag}")
            assert row.label == "Новое направление"
            # Tarjima yo'q bo'lsa UZ ga qaytadi
            opts_de = await catalog_service.options(db, CatalogItemType.PROGRAM, "DE")
            assert next(o for o in opts_de if o.code == f"NEW_{tag}").label == "Yangi yo'nalish"

            # 2. Bir turda takroriy kod — 409
            with pytest.raises(HTTPException) as exc:
                await catalog_service.create(
                    db,
                    CatalogItemIn(
                        type=CatalogItemType.PROGRAM,
                        code=f"NEW_{tag}",
                        name_uz="Takror",
                    ),
                )
            assert exc.value.status_code == 409
            # Rollbackdan keyin sessiya ishlashda davom etsin
            await db.rollback()

            # 3. BOSHQA turda o'sha kod mumkin (uniq — (type, code))
            other = await catalog_service.create(
                db,
                CatalogItemIn(
                    type=CatalogItemType.REGION, code=f"NEW_{tag}", name_uz="Viloyat"
                ),
            )
            await db.commit()
            # `rollback()` barcha obyektni bo'shatadi (`expire_on_commit=False`
            # bunga ta'sir qilmaydi), shuning uchun ID oldindan olinadi.
            other_id = other.id

            # 4. Nofaol qilish tanlov ro'yxatidan olib tashlaydi, o'chirmaydi
            await catalog_service.update(db, new_id, CatalogItemUpdate(is_active=False))
            await db.commit()
            codes = {o.code for o in await catalog_service.options(db, CatalogItemType.PROGRAM)}
            assert f"NEW_{tag}" not in codes
            full = await catalog_service.list_items(
                db, CatalogItemType.PROGRAM, include_inactive=True
            )
            assert f"NEW_{tag}" in {i.code for i in full}

            # 5. O'ziga ota bo'lish va turlar aralashishi rad etiladi
            with pytest.raises(HTTPException) as exc:
                await catalog_service.update(
                    db, new_id, CatalogItemUpdate(parent_id=new_id)
                )
            assert exc.value.status_code == 422
            await db.rollback()
            with pytest.raises(HTTPException) as exc:
                await catalog_service.update(
                    db, new_id, CatalogItemUpdate(parent_id=other_id)
                )
            assert exc.value.status_code == 422
            await db.rollback()
        finally:
            await db.execute(
                text("DELETE FROM catalog_items WHERE code = :c"), {"c": f"NEW_{tag}"}
            )
            await db.commit()


@pytest.mark.asyncio
async def test_catalog_row_in_use_cannot_be_deleted() -> None:
    """Yo'nalish o'chirilsa talabaning profili "yo'nalishsiz" qolardi.

    DB'da RESTRICT turadi — o'chirish o'rniga `is_active=false` ishlatiladi.
    """
    from sqlalchemy.exc import IntegrityError

    from app.core.database import AsyncSessionLocal
    from app.models.catalog import CatalogItem
    from app.models.enums import CatalogItemType
    from app.models.student import Student
    from app.models.user import User

    tag = uuid.uuid4().hex[:6].upper()
    async with AsyncSessionLocal() as db:
        item = CatalogItem(
            type=CatalogItemType.PROGRAM, code=f"USED_{tag}", name_uz="Ishlatilmoqda"
        )
        user = User(corporate_email=f"cat.{tag}@turin.uz".lower(), email_verified=True)
        db.add_all([item, user])
        await db.flush()
        student = Student(
            user_id=user.id, student_id_number=f"K{tag}", first_name="A", last_name="B",
            current_gpa=3.0, graduation_year=2026, program_id=item.id,
        )
        db.add(student)
        await db.commit()
        item_id, student_id, user_id = item.id, student.id, user.id

    try:
        async with AsyncSessionLocal() as db:
            with pytest.raises(IntegrityError):
                await db.execute(
                    text("DELETE FROM catalog_items WHERE id = :i"), {"i": item_id}
                )
                await db.commit()
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM students WHERE id = :s"), {"s": student_id})
            await db.execute(text("DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE id = :u)"), {"u": user_id})
            await db.execute(text("DELETE FROM users WHERE id = :u"), {"u": user_id})
            await db.execute(text("DELETE FROM catalog_items WHERE id = :i"), {"i": item_id})
            await db.commit()


# ── Faza 6: yo'nalish katalogdan — 0006 ────────────────────────────────────

@pytest.mark.asyncio
async def test_candidate_row_carries_program_ref() -> None:
    """`list_candidates` nomzod qatorini yo'nalish havolasi bilan qaytaradi.

    Bu yo'l hech qanday test bilan qoplanmagan edi. Ikki xavf bir vaqtda:
      1. `CandidateRow.program` — ORM obyekti ichki `CatalogRef` ga
         validatsiya qilinadi; sxema `from_attributes` bo'lmasa 500 beradi.
      2. `Student.program` munosabati `selectinload` bilan yuklanmasa, async
         sessiyada lazy load `MissingGreenlet` beradi.
    """
    from app.core.database import AsyncSessionLocal
    from app.models.application import Application
    from app.models.enums import CandidacyStatus
    from app.models.job import Job
    from app.models.student import Student
    from app.models.user import User
    from app.services import job_service

    tag = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        pid = await program_id(db)
        user = User(corporate_email=f"cr.{tag}@turin.uz", email_verified=True)
        # `list_candidates` — XODIM yo'li. `viewer` kalit so'zi standart
        # qiymatsiz, ya'ni uni tushirib qoldirgan kod `TypeError` bilan darhol
        # yiqiladi (ko'rinish filtri jimgina chetlab o'tilmaydi).
        officer = User(
            corporate_email=f"cr.of.{tag}@turin.uz", email_verified=True,
            role="PLACEMENT_OFFICER",
        )
        db.add_all([user, officer])
        await db.flush()
        student = Student(
            user_id=user.id, student_id_number=f"CR{tag}", first_name="Aziz",
            last_name="Karimov", program_id=pid, current_gpa=3.6, graduation_year=2026,
        )
        job = Job(
            created_by=user.id, company_name=f"Co {tag}", title="T",
            target_program_id=pid, description="d",
        )
        db.add_all([student, job])
        await db.flush()
        # AI saralagan nomzod -> `list_candidates` ga tushadi
        db.add(
            Application(
                job_id=job.id, student_id=student.id,
                candidacy_status=CandidacyStatus.INTERNAL,
                ai_shortlisted_at=job.created_at or None,
                match_score=77.0,
            )
        )
        await db.commit()
        job_id, student_id = job.id, student.id

        try:
            rows = await job_service.list_candidates(db, officer, job_id)
            assert len(rows) == 1, rows
            row = rows[0]
            assert row.student_name == "Aziz Karimov"
            assert row.program is not None, "yo'nalish havolasi bo'sh qoldi"
            assert row.program.code == "COMPUTER_ENGINEERING"
            assert row.program.name_uz  # nom majburiy
            assert row.candidacy_status is CandidacyStatus.INTERNAL
        finally:
            await db.execute(
                text("DELETE FROM applications WHERE job_id = :j"), {"j": job_id}
            )
            await db.execute(text("DELETE FROM jobs WHERE id = :j"), {"j": job_id})
            await db.execute(text("DELETE FROM students WHERE id = :s"), {"s": student_id})
            await db.execute(
                text("DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE corporate_email LIKE :p)"),
                {"p": f"cr%{tag}@turin.uz"},
            )
            await db.execute(
                text("DELETE FROM users WHERE corporate_email LIKE :p"),
                {"p": f"cr%{tag}@turin.uz"},
            )
            await db.commit()


@pytest.mark.asyncio
async def test_student_can_fix_program_until_staff_verifies() -> None:
    """O'zi aytgan yo'nalishni talaba tuzatadi, tasdiqlangandan keyin — yo'q.

    Ilgari yo'nalish umuman o'zgarmas edi: xato tanlagan talaba uni hech qachon
    tuzata olmasdi va xodimda ham tuzatish yo'li yo'q edi.

    Har faza ALOHIDA sessiyada: `rollback()` sessiyadagi obyektlarni bo'shatadi
    va keyingi atribut o'qishi async kontekstda lazy load bo'lib yiqiladi —
    haqiqiy so'rov oqimida ham har so'rov yangi sessiya oladi.
    """
    from fastapi import HTTPException
    from sqlalchemy import select

    from app.core.database import AsyncSessionLocal
    from app.models.student import Student
    from app.models.user import User
    from app.schemas.student import StudentProfileUpdate
    from app.services import student_service
    from _helpers import PROGRAM_CIVIL

    tag = uuid.uuid4().hex[:8]
    email = f"fx.{tag}@turin.uz"

    async with AsyncSessionLocal() as db:
        first = await program_id(db)
        second = await program_id(db, PROGRAM_CIVIL)
        user = User(corporate_email=email, email_verified=True)
        db.add(user)
        await db.flush()
        db.add(
            Student(
                user_id=user.id, student_id_number=f"FX{tag}", first_name="A",
                last_name="B", program_id=first, current_gpa=3.0, graduation_year=2026,
            )
        )
        await db.commit()
        user_id = user.id

    async def _user(db):
        return (
            await db.execute(select(User).where(User.id == user_id))
        ).scalar_one()

    try:
        # 1. SELF_REPORTED -> talaba o'zi tuzatadi
        async with AsyncSessionLocal() as db:
            out = await student_service.update_profile(
                db, await _user(db), StudentProfileUpdate(program_id=second)
            )
            assert out.program_id == second
            await db.commit()

        # 2. Katalogda yo'q yo'nalish -> 422 (xom IntegrityError emas)
        async with AsyncSessionLocal() as db:
            with pytest.raises(HTTPException) as exc:
                await student_service.update_profile(
                    db, await _user(db), StudentProfileUpdate(program_id=uuid.uuid4())
                )
            assert exc.value.status_code == 422

        # 3. Xodim tasdiqlagandan keyin QULFLANADI
        async with AsyncSessionLocal() as db:
            await db.execute(
                text("UPDATE students SET data_source = 'STAFF_VERIFIED' WHERE user_id = :u"),
                {"u": user_id},
            )
            await db.commit()
        async with AsyncSessionLocal() as db:
            with pytest.raises(HTTPException) as exc:
                await student_service.update_profile(
                    db, await _user(db), StudentProfileUpdate(program_id=first)
                )
            assert exc.value.status_code == 409
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM students WHERE user_id = :u"), {"u": user_id})
            await db.execute(text("DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE id = :u)"), {"u": user_id})
            await db.execute(text("DELETE FROM users WHERE id = :u"), {"u": user_id})
            await db.commit()


def test_bot_program_label_falls_back_to_uzbek() -> None:
    """Bot API'dan uchta nom oladi va tilni o'zi tanlaydi."""
    from app.bot.handlers.actions import _program_label

    ref = {"name_uz": "Kompyuter injiniringi", "name_ru": "Компьютерная инженерия"}
    assert _program_label(ref, "RU") == "Компьютерная инженерия"
    assert _program_label(ref, "UZ") == "Kompyuter injiniringi"
    # EN tarjimasi yo'q -> UZ ga qaytadi ("None" chiqmaydi)
    assert _program_label(ref, "EN") == "Kompyuter injiniringi"
    # Havola umuman yo'q
    assert _program_label(None) == "—"
    assert _program_label({}) == "—"


def test_seed_program_lookup_fails_loudly_on_unknown_code() -> None:
    """TTPU haqiqiy ro'yxati qo'yilganda namunadagi kodlar mos kelmasligi ANIQ.

    `.get()` bo'lsa `None` qaytib, `program_id` NOT NULL bo'lgani uchun xom
    `NotNullViolation` chiqardi — nima qilish kerakligi ko'rinmasdi.
    """
    # `scripts.seed` modul darajasida parol env'larini TALAB QILADI (dev'dan
    # tashqarida standart parol taqiqlangan) — test muhitida ENVIRONMENT=staging,
    # shuning uchun importdan oldin qiymat beramiz.
    os.environ.setdefault("SEED_STAFF_PASSWORD", "test-staff-parol")
    os.environ.setdefault("SEED_STUDENT_PASSWORD", "test-student-parol")
    from scripts.seed import _program_id

    with pytest.raises(SystemExit) as exc:
        _program_id({"COMPUTER_ENGINEERING": "x"}, "YANGI_2027")
    msg = str(exc.value)
    assert "YANGI_2027" in msg
    assert "COMPUTER_ENGINEERING" in msg  # mavjud kodlar ko'rsatiladi
