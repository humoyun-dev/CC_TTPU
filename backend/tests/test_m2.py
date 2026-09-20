"""M2 self-check — verifikatsiya qaror mantiqi (toza) + konveyer (DB + soxta AI).

    docker compose run --rm api pytest -q tests/test_m2.py
"""
from __future__ import annotations

import os
import sys
import uuid
from datetime import date
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"  # SQL echo'ni o'chiradi (database.py)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from app.ai_pipeline.schemas import DocumentVerificationResult  # noqa: E402
from app.models.enums import CEFRLevel, DocStatus, DocType  # noqa: E402
from app.services.lang_level import parse_cefr  # noqa: E402
from app.workers import verification_tasks as vt  # noqa: E402
from _helpers import PROGRAM_AUTOMOTIVE, program_id  # noqa: E402

# ── Toza mantiq ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "extracted,ok",
    [
        ("Alisher Karimov", True),
        ("Karimov Alisher Botirovich", True),
        ("ALISHER   KARIMOV", True),
        ("  Alisher  Karimov  ", True),
        ("Bekzod Karimov", False),
        ("Alisher", False),
        (None, False),
        ("", False),
    ],
)
def test_name_matches(extracted, ok) -> None:
    assert vt.name_matches(extracted, "Alisher", "Karimov") is ok


def test_decide_status_paths() -> None:
    assert vt.decide_document_status(confidence=95, name_ok=True, tampered=False) == (
        DocStatus.AI_VERIFIED,
        None,
    )
    assert vt.decide_document_status(confidence=80, name_ok=True, tampered=False) == (
        DocStatus.NEEDS_REVIEW,
        "verify.low_confidence",
    )
    assert vt.decide_document_status(confidence=50, name_ok=True, tampered=False) == (
        DocStatus.REJECTED,
        "verify.low_confidence",
    )
    # ism mos kelmasa -> NEEDS_REVIEW (avtomatik rad emas — o'zbek ismlari translit/apostrof)
    assert vt.decide_document_status(confidence=99, name_ok=False, tampered=False) == (
        DocStatus.NEEDS_REVIEW,
        "verify.name_mismatch",
    )
    assert vt.decide_document_status(confidence=99, name_ok=True, tampered=True) == (
        DocStatus.REJECTED,
        "verify.tampered",
    )
    assert vt.decide_document_status(confidence=None, name_ok=True, tampered=False)[0] == (
        DocStatus.REJECTED
    )


def test_parse_cefr() -> None:
    assert parse_cefr("IELTS", "6.5") is CEFRLevel.B2
    assert parse_cefr("IELTS", "7.0") is CEFRLevel.C1
    assert parse_cefr("IELTS Academic", "8.5") is CEFRLevel.C2
    assert parse_cefr("IELTS", "3.5") is CEFRLevel.A2
    assert parse_cefr("TOEFL iBT", "100") is CEFRLevel.C1
    assert parse_cefr("TOEFL", "72") is CEFRLevel.B2
    assert parse_cefr("Duolingo English Test", "120") is CEFRLevel.C1
    assert parse_cefr(None, "B2") is CEFRLevel.B2
    assert parse_cefr("CEFR", "Level: C1") is CEFRLevel.C1
    assert parse_cefr("AutoCAD", "Passed") is None
    assert parse_cefr("IELTS", None) is None
    # sana bo'lagi ball deb olinmaydi; shkaladan tashqari raqam -> None
    assert parse_cefr("IELTS", "2024-06-01 Overall Band 7.0") is CEFRLevel.C1
    assert parse_cefr("IELTS", "Overall 15") is None
    assert parse_cefr("TOEFL", "999") is None


# ── Konveyer (DB + soxta provayder) ─────────────────────────────────────


class _FakeProvider:
    def __init__(self, *, doc_result=None, resume_result=None):
        self._doc = doc_result
        self._resume = resume_result

    async def verify_document(self, *, file_bytes, mime_type, doc_type, language="uz"):
        return self._doc

    async def parse_resume(self, *, file_bytes=None, text=None, mime_type=None, language="uz"):
        return self._resume


async def _mk_doc(doc_type=DocType.ENGINEERING_CERTIFICATE):
    from app.core.database import AsyncSessionLocal
    from app.models.document import StudentDocument
    from app.models.student import Student
    from app.models.user import User

    suffix = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        user = User(corporate_email=f"m2_{suffix}@turin.uz", is_active=True)
        db.add(user)
        await db.flush()
        student = Student(
            user_id=user.id,
            student_id_number=f"M2{suffix.upper()}",
            first_name="Alisher",
            last_name="Karimov",
            program_id=await program_id(db, PROGRAM_AUTOMOTIVE),
            current_gpa=3.5,
            graduation_year=2026,
        )
        db.add(student)
        await db.flush()
        doc = StudentDocument(
            student_id=student.id,
            doc_type=doc_type,
            file_path="student-documents/fake/key.pdf",
            file_hash=suffix * 8,
        )
        db.add(doc)
        await db.flush()
        await db.commit()
        return user.id, student.id, doc.id


async def _cleanup(user_id):
    from sqlalchemy import delete

    from app.core.database import AsyncSessionLocal
    from app.models.user import User

    # Core DELETE — DB'dagi ON DELETE CASCADE bolalarni (student, docs, skills) tozalaydi.
    async with AsyncSessionLocal() as db:
        await db.execute(delete(User).where(User.id == user_id))
        await db.commit()


