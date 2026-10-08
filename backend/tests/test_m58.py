"""M58 — talaba xotirasi (qaror LF).

    docker compose exec -T api python -m pytest -q tests/test_m58.py
"""
from __future__ import annotations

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
from sqlalchemy import text  # noqa: E402

from _helpers import program_id  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.enums import EmploymentStatus  # noqa: E402
from app.models.memory import StudentMemory  # noqa: E402
from app.models.student import Student  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import student_service  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core import tokens
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        for q in (
            "DELETE FROM employment_surveys WHERE student_id IN (SELECT id FROM students WHERE"
            " user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u))",
            "DELETE FROM students WHERE user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM users WHERE corporate_email LIKE :u",
        ):
            await db.execute(text(q), {"u": f"%m58.{tag}%"})
        await db.commit()


async def _student(tag: str) -> tuple[uuid.UUID, uuid.UUID]:
    """(student_id, user_id)."""
    async with AsyncSessionLocal() as db:
        u = User(corporate_email=f"m58.{tag}@turin.uz", email_verified=True)
        db.add(u)
        await db.flush()
        st = await student_service.onboard(
            db, u,
            StudentOnboarding(
                student_id_number=f"M58{tag}", first_name="Dilnoza", last_name="Karimova",
                program_id=await program_id(db), current_gpa=3.4,
                graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
            ),
        )
        await db.commit()
        return st.id, u.id


async def test_memory_row_defaults_and_cascades() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        sid, _ = await _student(tag)
        async with AsyncSessionLocal() as db:
            db.add(StudentMemory(student_id=sid))
            await db.commit()
        async with AsyncSessionLocal() as db:
            m = await db.get(StudentMemory, sid)
            assert (m.summary, m.pending_turns, m.summarized_at) == ({}, 0, None)
            # SQL bilan: ORM `Student` ni o'chirsa `surveys` ni NULL qilishga uringan bo'lardi;
            # bu yerda tekshiriladigan narsa — DB darajasidagi ON DELETE CASCADE.
            await db.execute(text("DELETE FROM employment_surveys WHERE student_id = :s"), {"s": sid})
            await db.execute(text("DELETE FROM students WHERE id = :s"), {"s": sid})
            await db.commit()
            left = (await db.execute(text(
                "SELECT count(*) FROM student_memories WHERE student_id = :s"), {"s": sid})).scalar_one()
        assert left == 0, "talaba o'chganda xotira qoldi"
    finally:
        await _purge(tag)


# ── 2. Xulosa xizmati ─────────────────────────────────────────────────────

class _Chat:
    """Soxta provayder: `chat` javobini qaytaradi va so'rovni yozib oladi."""

    def __init__(self, reply):
        self.reply, self.calls = reply, []

    async def chat(self, *, messages, system=None, language="uz", temperature=None):
        self.calls.append({"system": system or "", "messages": messages})
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_clean_summary_scrubs_caps_and_dedupes() -> None:
    from app.services.memory_service import FIELDS, ITEM_MAX, ITEMS_MAX, clean_summary

    out = clean_summary({
        "goals": ["Backend dasturchi bo'lish", "backend dasturchi bo'lish", "  "],
        "interests": [f"band {i}" for i in range(9)],
        "concerns": ["Telefonim +998 90 123 45 67, email ali@mail.uz ga yozing"],
        "advice_given": ["x" * 500],
        "unknown": ["tashlanadi"],
    })
    assert set(out) == set(FIELDS)
    assert out["goals"] == ["Backend dasturchi bo'lish"]
    assert len(out["interests"]) == ITEMS_MAX
    assert "+998" not in out["concerns"][0] and "@" not in out["concerns"][0]
    assert len(out["advice_given"][0]) == ITEM_MAX
    assert out["next_steps"] == []
    assert clean_summary("buzuq") == {f: [] for f in FIELDS}


def test_parse_summary_accepts_json_only() -> None:
    from app.services.memory_service import parse_summary

    good = parse_summary('Mana: {"goals": ["Data analyst"], "next_steps": ["CV yuklash"]} tamom')
    assert good["goals"] == ["Data analyst"] and good["next_steps"] == ["CV yuklash"]
    assert parse_summary("JSON yo'q, oddiy matn") is None
    assert parse_summary('{"boshqa": 1}') is None
    assert parse_summary("{buzuq json") is None


