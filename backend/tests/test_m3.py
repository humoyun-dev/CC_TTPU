"""M3 self-check — composite_score (toza) + PDF + shortlist konveyeri (DB + soxta AI).

    docker compose run --rm api pytest -q tests/test_m3.py
"""
from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from app.ai_pipeline.schemas import CandidateMatchResult  # noqa: E402
from app.models.enums import CandidacyStatus  # noqa: E402
from app.services import dossier_service  # noqa: E402
from app.workers import shortlisting_tasks as st  # noqa: E402
from _helpers import PROGRAM_CIVIL, PROGRAM_MECHANICAL, program_id  # noqa: E402

# ── Toza: composite_score ───────────────────────────────────────────────
# og'irliklar: GPA .30, skills .30, semantic .25, language .15


def test_composite_full_marks() -> None:
    s = st.composite_score(
        gpa=4.0, gpa_max=4.0, skills_coverage=1.0, semantic_score=100.0, cefr_rank=6,
    )
    assert s == 100.0


def test_composite_partial() -> None:
    # GPA 1.0, skills 0.5, semantic 0.8, lang 4/6
    s = st.composite_score(
        gpa=4.0, gpa_max=4.0, skills_coverage=0.5, semantic_score=80.0, cefr_rank=4,
    )
    expected = round(100 * (0.30 * 1.0 + 0.30 * 0.5 + 0.25 * 0.8 + 0.15 * (4 / 6)), 2)
    assert s == expected


def test_composite_no_ai_score_zeroes_semantic() -> None:
    s = st.composite_score(
        gpa=4.0, gpa_max=4.0, skills_coverage=1.0, semantic_score=None, cefr_rank=6,
    )
    # skills yo'q -> 1.0; semantic None -> 0
    assert s == round(100 * (0.30 + 0.30 + 0.0 + 0.15), 2)


def test_composite_gpa_clamped_and_no_lang() -> None:
    s = st.composite_score(
        gpa=9.9, gpa_max=4.0, skills_coverage=0.0, semantic_score=0.0, cefr_rank=0,
    )
    # gpa clamp 1.0; skills 0/1=0; sem 0; lang 0
    assert s == round(100 * 0.30, 2)


def test_composite_language_agnostic_renormalizes() -> None:
    # vakansiya til talab qilmaydi + nomzodда til yo'q -> w4 tushiriladi, 100 ball mumkin
    s = st.composite_score(
        gpa=4.0, gpa_max=4.0, skills_coverage=1.0,
        semantic_score=100.0, cefr_rank=0, job_requires_language=False,
    )
    assert s == 100.0
    # o'sha nomzod til TALAB qilinган ishда jazolаnади
    s2 = st.composite_score(
        gpa=4.0, gpa_max=4.0, skills_coverage=1.0,
        semantic_score=100.0, cefr_rank=0, job_requires_language=True,
    )
    assert s2 == round(100 * (0.30 + 0.30 + 0.25), 2)  # 85.0


# ── PDF ────────────────────────────────────────────────────────────────


def test_build_pdf_bytes() -> None:
    pdf = dossier_service.build_pdf(
        job={
            "id": str(uuid.uuid4()), "title": "Konstruktor", "company_name": "UzAuto",
            "target_program": "Avtomobilsozlik injiniringi", "min_gpa": 3.0,
            "min_language_level": "B2",
        },
        candidates=[
            {
                "name": "Alisher Karimov", "student_id_number": "AUT21",
                "program": "Avtomobilsozlik injiniringi",
                "current_gpa": 3.8, "graduation_year": 2026, "language_level": "C1",
                "verified_skills": ["CATIA"], "match_score": 87.5, "ai_reasoning": "kuchli mos",
            }
        ],
    )
    assert pdf[:5] == b"%PDF-"
    assert len(pdf) > 1500


def test_build_pdf_escapes_markup() -> None:
    # '&' -> reportlab ValueError; '<img src=...>' -> SSRF — ikkаласи ham escape qilinishi kerak
    pdf = dossier_service.build_pdf(
        job={
            "id": "x", "title": "R&D muhandis", "company_name": "Baker & McKenzie",
            "target_program": "IT", "min_gpa": 3.0, "min_language_level": None,
        },
        candidates=[
            {
                "name": '<img src="http://169.254.169.254/">', "student_id_number": "A&1",
                "program": "IT", "current_gpa": 3.5, "graduation_year": 2026,
                "language_level": None, "verified_skills": [], "match_score": 50,
                "ai_reasoning": "GPA > 3.0 & skills < required",
            }
        ],
    )
    assert pdf[:5] == b"%PDF-"


# ── Konveyer (DB + soxta provayder) ────────────────────────────────────


class _RecordingProvider:
    def __init__(self):
        self.contexts: list[dict] = []

    async def score_candidate(self, *, job_context, candidate_context, language="uz"):
        self.contexts.append(candidate_context)
        return CandidateMatchResult(semantic_score=70.0, reasoning="mos", matched_skills=[], missing_skills=[])


