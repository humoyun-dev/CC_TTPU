"""Talaba uchun karyera yordami (reja 5-bosqich).

    docker compose run --rm api pytest -q tests/test_m39.py

Qabul mezoni: "talaba tavsiyaning sababini tushunadi, bajaradigan keyingi
qadamini ko'radi; AI mavjud bo'lmagan tajribani CV'ga qo'shmaydi".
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

import httpx  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402

from _helpers import program_id, verified  # noqa: E402
from app.ai_pipeline.schemas import CVReviewResult  # noqa: E402
from app.core import tokens  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from app.models.document import StudentDocument  # noqa: E402
from app.models.enums import (  # noqa: E402
    CEFRLevel,
    DocStatus,
    DocType,
    EmploymentStatus,
    JobStatus,
    UserRole,
    Visibility,
)
from app.models.job import Job  # noqa: E402
from app.models.student import StudentSkill  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import career_service, match_explain, student_service  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


# ── Toza mantiq ────────────────────────────────────────────────────────────

AMAP = {"python": "Python", "python3": "Python", "autocad": "AutoCAD", "docker": "Docker"}


def test_guard_moves_skills_the_student_does_not_have_to_learn() -> None:
    """AI "CV'da ta'kidlang" deb talabada YO'Q ko'nikmani aytsa — u "o'rganing" ga o'tadi."""
    raw = CVReviewResult(
        summary="s", skills_to_highlight=["python3", "Docker", "Kubernetes"],
        skills_to_learn=["AutoCAD", "Python"],
    )
    out = career_service.guard_highlight(raw, known={"python"}, amap=AMAP)
    assert out.skills_to_highlight == ["Python"]            # sinonim birlashdi
    assert out.skills_to_learn == ["Docker", "Kubernetes", "AutoCAD"]


def test_tasks_follow_the_explanation_and_explain_why() -> None:
    expl = {
        "rules": [
            {"key": "rule:language", "status": match_explain.UNKNOWN, "required": "B2"},
            {"key": "rule:gpa", "status": match_explain.CLAIMED, "required": 3.0},
        ],
        "skills": [
            {"key": "skill:python", "label": "Python", "kind": "REQUIRED", "status": "UNKNOWN"},
            {"key": "skill:autocad", "label": "AutoCAD", "kind": "REQUIRED", "status": "CLAIMED"},
            {"key": "skill:git", "label": "Git", "kind": "REQUIRED", "status": "MET"},
            {"key": "skill:ansys", "label": "ANSYS", "kind": "PREFERRED", "status": "UNKNOWN"},
        ],
    }
    tasks = career_service.derive_tasks(expl, "UZ")
    assert [t["kind"] for t in tasks] == [
        "upload_language_cert", "verify_gpa", "learn_skill", "prove_skill", "learn_optional",
    ]
    learn = tasks[2]
    assert learn["skill"] == "Python" and "Python" in learn["title"]
    assert learn["reason"] and "career.task_why" not in learn["reason"]   # tarjima qilingan
    assert "B2" in tasks[0]["title"]


# ── Endpointlar ────────────────────────────────────────────────────────────

class _FakeAI:
    def __init__(self, *, fail: bool = False):
        self.fail = fail
        self.systems: list[str] = []

    async def chat(self, *, messages, system=None, language="uz", temperature=None):
        if self.fail:
            raise RuntimeError("AI o'chiq")
        self.systems.append(system or "")
        return "1) Loyihangiz haqida gapirib bering ..."

    async def review_cv(self, *, cv_context, job_context=None, language="uz"):
        if self.fail:
            raise RuntimeError("AI o'chiq")
        return CVReviewResult(
            summary="CV tuzilgan, lekin natijalar o'lchanmagan.",
            issues=[{"section": "projects", "problem": "natija yo'q",
                     "suggestion": "loyiha natijasini raqam bilan yozing"}],
            # Kubernetes talabada YO'Q — qo'riqchi uni "o'rganing" ga o'tkazishi shart.
            skills_to_highlight=["Python", "Kubernetes"],
            skills_to_learn=["AutoCAD"],
        )


def _client():
    from main import app

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1")