async def _reload_doc(doc_id):
    from app.core.database import AsyncSessionLocal
    from app.models.document import StudentDocument
    from app.models.student import Student
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    async with AsyncSessionLocal() as db:
        return (
            await db.execute(
                select(StudentDocument)
                .options(selectinload(StudentDocument.student).selectinload(Student.skills))
                .where(StudentDocument.id == doc_id)
            )
        ).scalar_one()


async def _anoop(*a, **k):
    return None


@pytest.fixture(autouse=True)
def _no_storage_no_telegram(monkeypatch):
    monkeypatch.setattr(vt.storage, "get_document_bytes", lambda key: b"FAKEBYTES")
    monkeypatch.setattr(vt.notifications, "notify_document_result", _anoop)


@pytest.fixture(autouse=True)
async def _dispose_engine():
    # pytest-asyncio har test uchun yangi event loop ochadi; umumiy async engine
    # pool'idagi ulanishlar eski loop'ga bog'lanib qoladi -> har testdan keyin dispose.
    yield
    from app.core.database import engine

    await engine.dispose()


@pytest.mark.asyncio
async def test_pipeline_verifies_and_marks_skill(monkeypatch) -> None:
    user_id, _sid, doc_id = await _mk_doc(DocType.ENGINEERING_CERTIFICATE)
    try:
        fake = _FakeProvider(
            doc_result=DocumentVerificationResult(
                certificate_type="CATIA",
                extracted_name="Alisher Karimov",
                confidence_score=95.0,
                issue_date=date(2025, 1, 1),
            )
        )
        monkeypatch.setattr(vt, "get_ai_provider", lambda: fake)
        out = await vt.run_verification(str(doc_id))
        assert out["status"] == DocStatus.AI_VERIFIED.value
        doc = await _reload_doc(doc_id)
        assert doc.status is DocStatus.AI_VERIFIED
        assert float(doc.ai_confidence_score) == 95.0
        verified = [s.skill_name for s in doc.student.skills if s.is_verified]
        assert "CATIA" in verified
    finally:
        await _cleanup(user_id)


@pytest.mark.asyncio
async def test_pipeline_name_mismatch_goes_to_review(monkeypatch) -> None:
    user_id, _sid, doc_id = await _mk_doc(DocType.ENGINEERING_CERTIFICATE)
    try:
        fake = _FakeProvider(
            doc_result=DocumentVerificationResult(
                certificate_type="SolidWorks",
                extracted_name="Boshqa Odam",
                confidence_score=99.0,
            )
        )
        monkeypatch.setattr(vt, "get_ai_provider", lambda: fake)
        out = await vt.run_verification(str(doc_id))
        assert out["status"] == DocStatus.NEEDS_REVIEW.value
        doc = await _reload_doc(doc_id)
        assert doc.status is DocStatus.NEEDS_REVIEW
        assert doc.review_notes
    finally:
        await _cleanup(user_id)


@pytest.mark.asyncio
async def test_name_matches_uzbek_apostrophe() -> None:
    # G'ulomov / Gulomov, o'g'li — apostrof/tire olib tashlanadi
    assert vt.name_matches("GULOMOV ALISHER", "Alisher", "G'ulomov")
    assert vt.name_matches("Alisher G`ulomov", "Alisher", "Gulomov")
    assert not vt.name_matches("Alisher", "Alisher", "Karimov")  # mononim -> mos emas


@pytest.mark.asyncio
async def test_pipeline_language_cert_sets_cefr(monkeypatch) -> None:
    user_id, _sid, doc_id = await _mk_doc(DocType.LANGUAGE_CERTIFICATE)
    try:
        fake = _FakeProvider(
            doc_result=DocumentVerificationResult(
                certificate_type="IELTS",
                extracted_name="Karimov Alisher",
                score_or_grade="7.5",
                confidence_score=96.0,
            )
        )
        monkeypatch.setattr(vt, "get_ai_provider", lambda: fake)
        await vt.run_verification(str(doc_id))
        doc = await _reload_doc(doc_id)
        assert doc.status is DocStatus.AI_VERIFIED
        assert doc.student.language_level is CEFRLevel.C1
    finally:
        await _cleanup(user_id)


@pytest.mark.asyncio
async def test_resume_low_ats_goes_to_review(monkeypatch) -> None:
    from app.ai_pipeline.schemas import ResumeParseResult

    user_id, _sid, doc_id = await _mk_doc(DocType.RESUME_CV)
    try:
        fake = _FakeProvider(
            resume_result=ResumeParseResult(ats_score=20.0, skills=["Cooking", "Photoshop"])
        )
        monkeypatch.setattr(vt, "get_ai_provider", lambda: fake)
        out = await vt.run_verification(str(doc_id))
        assert out["status"] == DocStatus.NEEDS_REVIEW.value
        doc = await _reload_doc(doc_id)
        assert doc.status is DocStatus.NEEDS_REVIEW
        assert [s.skill_name for s in doc.student.skills] == []  # past ats -> import yo'q
    finally:
        await _cleanup(user_id)


@pytest.mark.asyncio
async def test_pipeline_ai_error_goes_to_review(monkeypatch) -> None:
    user_id, _sid, doc_id = await _mk_doc(DocType.ENGINEERING_CERTIFICATE)
    try:
        class _Boom:
            async def verify_document(self, **k):
                raise RuntimeError("API key not valid")

        monkeypatch.setattr(vt, "get_ai_provider", lambda: _Boom())
        out = await vt.run_verification(str(doc_id))
        assert out["status"] == DocStatus.NEEDS_REVIEW.value
        doc = await _reload_doc(doc_id)
        assert doc.status is DocStatus.NEEDS_REVIEW
    finally:
        await _cleanup(user_id)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