async def _seed_job_and_students():
    from app.core.database import AsyncSessionLocal
    from app.models.job import Job
    from app.models.student import Student, StudentSkill
    from app.models.user import User

    sfx = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        officer = User(corporate_email=f"m3off_{sfx}@turin.uz", role="PLACEMENT_OFFICER", is_active=True)
        db.add(officer)
        await db.flush()
        job = Job(
            created_by=officer.id, company_name="UzAuto", title="Konstruktor muhandis",
            target_program_id=await program_id(db, PROGRAM_CIVIL),
            min_gpa=3.0, min_language_level="B2",
            required_skills=["CATIA", "GD&T"], description="Avtomobil shassisi",
        )
        db.add(job)

        specs = [
            ("hi", 3.9, "C1", [("CATIA", True), ("GD&T", True)]),      # top nomzod
            ("mid", 3.2, "B2", [("CATIA", True)]),                     # kiradi
            ("wrongdept", 3.9, "C1", []),                              # boshqa yo'nalish -> chiqadi
            ("lowgpa", 2.5, "C1", []),                                 # GPA past -> chiqadi
            # Til darajasi NOMA'LUM, job B2 talab qiladi -> QOLADI (3-bosqich):
            # ma'lumot yo'qligi talabga mos emaslik emas. Dalil yo'q bo'lgani
            # uchun balli past bo'ladi — chiqarib tashlanmaydi.
            ("nolang", 3.7, None, []),
        ]
        user_ids = [officer.id]
        keep_ids = []
        for tag, gpa, lang, skills in specs:
            u = User(corporate_email=f"m3_{tag}_{sfx}@turin.uz", is_active=True)
            db.add(u)
            await db.flush()
            user_ids.append(u.id)
            s = Student(
                user_id=u.id, student_id_number=f"M3{tag[:3].upper()}{sfx}",
                first_name="Ism", last_name=f"Familiya{tag}", phone_number="+998900000000",
                program_id=await program_id(
                    db, PROGRAM_MECHANICAL if tag == "wrongdept" else PROGRAM_CIVIL
                ),
                current_gpa=gpa, graduation_year=2026, language_level=lang,
            )
            for name, verified in skills:
                s.skills.append(StudentSkill(skill_name=name, proficiency_level="—", is_verified=verified))
            db.add(s)
            await db.flush()
            if tag in ("hi", "mid", "nolang"):
                keep_ids.append(s.id)
        await db.commit()
        return job.id, user_ids, keep_ids


async def _cleanup(job_id, user_ids):
    from sqlalchemy import delete

    from app.core.database import AsyncSessionLocal
    from app.models.application import Application
    from app.models.job import Job
    from app.models.user import User

    async with AsyncSessionLocal() as db:
        # 0005 dan boshlab `applications` -> jobs/students FK'si RESTRICT: nomzodlik
        # tarixi kaskad bilan o'chmasin (reja §5). Shuning uchun tozalash tartibi
        # AVVAL nomzodlik, KEYIN vakansiya/foydalanuvchi.
        await db.execute(delete(Application).where(Application.job_id == job_id))
        await db.execute(delete(Job).where(Job.id == job_id))
        await db.execute(delete(User).where(User.id.in_(user_ids)))
        await db.commit()


async def _apps_for(job_id):
    from sqlalchemy import select

    from app.core.database import AsyncSessionLocal
    from app.models.application import Application

    async with AsyncSessionLocal() as db:
        return list(
            (
                await db.execute(
                    select(Application)
                    .where(Application.job_id == job_id)
                    .order_by(Application.match_score.desc())
                )
            ).scalars()
        )


@pytest.fixture(autouse=True)
async def _dispose_engine():
    yield
    from app.core.database import engine

    await engine.dispose()


@pytest.mark.asyncio
async def test_shortlist_filters_and_scores(monkeypatch) -> None:
    job_id, user_ids, keep_ids = await _seed_job_and_students()
    try:
        rec = _RecordingProvider()
        monkeypatch.setattr(st, "get_ai_provider", lambda: rec)
        res = await st.run_shortlist(str(job_id), top_n=10)

        assert res["scored"] == 3  # hi + mid + nolang (til NOMA'LUM — chiqarilmaydi)
        assert res["shortlisted"] == 3

        apps = await _apps_for(job_id)
        assert {a.student_id for a in apps} == set(keep_ids)
        # AI saralashi BIZNES holatini o'zgartirmaydi: nomzodlik INTERNAL bo'lib
        # qoladi va faqat `ai_shortlisted_at` to'ldiriladi (reja §5).
        assert all(a.candidacy_status is CandidacyStatus.INTERNAL for a in apps)
        assert all(a.ai_shortlisted_at is not None for a in apps)
        # Talaba bu nomzodlikdan XABARDOR EMAS -> "arizalarim"da chiqmaydi (reja §8).
        assert all(a.invited_at is None for a in apps)
        assert all(a.match_score is not None for a in apps)
        # ball bo'yicha tartiblangan (hi > mid: yaxshiroq GPA + ko'proq skill);
        # dalilsiz "nolang" oxirida — ma'lumot kiritmaslik foyda bermaydi.
        assert apps[0].match_score >= apps[1].match_score >= apps[2].match_score
        assert apps[0].student_id == keep_ids[0] and apps[2].student_id == keep_ids[2]

        # PII maskalash: yuborilgan kontekstda ism/telefon BO'LMASLIGI kerak
        blob = str(rec.contexts).lower()
        assert "familiya" not in blob and "+99890" not in blob
        assert any("candidate_token" in c for c in rec.contexts)
    finally:
        await _cleanup(job_id, user_ids)


@pytest.mark.asyncio
async def test_shortlist_ai_down_still_ranks(monkeypatch) -> None:
    job_id, user_ids, keep_ids = await _seed_job_and_students()
    try:
        class _Down:
            async def score_candidate(self, **k):
                raise RuntimeError("no api key")

        monkeypatch.setattr(st, "get_ai_provider", lambda: _Down())
        res = await st.run_shortlist(str(job_id), top_n=10)
        assert res["scored"] == 3
        assert res["skipped_no_ai"] == 3  # semantic yo'q, lekin GPA+skill+til bo'yicha ball bor
        apps = await _apps_for(job_id)
        assert all(a.match_score is not None and a.match_score > 0 for a in apps)
    finally:
        await _cleanup(job_id, user_ids)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