async def _world(tag: str, *, with_cv: bool = True, cv_data: dict | None = None) -> dict:
    async with AsyncSessionLocal() as db:
        officer = User(corporate_email=f"m39.o.{tag}@turin.uz", email_verified=True,
                       role=UserRole.PLACEMENT_OFFICER)
        su = User(corporate_email=f"m39.s.{tag}@turin.uz", email_verified=True)
        db.add_all([officer, su])
        await db.flush()
        pid = await program_id(db)
        st = await verified(db, await student_service.onboard(
            db, su, StudentOnboarding(
                student_id_number=f"M39{tag}", first_name="A", last_name="B",
                program_id=pid, current_gpa=3.4, graduation_year=2027,
                employment_status=EmploymentStatus.SEEKING,
            ),
        ))
        db.add(StudentSkill(student_id=st.id, skill_name="Python", proficiency_level="—",
                            source="CV"))
        if with_cv:
            db.add(StudentDocument(
                student_id=st.id, doc_type=DocType.RESUME_CV, file_path=f"m39/{tag}/cv.pdf",
                file_hash="d" * 64, status=DocStatus.AI_VERIFIED, ai_confidence_score=72,
                ai_extracted_data=cv_data if cv_data is not None else {
                    "full_name": "A B", "skills": ["Python"],
                    "education": ["TTPU, Kompyuter injiniringi"],
                    "projects": ["Telegram bot (aloqa: a@b.uz)"], "summary": "Dasturchi",
                },
            ))
        job = Job(
            created_by=officer.id, company_name=f"M39 korxona {tag}",
            title=f"M39 dasturchi {tag}", description="Backend", target_program_id=pid,
            min_gpa=3.0, min_language_level=CEFRLevel.B2,
            required_skills=["Python", "Docker"], preferred_skills=["AutoCAD"],
            visibility=Visibility.PUBLIC, status=JobStatus.ACTIVE,
        )
        closed = Job(
            created_by=officer.id, company_name=f"M39 korxona {tag}",
            title=f"M39 yopiq {tag}", description="yopiq", target_program_id=pid,
            visibility=Visibility.PRIVATE, status=JobStatus.ACTIVE,
        )
        db.add_all([job, closed])
        await db.commit()
        tok = create_access_token(str(su.id), su.role.value)
        return {"h": {"Authorization": f"Bearer {tok}"}, "job_id": job.id,
                "closed_id": closed.id, "student_id": st.id}


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        for stmt in (
            "DELETE FROM jobs WHERE title LIKE :t",
            "DELETE FROM employment_surveys WHERE student_id IN (SELECT id FROM students"
            " WHERE user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u))",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM students WHERE user_id IN (SELECT id FROM users"
            " WHERE corporate_email LIKE :u)",
            "DELETE FROM users WHERE corporate_email LIKE :u",
        ):
            await db.execute(text(stmt), {"u": f"m39.%.{tag}@turin.uz", "t": f"M39 % {tag}"})
        await db.commit()


async def test_next_steps_explain_why_and_disappear_when_done() -> None:
    tag = uuid.uuid4().hex[:8]
    w = await _world(tag, with_cv=False)
    try:
        async with _client() as c:
            r = await c.get("/students/me/next-steps", headers=w["h"])
            assert r.status_code == 200, r.text
            body = r.json()
            keys = [s["key"] for s in body["steps"]]
            for k in ("upload_cv", "review_cv_skills", "add_skills", "add_project",
                      "upload_language_cert", "add_bio"):
                assert k in keys, k
            assert all(s["reason"] and "career.why" not in s["reason"] for s in body["steps"])
            assert body["completeness"] < 50

            await c.post("/students/me/projects", headers=w["h"],
                         json={"title": "Bot", "skills": ["python3"]})
            keys2 = [s["key"] for s in (await c.get("/students/me/next-steps",
                                                    headers=w["h"])).json()["steps"]]
            assert "add_project" not in keys2, "loyiha qo'shilgach qadam qolib ketdi"
    finally:
        await _purge(tag)


async def test_prepare_returns_tasks_even_when_ai_is_down(monkeypatch) -> None:
    tag = uuid.uuid4().hex[:8]
    w = await _world(tag)
    try:
        ai = _FakeAI()
        monkeypatch.setattr(career_service, "get_ai_provider", lambda: ai)
        async with _client() as c:
            r = await c.post("/assistant/prepare", headers=w["h"], json={"job_id": str(w["job_id"])})
            assert r.status_code == 200, r.text
            body = r.json()
            kinds = {(t["kind"], t.get("skill")) for t in body["tasks"]}
            assert ("learn_skill", "Docker") in kinds          # majburiy, profilda yo'q
            assert ("prove_skill", "Python") in kinds          # CV'dan, tasdiqlanmagan
            assert ("upload_language_cert", None) in kinds
            assert body["tips"]

            r = await c.post("/assistant/prepare", headers=w["h"],
                             json={"job_id": str(w["closed_id"])})
            assert r.status_code == 404, "yopiq vakansiya taklifsiz talabaga ochildi"

        monkeypatch.setattr(career_service, "get_ai_provider", lambda: _FakeAI(fail=True))
        async with AsyncSessionLocal() as db:   # kesh ta'sir qilmasin: kontekst o'zgaradi
            await db.execute(text("UPDATE jobs SET description = 'Backend v2' WHERE id = :i"),
                             {"i": str(w["job_id"])})
            await db.commit()
        async with _client() as c:
            r = await c.post("/assistant/prepare", headers=w["h"], json={"job_id": str(w["job_id"])})
            assert r.status_code == 200, r.text
            assert r.json()["tips"] is None and r.json()["tasks"], "AI o'chiqligida vazifalar yo'qoldi"
    finally:
        await _purge(tag)


async def test_cv_review_three_parts_and_ai_cannot_add_missing_skills(monkeypatch) -> None:
    tag = uuid.uuid4().hex[:8]
    w = await _world(tag)
    try:
        monkeypatch.setattr(career_service, "get_ai_provider", lambda: _FakeAI())
        async with _client() as c:
            r = await c.post("/assistant/cv-review", headers=w["h"],
                             json={"job_id": str(w["job_id"])})
            assert r.status_code == 200, r.text
            body = r.json()
            ext = body["extraction"]
            assert "full_name" not in ext and ext["skills"] == ["Python"]
            assert "a@b.uz" not in str(ext["projects"]), "loyiha matnidagi aloqa tozalanmadi"
            q = body["quality"]
            assert q["skills_to_highlight"] == ["Python"]
            assert "Kubernetes" in q["skills_to_learn"], "AI talabada yo'q ko'nikmani CV'ga qo'shdi"
            assert q["issues"][0]["section"] == "projects"
            assert body["fit"]["skills"]                      # moslik — deterministik izoh
    finally:
        await _purge(tag)


async def test_cv_review_without_cv_or_unreadable_cv_says_what_to_do() -> None:
    tag, tag2 = uuid.uuid4().hex[:8], uuid.uuid4().hex[:8]
    w = await _world(tag, with_cv=False)
    w2 = await _world(tag2, cv_data={"error": "AI xatosi"})
    try:
        async with _client() as c:
            r = await c.post("/assistant/cv-review", headers=w["h"], json={})
            assert [s["key"] for s in r.json()["steps"]] == ["upload_cv"]
            r = await c.post("/assistant/cv-review", headers=w2["h"], json={})
            assert [s["key"] for s in r.json()["steps"]] == ["cv_unreadable"]
    finally:
        await _purge(tag)
        await _purge(tag2)


async def test_practice_interview_uses_the_chosen_vacancy(monkeypatch) -> None:
    from app.services import assistant_service

    tag = uuid.uuid4().hex[:8]
    w = await _world(tag)
    try:
        ai = _FakeAI()
        monkeypatch.setattr(assistant_service, "get_ai_provider", lambda: ai)
        async with _client() as c:
            r = await c.post("/assistant/chat", headers=w["h"], json={
                "mode": "interview", "job_id": str(w["job_id"]),
                "messages": [{"role": "user", "content": "boshladik"}]})
            assert r.status_code == 200, r.text
        system = ai.systems[-1]
        assert f"M39 dasturchi {tag}" in system and "Docker" in system
        assert f"M39 korxona {tag}" not in system, "korxona nomi modelga ketdi"
    finally:
        await _purge(tag)


def test_bot_renders_ai_markdown_as_safe_telegram_html() -> None:
    """AI javobidagi `<` Telegram HTML rejimida butun xabarni yiqitardi; `**` xom chiqardi."""
    from app.bot.texts import md_to_html

    src = "### Tayyorgarlik\n**Muhim:** a < b & c\n*   birinchi band\n1. Savol"
    assert md_to_html(src) == (
        "<b>Tayyorgarlik</b>\n<b>Muhim:</b> a &lt; b &amp; c\n• birinchi band\n1. Savol"
    )


def test_long_ai_text_is_clipped_before_html_so_tags_stay_balanced() -> None:
    """Tayyor HTML kesilsa `<b>` yarimta qolib, Telegram butun xabarni rad etardi."""
    from app.bot.handlers.actions import _TG_LIMIT, _fit_html

    tips = "\n".join(f"**{i}. Savol:** a < b javob matni" for i in range(400))
    out = _fit_html(tips)
    assert out.count("<b>") == out.count("</b>")
    # HTML'ga aylantirish matnni uzaytiradi — natija baribir limitga sig'adi.
    assert len(out) <= _TG_LIMIT
    assert _fit_html("**qisqa**") == "<b>qisqa</b>"