async def test_every_third_turn_enqueues_while_behind(monkeypatch) -> None:
    """Bufferga faqat YANGI juftlik qo'shiladi; xulosa ortda qolar ekan har xabarda navbat."""
    from app.services import memory_service

    queued: list[str] = []
    monkeypatch.setattr(memory_service, "enqueue_update", lambda sid: queued.append(sid))
    tag = uuid.uuid4().hex[:8]
    try:
        sid, _ = await _student(tag)
        for i in range(4):
            async with AsyncSessionLocal() as db:
                await memory_service.note_turn(db, sid, f"savol {i}", f"javob {i}")
                await db.commit()
        assert queued == [str(sid), str(sid)], "3- va 4-xabarda (xulosa hali ortda) navbat"
        async with AsyncSessionLocal() as db:
            m = await db.get(StudentMemory, sid)
            assert m.pending_turns == 4 and len(m.pending_messages) == 8
            assert m.pending_messages[0] == {"role": "user", "content": "savol 0"}
    finally:
        await _purge(tag)


async def test_broker_failure_does_not_break(monkeypatch) -> None:
    """`.delay` xatosi chat so'rovini yiqitmaydi."""
    from app.services import memory_service
    from app.workers import memory_tasks

    def boom(*a, **kw):
        raise ConnectionError("redis yo'q")

    monkeypatch.setattr(memory_tasks.update_memory, "delay", boom)
    memory_service.enqueue_update(str(uuid.uuid4()))   # xato ko'tarilmaydi


async def _memory(sid, *, summary=None, buffer=None, summarized=False) -> None:
    async with AsyncSessionLocal() as db:
        db.add(StudentMemory(
            student_id=sid, summary=summary or {}, pending_messages=buffer or [],
            pending_turns=sum(1 for m in (buffer or []) if m["role"] == "user"),
            summarized_at=datetime.now(UTC) if summarized else None,
        ))
        await db.commit()


async def test_update_merges_and_keeps_old_on_failure(monkeypatch) -> None:
    from app.services import memory_service

    tag = uuid.uuid4().hex[:8]
    try:
        sid, _ = await _student(tag)
        buf = [{"role": "user", "content": "Men data analyst bo'lmoqchiman, tel 901234567"},
               {"role": "assistant", "content": "Yaxshi maqsad"}]
        await _memory(sid, summary={"goals": ["Eski maqsad"], "interests": ["Python"]}, buffer=buf)

        for bad in (_Chat("JSON emas"), _Chat(RuntimeError("429 RESOURCE_EXHAUSTED"))):
            monkeypatch.setattr(memory_service, "get_ai_provider", lambda b=bad: b)
            assert await memory_service.update(sid) == "kept"
        async with AsyncSessionLocal() as db:
            m = await db.get(StudentMemory, sid)
            assert m.summary["goals"] == ["Eski maqsad"] and m.pending_messages == buf, "xatoda bufer yo'qoldi"

        # Qisman JSON: faqat goals va advice_given — interests SAQLANADI.
        fake = _Chat('{"goals": ["Data analyst bo\'lish", "tel 901234567"], "advice_given": ["SQL o\'rganish"]}')
        monkeypatch.setattr(memory_service, "get_ai_provider", lambda: fake)
        assert await memory_service.update(sid) == "ok"
        sent = fake.calls[0]["messages"][0].content
        assert "Eski maqsad" in sent and "data analyst" in sent and "<<<" in sent
        async with AsyncSessionLocal() as db:
            m = await db.get(StudentMemory, sid)
            assert m.summary["interests"] == ["Python"], "qisman JSON boshqa maydonni o'chirdi"
            assert m.summary["advice_given"] == ["SQL o'rganish"] and m.summarized_at is not None
            assert all("901234567" not in g for g in m.summary["goals"]), "raqam tozalanmadi"
            assert m.pending_messages == [] and m.pending_turns == 0
    finally:
        await _purge(tag)


