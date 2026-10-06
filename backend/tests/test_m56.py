"""Eski TTPU CRM'dan ko'chirish (`scripts.import_legacy`, qaror LC).

    docker compose exec -T api python -m pytest -q tests/test_m56.py

Alohida vaqtinchalik bazada eski sxemaning kerakli qismi quriladi va sun'iy
ma'lumot bilan to'ldiriladi: reestr talabasi, induction talabasi, so'rovnomalar
(ishlaydi / ishsiz / faqat baho), hujjat fayli, amaliyot arizasi, xodim.
MinIO o'rniga xotiradagi ombor (CI'da MinIO yo'q).
"""
from __future__ import annotations

import hashlib
import os
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.document import StudentDocument  # noqa: E402
from app.models.enums import DocStatus, DocType, EmploymentStatus, RequestType  # noqa: E402
from app.models.placement import EmploymentRequest, EmploymentSurvey  # noqa: E402
from app.models.registry import StudentRegistryEntry  # noqa: E402
from app.models.student import Student  # noqa: E402
from app.models.user import User  # noqa: E402
from scripts import import_legacy as imp  # noqa: E402

DDL = """
CREATE TABLE catalog_catalogitem (id uuid PRIMARY KEY, created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL,
  type varchar NOT NULL, code varchar, name varchar NOT NULL, is_active bool NOT NULL, sort_order int NOT NULL,
  metadata jsonb NOT NULL DEFAULT '{}', parent_id uuid, name_en varchar NOT NULL DEFAULT '', name_ru varchar NOT NULL DEFAULT '',
  name_uz varchar NOT NULL DEFAULT '');
CREATE TABLE authn_user (id uuid PRIMARY KEY, email varchar NOT NULL, first_name varchar NOT NULL, last_name varchar NOT NULL,
  role varchar NOT NULL, is_active bool NOT NULL, date_joined timestamptz NOT NULL);
CREATE TABLE bot2_studentroster (id uuid PRIMARY KEY, created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL,
  student_external_id varchar NOT NULL, course_year smallint, is_active bool NOT NULL, metadata jsonb NOT NULL DEFAULT '{}',
  program_id uuid, roster_campaign varchar NOT NULL, birth_date date, first_name varchar NOT NULL, last_name varchar NOT NULL);
CREATE TABLE bot2_bot2student (id uuid PRIMARY KEY, created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL,
  student_external_id varchar NOT NULL, telegram_user_id bigint, username varchar NOT NULL DEFAULT '',
  first_name varchar NOT NULL, last_name varchar NOT NULL, gender varchar NOT NULL, phone varchar NOT NULL,
  region_id uuid, roster_id uuid NOT NULL, consent bool NOT NULL, is_job_seeking bool NOT NULL, language varchar NOT NULL,
  state varchar NOT NULL, registration_source varchar NOT NULL);
CREATE TABLE bot2_bot2studentaccount (id uuid PRIMARY KEY, created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL,
  telegram_user_id bigint NOT NULL, is_active bool NOT NULL, student_id uuid NOT NULL);
CREATE TABLE bot2_bot2surveyresponse (id uuid PRIMARY KEY, created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL,
  course_year smallint, survey_campaign varchar NOT NULL, employment_status varchar NOT NULL, employment_company varchar NOT NULL,
  employment_role varchar NOT NULL, suggestions text NOT NULL, consents jsonb NOT NULL, answers jsonb NOT NULL,
  submitted_at timestamptz, program_id uuid, roster_id uuid NOT NULL, student_id uuid NOT NULL, source varchar NOT NULL,
  idempotency_key varchar);
CREATE TABLE bot2_bot2document (id uuid PRIMARY KEY, created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL,
  doc_type varchar NOT NULL, file varchar NOT NULL, original_filename varchar NOT NULL, mime_type varchar NOT NULL,
  file_size int, student_id uuid NOT NULL);
CREATE TABLE ai_verification_document (id uuid PRIMARY KEY, created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL,
  document_type varchar NOT NULL, status varchar NOT NULL, confidence_level varchar, confidence_score float,
  extracted_data jsonb NOT NULL, flags jsonb NOT NULL, ai_summary text NOT NULL, error_message text NOT NULL,
  reviewed_at timestamptz, review_note text NOT NULL, final_decision varchar NOT NULL, reviewed_by_id uuid,
  student_id uuid NOT NULL, source_document_id uuid);
CREATE TABLE internships_internshiprequest (id uuid PRIMARY KEY, created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL,
  company_name varchar NOT NULL, note text NOT NULL, status varchar NOT NULL, staff_comment text NOT NULL,
  reviewed_at timestamptz, employer_id uuid, reviewed_by_id uuid, student_id uuid NOT NULL);
"""


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core import tokens
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