async def test_update_removes_only_what_it_summarised(monkeypatch) -> None:
    """AI ishlayotganda kelgan yangi xabar buferda qoladi."""
    from app.services import memory_service

    tag = uuid.uuid4().hex[:8]
    try:
        sid, _ = await _student(tag)
        await _memory(sid, buffer=[{"role": "user", "content": "u1"}, {"role": "assistant", "content": "a1"}])

        class _Slow:
            async def chat(self, **kw):
                async with AsyncSessionLocal() as db:   # shu payt talaba yana yozdi
                    await memory_service.note_turn(db, sid, "u2", "a2")
                    await db.commit()
                return '{"goals": ["Maqsad"]}'

        monkeypatch.setattr(memory_service, "get_ai_provider", lambda: _Slow())
        monkeypatch.setattr(memory_service, "enqueue_update", lambda s: None)
        assert await memory_service.update(sid) == "ok"
        async with AsyncSessionLocal() as db:
            m = await db.get(StudentMemory, sid)
            assert m.pending_messages == [{"role": "user", "content": "u2"},
                                          {"role": "assistant", "content": "a2"}]
            assert m.pending_turns == 1
    finally:
        await _purge(tag)


async def test_conversation_endings_reach_the_summary(monkeypatch) -> None:
    """Suhbat oxiridagi 1–2 xabar keyingi suhbat bilan birga xulosaga kiradi."""
    from app.services import memory_service

    queued: list[str] = []
    monkeypatch.setattr(memory_service, "enqueue_update", lambda sid: queued.append(sid))
    fake = _Chat('{"goals": ["Backend dasturchi bo\'lish"]}')
    monkeypatch.setattr(memory_service, "get_ai_provider", lambda: fake)
    tag = uuid.uuid4().hex[:8]
    try:
        sid, _ = await _student(tag)
        for u in ("Maqsadim: backend dasturchi bo'lish", "Rahmat"):       # 1-suhbat
            async with AsyncSessionLocal() as db:
                await memory_service.note_turn(db, sid, u, "javob")
                await db.commit()
        async with AsyncSessionLocal() as db:                             # 2-suhbat, ertasi kuni
            await memory_service.note_turn(db, sid, "Rezyume qanday yoziladi?", "javob")
            await db.commit()
        assert queued == [str(sid)]
        assert await memory_service.update(sid) == "ok"
        assert "backend dasturchi" in fake.calls[0]["messages"][0].content
    finally:
        await _purge(tag)


def test_memory_block_lists_only_filled_fields() -> None:
    from app.ai_pipeline.prompts.assistant import memory_block

    assert memory_block({}) == ""
    block = memory_block({"goals": ["Backend"], "interests": [], "next_steps": ["CV yuklash"]})
    assert "OLDINGI SUHBATLAR XULOSASI" in block and "Backend" in block and "CV yuklash" in block
    assert "Qiziqishlari" not in block


# ── 3. Profil konteksti ───────────────────────────────────────────────────

def _m16():
    from tests import test_m16

    return test_m16


async def _enrich(student_id) -> None:
    """m16 dunyosi talabasiga til, CV, ariza va telefon qo'shadi."""
    from app.models.document import StudentDocument
    from app.models.enums import CEFRLevel, DocStatus, DocType, RequestStatus, RequestType
    from app.models.placement import EmploymentRequest
    from app.models.student import StudentLanguage

    async with AsyncSessionLocal() as db:
        st = await db.get(Student, student_id)
        st.phone_number = "+998901234567"
        db.add(StudentLanguage(student_id=student_id, language_code="en", level=CEFRLevel.B2))
        db.add(StudentDocument(
            student_id=student_id, doc_type=DocType.RESUME_CV, status=DocStatus.AI_VERIFIED,
            file_path="student-documents/m58/cv.pdf", file_hash="0" * 64, content_type="application/pdf",
            ai_confidence_score=82, ai_extracted_data={
                "skills": ["Python", "SQL"], "summary": "Backend loyihalar, tel 998901234567",
                "emails": ["x@y.uz"],
            },
        ))
        db.add(EmploymentRequest(student_id=student_id, type=RequestType.INTERNSHIP,
                                 status=RequestStatus.SUBMITTED))
        await db.commit()


async def _unenrich(student_id) -> None:
    """`_enrich` qatorlari — `employment_requests` talabaga RESTRICT bilan bog'langan,
    ular o'chirilmasa m16 tozalovchisi talabani o'chira olmaydi."""
    async with AsyncSessionLocal() as db:
        for q in ("DELETE FROM employment_requests WHERE student_id = :s",
                  "DELETE FROM student_languages WHERE student_id = :s AND language_code = 'en'",
                  "DELETE FROM student_documents WHERE student_id = :s"
                  " AND file_path = 'student-documents/m58/cv.pdf'"):
            await db.execute(text(q), {"s": student_id})
        await db.commit()


async def test_profile_is_useful_and_anonymous() -> None:
    import json

    from app.services import memory_service

    tag = uuid.uuid4().hex[:8]
    w = None
    try:
        w = await _m16()._world(tag)
        await _enrich(w.student_id)
        async with AsyncSessionLocal() as db:
            st = await student_service.get_by_user(
                db, (await db.get(Student, w.student_id)).user_id)
            profile = await memory_service.build_profile(db, st)
        blob = json.dumps(profile, ensure_ascii=False)
        # Foydali
        assert "Python" in blob and {"code": "en", "level": "B2"} in profile["languages"]
        assert profile["cv"]["ats_score"] == 82.0 and "SQL" in profile["cv"]["skills"]
        assert profile["open_requests"] == [{"type": "INTERNSHIP", "status": "SUBMITTED"}]
        assert profile["candidacies"] == [{"title": f"M16 muhandis {tag}", "stage": "SHARED"}]
        # Anonim
        for leak in ("Sevinch", "Aliyeva", f"M16{tag}", f"M16 Korxona {tag}", "901234567",
                     "x@y.uz", str(w.student_id)):
            assert leak not in blob, f"{leak} AI kontekstiga tushdi"
    finally:
        if w is not None:
            await _unenrich(w.student_id)
        await _m16()._purge(tag)


def test_profile_block_is_labelled_data() -> None:
    from app.ai_pipeline.prompts.assistant import profile_block

    block = profile_block({"program": "Kompyuter injiniringi", "verified_skills": ["Python"]})
    assert "TALABA HAQIDA" in block and "Python" in block and "nisbat bermang" in block


# ── 4. Chat ───────────────────────────────────────────────────────────────

def _turns(n: int):
    from app.schemas.assistant import ChatTurn

    return [ChatTurn(role="user" if i % 2 == 0 else "assistant", content=f"xabar {i}")
            for i in range(n)]


async def test_chat_knows_the_student_and_window_shrinks_with_memory(monkeypatch) -> None:
    from app.services import assistant_service, memory_service

    rec = _Chat("javob")
    monkeypatch.setattr(assistant_service, "get_ai_provider", lambda: rec)
    monkeypatch.setattr(memory_service, "enqueue_update", lambda sid: None)
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _m16()._world(tag)
        async with AsyncSessionLocal() as db:
            user = await db.get(User, (await db.get(Student, w.student_id)).user_id)
            await assistant_service.chat(user, _turns(21), "career", db=db)
            await db.commit()
        first = rec.calls[-1]
        assert len(first["messages"]) == 16, "xulosasiz oyna 16 bo'lishi kerak"
        assert "TALABA HAQIDA" in first["system"] and "Python" in first["system"]
        assert "OLDINGI SUHBATLAR XULOSASI" not in first["system"]
        for leak in ("Sevinch", "Aliyeva", f"M16{tag}", f"M16 Korxona {tag}"):
            assert leak not in first["system"], f"{leak} promptga tushdi"

        async with AsyncSessionLocal() as db:
            m = await db.get(StudentMemory, w.student_id)
            m.summary = {"goals": ["Backend dasturchi bo'lish"]}
            m.summarized_at = datetime.now(UTC)
            await db.commit()
        async with AsyncSessionLocal() as db:
            await assistant_service.chat(user, _turns(21), "career", db=db)
            await db.commit()
        second = rec.calls[-1]
        assert len(second["messages"]) == memory_service.MEMORY_WINDOW
        assert "OLDINGI SUHBATLAR XULOSASI" in second["system"]
        assert "Backend dasturchi bo'lish" in second["system"]
    finally:
        await _m16()._purge(tag)