@pytest.fixture
async def legacy(tmp_path):
    """Vaqtinchalik eski baza + media papka; ID'lar testga qaytariladi."""
    tag = uuid.uuid4().hex[:8]
    name = f"legacy_m56_{tag}"
    base = settings.DATABASE_URL.rsplit("/", 1)[0]
    admin = create_async_engine(f"{base}/postgres", isolation_level="AUTOCOMMIT")
    async with admin.connect() as c:
        await c.execute(text(f'CREATE DATABASE "{name}"'))
    url = f"{base}/{name}"
    ids = {k: uuid.uuid4() for k in (
        "program", "region", "staff", "r1", "r_ind", "s1", "s_ind", "sv_emp", "sv_unemp", "sv_q1",
        "doc", "ver", "intern",
    )}
    tg1, tg2 = 900_000_000 + int(tag[:6], 16) % 99_999_999, 800_000_000 + int(tag[2:8], 16) % 99_999_999
    (tmp_path / "bot2").mkdir()
    blob = b"%PDF-1.4 sinov sertifikati " + tag.encode()
    (tmp_path / "bot2" / f"cert_{tag}.pdf").write_bytes(blob)
    eng = create_async_engine(url)
    async with eng.begin() as c:
        for stmt in DDL.strip().split(";"):
            if stmt.strip():
                await c.execute(text(stmt))
        now = "now()"
        await c.execute(text(
            f"INSERT INTO catalog_catalogitem (id, created_at, updated_at, type, code, name, is_active, sort_order, name_ru) VALUES"
            f" (:p, {now}, {now}, 'direction', 'M56-DIR-{tag}', 'Computer Engineering {tag}', true, 1, 'Компьютерная {tag}'),"
            f" (:r, {now}, {now}, 'region', 'REG_SAM', 'Samarkand', true, 1, '')"
        ), {"p": ids["program"], "r": ids["region"]})
        await c.execute(text(
            "INSERT INTO authn_user VALUES (:i, :e, 'Dilnoza', 'Karimova', 'admin', true, now())"
        ), {"i": ids["staff"], "e": f"m56.staff.{tag}@turin.uz"})
        await c.execute(text(
            "INSERT INTO bot2_studentroster (id, created_at, updated_at, student_external_id, course_year, is_active,"
            " program_id, roster_campaign, birth_date, first_name, last_name) VALUES"
            " (:r1, '2026-03-01', '2026-03-01', :sid1, 2, true, :p, 'default', '2004-05-06', 'Aziz', 'Karimov'),"
            " (:ri, '2026-08-20', '2026-08-20', :sid2, NULL, true, NULL, 'induction', NULL, 'Malika', 'Tosheva')"
        ), {"r1": ids["r1"], "ri": ids["r_ind"], "p": ids["program"],
            "sid1": f"M56S{tag}", "sid2": f"IND-M56{tag}"})
        await c.execute(text(
            "INSERT INTO bot2_bot2student (id, created_at, updated_at, student_external_id, telegram_user_id, first_name,"
            " last_name, gender, phone, region_id, roster_id, consent, is_job_seeking, language, state, registration_source)"
            " VALUES (:s1, '2026-03-05', '2026-03-05', :sid1, NULL, 'Aziz', 'Karimov', 'male', '+998901112233', :reg,"
            " :r1, true, false, 'uz', 'registered', 'roster'),"
            " (:si, '2026-08-20', '2026-08-20', :sid2, :tg2, 'Malika', 'Tosheva', 'unspecified', '', NULL, :ri, true,"
            " false, 'ru', 'registered', 'induction')"
        ), {"s1": ids["s1"], "si": ids["s_ind"], "sid1": f"M56S{tag}", "sid2": f"IND-M56{tag}",
            "reg": ids["region"], "r1": ids["r1"], "ri": ids["r_ind"], "tg2": tg2})
        await c.execute(text(
            "INSERT INTO bot2_bot2studentaccount VALUES (:i, now(), now(), :tg, true, :s)"
        ), {"i": uuid.uuid4(), "tg": tg1, "s": ids["s1"]})
        survey = (
            "INSERT INTO bot2_bot2surveyresponse (id, created_at, updated_at, course_year, survey_campaign,"
            " employment_status, employment_company, employment_role, suggestions, consents, answers, submitted_at,"
            " program_id, roster_id, student_id, source) VALUES (:i, :t, :t, :cy, 'default', :st, :co, :ro, '',"
            " CAST(:cons AS jsonb), CAST(:ans AS jsonb), :t, :p, :r, :s, 'survey')"
        )
        await c.execute(text(survey), {"i": ids["sv_unemp"], "t": datetime(2026, 3, 10, tzinfo=UTC), "cy": 2, "st": "unemployed",
                                        "co": "", "ro": "", "cons": '{"want_help": true, "share_with_employers": true}',
                                        "ans": '{"program_label": "x"}', "p": ids["program"], "r": ids["r1"], "s": ids["s1"]})
        await c.execute(text(survey), {"i": ids["sv_emp"], "t": datetime(2026, 5, 10, tzinfo=UTC), "cy": 2, "st": "employed",
                                        "co": "UzAuto", "ro": "Muhandis", "cons": '{"share_with_employers": false}',
                                        "ans": "{}", "p": ids["program"], "r": ids["r1"], "s": ids["s1"]})
        await c.execute(text(survey), {"i": ids["sv_q1"], "t": datetime(2026, 8, 21, tzinfo=UTC), "cy": None, "st": "", "co": "",
                                        "ro": "", "cons": "{}", "ans": '{"q1": "4"}', "p": None,
                                        "r": ids["r_ind"], "s": ids["s_ind"]})
        await c.execute(text(
            "INSERT INTO bot2_bot2document VALUES (:d, now(), now(), 'certificate', :f, 'ielts.pdf', 'application/pdf', 30, :s)"
        ), {"d": ids["doc"], "f": f"bot2/cert_{tag}.pdf", "s": ids["s1"]})
        await c.execute(text(
            "INSERT INTO ai_verification_document VALUES (:v, now(), now(), 'certificate', 'done', 'green', 0.91,"
            " '{\"certificate_title\": \"IELTS\"}', '[]', 'ok', '', now(), '', 'accepted', :staff, :s, :d)"
        ), {"v": ids["ver"], "staff": ids["staff"], "s": ids["s1"], "d": ids["doc"]})
        await c.execute(text(
            "INSERT INTO internships_internshiprequest VALUES (:i, now(), now(), 'Artel', 'Yozgi amaliyot', 'pending',"
            " '', NULL, NULL, NULL, :s)"
        ), {"i": ids["intern"], "s": ids["s1"]})
    await eng.dispose()
    yield {"url": url, "media": tmp_path, "ids": ids, "tag": tag, "tg1": tg1, "tg2": tg2,
           "blob_hash": hashlib.sha256(blob).hexdigest()}
    async with AsyncSessionLocal() as db:
        students = [ids["s1"], ids["s_ind"]]
        users = [imp.student_user_id(s) for s in students] + [imp.staff_user_id(ids["staff"])]
        for stmt, params in (
            ("DELETE FROM employment_requests WHERE student_id = ANY(:s)", {"s": students}),
            ("DELETE FROM employment_surveys WHERE student_id = ANY(:s)", {"s": students}),
            ("DELETE FROM student_documents WHERE student_id = ANY(:s)", {"s": students}),
            ("DELETE FROM students WHERE id = ANY(:s)", {"s": students}),
            ("DELETE FROM users WHERE id = ANY(:u)", {"u": users}),
            ("DELETE FROM student_registry WHERE id = :r", {"r": ids["r1"]}),
            ("DELETE FROM catalog_items WHERE id = :p", {"p": ids["program"]}),
        ):
            await db.execute(text(stmt), params)
        await db.commit()
    async with admin.connect() as c:
        await c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    await admin.dispose()