async def test_only_career_turns_of_students_are_counted(monkeypatch) -> None:
    from app.models.enums import UserRole
    from app.services import assistant_service, memory_service

    queued: list = []
    monkeypatch.setattr(memory_service, "enqueue_update", lambda sid: queued.append(sid))
    monkeypatch.setattr(assistant_service, "get_ai_provider", lambda: _Chat("javob"))
    tag = uuid.uuid4().hex[:8]
    try:
        sid, uid = await _student(tag)
        async with AsyncSessionLocal() as db:
            user = await db.get(User, uid)
            staff = User(corporate_email=f"m58.{tag}.staff@turin.uz", email_verified=True,
                         role=UserRole.PLACEMENT_OFFICER)
            db.add(staff)
            await db.commit()
        for _ in range(3):   # sinov suhbati hisoblanmaydi
            async with AsyncSessionLocal() as db:
                await assistant_service.chat(user, _turns(1), "interview", db=db)
                await db.commit()
        async with AsyncSessionLocal() as db:   # talaba profili yo'q — xato ham, hisob ham yo'q
            reply, _ = await assistant_service.chat(staff, _turns(1), "career", db=db)
            await db.commit()
        assert reply == "javob"
        async with AsyncSessionLocal() as db:
            assert await db.get(StudentMemory, sid) is None
        for _ in range(3):
            async with AsyncSessionLocal() as db:
                await assistant_service.chat(user, _turns(1), "career", db=db)
                await db.commit()
        assert len(queued) == 1
        async with AsyncSessionLocal() as db:   # javob ham buferda (xulosaga kiradi)
            assert (await db.get(StudentMemory, sid)).pending_messages[-1] == {
                "role": "assistant", "content": "javob"}
    finally:
        await _purge(tag)


# ── 5. Ko'rinish va ogohlantirish ─────────────────────────────────────────

async def test_coordinator_sees_memory_student_does_not() -> None:
    import httpx

    from app.core.security import create_access_token
    from main import app

    tag = uuid.uuid4().hex[:8]
    try:
        w = await _m16()._world(tag)
        async with AsyncSessionLocal() as db:
            db.add(StudentMemory(student_id=w.student_id, summary={"goals": ["Data analyst"]},
                                 summarized_at=datetime.now(UTC)))
            st = await db.get(Student, w.student_id)
            stu_user = await db.get(User, st.user_id)
            await db.commit()
        stu = {"Authorization": f"Bearer {create_access_token(str(stu_user.id), stu_user.role.value)}"}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://t/api/v1") as c:
            r = await c.get(f"/admin/students/{w.student_id}", headers=w.headers)
            assert r.status_code == 200, r.text
            mem = r.json()["assistant_memory"]
            assert mem["summary"]["goals"] == ["Data analyst"] and mem["summarized_at"]
            assert (await c.get(f"/admin/students/{w.student_id}", headers=stu)).status_code == 403
            me = await c.get("/students/me", headers=stu)
            assert "assistant_memory" not in me.text, "talaba o'z xulosasini ko'rmasligi kerak"
    finally:
        await _m16()._purge(tag)


def test_students_are_told_about_memory() -> None:
    import json

    root = Path(__file__).resolve().parent.parent
    for lang, word in (("uz", "koordinator"), ("ru", "координатор"), ("en", "coordinator")):
        start = json.loads((root / "app" / "locales" / f"{lang}.json").read_text())["bot.assistant_start"]
        assert word in start.lower(), f"{lang}: botda ogohlantirish yo'q"


def test_prompts_keep_students_words_and_hide_block_name() -> None:
    """Jonli sinov (2026-10-08): talaba "backend dasturchi" degan, xulosaga
    "muhandislik karyerasi" yozildi; javobda "[Oldingi suhbatlar xulosasi]"
    manba kabi chiqdi."""
    from app.ai_pipeline.prompts.assistant import MEMORY_SYSTEM, memory_block

    assert "O'Z so'zlari" in MEMORY_SYSTEM
    assert "tilga olmang" in memory_block({"goals": ["Backend"]})


def test_sensitive_topics_are_not_recorded() -> None:
    """Xulosa koordinatorga ko'rinadi — sog'liq, oila, din va h.k. yozilmasin."""
    from app.ai_pipeline.prompts.assistant import MEMORY_SYSTEM

    for word in ("sog'liq", "oila", "din", "siyosiy", "moliyaviy"):
        assert word in MEMORY_SYSTEM, word


# ── Yakuniy review tuzatishlari ───────────────────────────────────────────

async def test_names_never_reach_ai(monkeypatch) -> None:
    """Review (2026-10-08): CV xulosasini AI yozadi va unda talabaning to'liq ismi
    bo'ladi ("Dilshod Tursunov, ... talabasi") — u har chatda Gemini'ga ketardi."""
    import json

    from app.models.document import StudentDocument
    from app.services import career_service, memory_service

    tag = uuid.uuid4().hex[:8]
    w = None
    try:
        w = await _m16()._world(tag)
        await _enrich(w.student_id)
        async with AsyncSessionLocal() as db:
            st = await db.get(Student, w.student_id)
            st.bio = "Sevinch Aliyeva — robototexnika to'garagi sardori"
            cv = (await db.execute(text(
                "SELECT id FROM student_documents WHERE file_path = 'student-documents/m58/cv.pdf'"
                " AND student_id = :s"), {"s": w.student_id})).scalar_one()
            doc = await db.get(StudentDocument, cv)
            doc.ai_extracted_data = {**doc.ai_extracted_data, "full_name": "Sevinch Aliyeva",
                                     # tag — har ishga tushirish o'z keshi: `career:ai` mazmun bo'yicha
                                     # 24 soat saqlaydi, qayta ishga tushirishda AI chaqirilmay qolardi.
                                     "summary": f"SEVINCH ALIYEVA, TTPU talabasi, backend loyihalar {tag}"}
            await db.commit()
        async with AsyncSessionLocal() as db:
            st = await student_service.get_by_user(db, (await db.get(Student, w.student_id)).user_id)
            blob = json.dumps(await memory_service.build_profile(db, st), ensure_ascii=False).lower()
        assert "sevinch" not in blob and "aliyeva" not in blob, "ism AI kontekstiga tushdi"
        assert "backend loyihalar" in blob and "robototexnika" in blob, "mazmun yo'qolmasin"

        sent: list = []

        class _Rev:
            async def review_cv(self, *, cv_context, job_context=None, language="uz"):
                from app.ai_pipeline.schemas import CVReviewResult

                sent.append(json.dumps(cv_context, ensure_ascii=False).lower())
                return CVReviewResult(summary="ok")

        monkeypatch.setattr(career_service, "get_ai_provider", lambda: _Rev())
        async with AsyncSessionLocal() as db:
            user = await db.get(User, (await db.get(Student, w.student_id)).user_id)
            await career_service.cv_review(db, user)
        assert sent and "sevinch" not in sent[0] and "aliyeva" not in sent[0], "CV tahlilida ism ketdi"
    finally:
        if w is not None:
            await _unenrich(w.student_id)
        await _m16()._purge(tag)


async def test_interview_with_a_job_is_not_remembered(monkeypatch) -> None:
    """Review: vakansiyali sinov suhbati (web `?job=`) xulosaga tushardi."""
    from app.services import assistant_service, memory_service

    queued: list = []
    monkeypatch.setattr(memory_service, "enqueue_update", lambda sid: queued.append(sid))
    monkeypatch.setattr(assistant_service, "get_ai_provider", lambda: _Chat("savol"))
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _m16()._world(tag)
        async with AsyncSessionLocal() as db:
            user = await db.get(User, (await db.get(Student, w.student_id)).user_id)
        for i in range(3):
            async with AsyncSessionLocal() as db:
                await assistant_service.chat(user, _turns(1), "interview", db=db, job_id=w.job_id)
                await db.commit()
        assert queued == []
        async with AsyncSessionLocal() as db:
            assert await db.get(StudentMemory, w.student_id) is None
    finally:
        await _m16()._purge(tag)


async def test_window_is_short_only_while_summary_is_fresh(monkeypatch) -> None:
    """Xulosa ortda qolsa (yangilanish kechikdi yoki yiqildi) oyna yana 16 —
    aks holda xabar xulosadan ham, oynadan ham tushib qolardi."""
    from app.services import assistant_service, memory_service

    rec = _Chat("javob")
    monkeypatch.setattr(assistant_service, "get_ai_provider", lambda: rec)
    monkeypatch.setattr(memory_service, "enqueue_update", lambda sid: None)
    tag = uuid.uuid4().hex[:8]
    try:
        sid, uid = await _student(tag)
        behind = [{"role": r, "content": f"{r}{i}"} for i in range(3) for r in ("user", "assistant")]
        await _memory(sid, summary={"goals": ["Backend"]}, buffer=behind, summarized=True)
        async with AsyncSessionLocal() as db:
            user = await db.get(User, uid)
            await assistant_service.chat(user, _turns(21), "career", db=db)
            await db.commit()
        assert len(rec.calls[-1]["messages"]) == 16
    finally:
        await _purge(tag)