@pytest.fixture
def memory_store(monkeypatch):
    store: dict[str, bytes] = {}

    def put(name, data, ctype):
        store[name] = data
        return f"{settings.MINIO_BUCKET}/{name}"

    monkeypatch.setattr(imp.storage, "put_document", put)
    monkeypatch.setattr(imp.storage, "get_document_bytes", lambda name: store[name])
    return store


@pytest.mark.asyncio
async def test_import_maps_everything_and_is_idempotent(legacy, memory_store) -> None:
    ids = legacy["ids"]
    report = await imp.run(legacy_url=legacy["url"], media_root=legacy["media"], dry_run=False, verify_files=True)
    assert all(src == dst for src, dst in report["counts"].values()), report["counts"]
    assert report["files_verified"] == (1, 1) and not report["documents_missing_file"]
    assert report["surveys_rating_only_skipped"] == 1  # faqat induction bahosi

    async with AsyncSessionLocal() as db:
        s1 = await db.get(Student, ids["s1"])
        ind = await db.get(Student, ids["s_ind"])
        # Reestrdan o'tgan talaba tasdiqlangan; induction talabasi — yo'q.
        assert s1.registry_entry_id == ids["r1"] and s1.registry_matched_at is not None
        assert ind.registry_entry_id is None and ind.student_id_number == f"IND-M56{legacy['tag']}"
        assert await db.get(StudentRegistryEntry, ids["r_ind"]) is None, "sun'iy induction satri reestrga tushdi"
        # Yo'nalish eski katalogdan; induction talabasida yo'nalish yo'q -> joy egallovchi.
        assert s1.program_id == ids["program"] and ind.program_id == imp.UNKNOWN_PROGRAM
        # Kurs: 2026-03 da 2-kurs -> cohort 2024; Samarkand -> SAMARKAND hududi.
        assert s1.cohort_year == 2024
        # Embedding navbatiga qo'yilgan: busiz AI saralashda ko'chirilgan talaba chiqmasdi.
        assert s1.embedding_stale_at is not None and ind.embedding_stale_at is not None
        assert s1.share_with_employers is False  # eng so'nggi bandlik so'rovnomasidan
        u1 = await db.get(User, imp.student_user_id(ids["s1"]))
        u2 = await db.get(User, imp.student_user_id(ids["s_ind"]))
        assert u1.telegram_id == legacy["tg1"] and u2.telegram_id == legacy["tg2"]
        assert u2.language.value == "RU"
        surveys = {s.id: s for s in (await db.execute(
            select(EmploymentSurvey).where(EmploymentSurvey.student_id == ids["s1"])
        )).scalars()}
        assert surveys[ids["sv_unemp"]].status is EmploymentStatus.SEEKING
        assert surveys[ids["sv_emp"]].status is EmploymentStatus.EMPLOYED
        assert surveys[ids["sv_emp"]].company_name == "UzAuto"
        doc = await db.get(StudentDocument, ids["doc"])
        assert doc.doc_type is DocType.LANGUAGE_CERTIFICATE and doc.status is DocStatus.AI_VERIFIED
        assert doc.file_hash == legacy["blob_hash"] and float(doc.ai_confidence_score) == 91.0
        assert doc.verified_by == imp.staff_user_id(ids["staff"])
        staff = await db.get(User, imp.staff_user_id(ids["staff"]))
        assert staff.is_active is False, "eski xodim hisobi 2FA'siz faol bo'lib qoldi"
        req = await db.get(EmploymentRequest, ids["intern"])
        assert req.type is RequestType.INTERNSHIP and "Artel" in (req.interests or "")

    # Qayta ishga tushirish — dublikat yo'q, sonlar o'zgarmaydi.
    again = await imp.run(legacy_url=legacy["url"], media_root=legacy["media"], dry_run=False, verify_files=False)
    assert again["counts"] == report["counts"]


@pytest.mark.asyncio
async def test_dry_run_writes_nothing(legacy, memory_store) -> None:
    report = await imp.run(legacy_url=legacy["url"], media_root=legacy["media"], dry_run=True, verify_files=False)
    assert report["counts"]["students"] == (2, 2), report  # tranzaksiya ichida ko'rinadi
    assert memory_store == {}, "quruq yugurishda fayl omborga yozildi"
    async with AsyncSessionLocal() as db:
        assert await db.get(Student, legacy["ids"]["s1"]) is None


def test_ensure_bucket_tolerates_parallel_worker_creating_it(monkeypatch) -> None:
    """Bir nechta uvicorn worker bo'sh MinIO'da bir vaqtda ishga tushsa, ikkinchisi
    `BucketAlreadyOwnedByYou` olib ishga tushishi yiqilardi (serverda topildi)."""
    from minio.error import S3Error

    from app.core import storage

    class Fake:
        versioning = False

        def bucket_exists(self, name):
            return False

        def make_bucket(self, name):
            raise S3Error("BucketAlreadyOwnedByYou", "allaqachon", f"/{name}", "r", "h", None)

        def set_bucket_versioning(self, name, cfg):
            self.versioning = True

        def list_objects(self, *a, **k):
            return iter(())

    fake = Fake()
    monkeypatch.setattr(storage, "_client", fake)
    storage.ensure_bucket()
    assert fake.versioning is True


@pytest.mark.asyncio
async def test_create_superadmin_issues_link_and_is_repeatable() -> None:
    from scripts import create_superadmin

    name = f"m56super{uuid.uuid4().hex[:6]}"
    try:
        user, link1 = await create_superadmin.run(name, "Sinov Admin", None)
        assert user.role.value == "SUPER_ADMIN" and user.password_hash is None
        assert "set-password?token=" in link1
        user2, link2 = await create_superadmin.run(name, "Sinov Admin", None)
        assert user2.id == user.id and link2 != link1  # qayta — yangi havola
        # Havoladan parol qo'yilgach KIRA OLADI (prodda "hisob tasdiqlanmagan" 403 edi).
        import httpx

        from main import app

        password = uuid.uuid4().hex
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1") as c:
            r = await c.post("/auth/set-password", json={"token": link2.split("token=")[1], "new_password": password})
            assert r.status_code == 200, r.text
            r = await c.post("/auth/login", json={"identifier": name, "password": password})
            assert r.status_code == 200, r.text
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM audit_log WHERE target_id IN (SELECT id::text FROM users WHERE username = :u)"), {"u": name})
            await db.execute(text("DELETE FROM users WHERE username = :u"), {"u": name})
            await db.commit()
