"""Botda ro'yxatdan o'tish anketasi (migratsiya 0022) va AI yordamchi chegarasi.

    docker compose run --rm api pytest -q tests/test_m41.py

Egasi oqimi: ism -> familiya -> sana -> talaba ID -> telefon -> jins -> hudud
-> yo'nalish -> ishlaysizmi? -> (tarmoqlar) -> tasdiq. Har javob bazada;
tasdiq "yo'q" bo'lsa bandlik savolidan qaytadan; menyu faqat tasdiqlanganga.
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
os.environ["ENVIRONMENT"] = "staging"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

from _helpers import program_id  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.placement import EmploymentRequest, EmploymentSurvey  # noqa: E402
from app.models.registry import StudentRegistryEntry  # noqa: E402
from app.models.student import Student  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services import registration_service as rs  # noqa: E402

_SHEET = "test_m41"


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core.database import engine

    await engine.dispose()


async def _client():
    import httpx

    from main import app

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1")


def _h(tg: int) -> dict:
    return {"Authorization": f"Bearer {settings.TELEGRAM_BOT_TOKEN}", "X-Telegram-Id": str(tg)}


def _ids() -> tuple[int, str]:
    return 5_400_000 + uuid.uuid4().int % 100_000, f"RF{uuid.uuid4().hex[:6].upper()}1"


async def _purge(tg: int) -> None:
    async with AsyncSessionLocal() as db:
        sub = "SELECT id FROM students WHERE user_id IN (SELECT id FROM users WHERE telegram_id = :t)"
        for q in (
            f"DELETE FROM status_events WHERE entity_id IN (SELECT id FROM employment_requests WHERE student_id IN ({sub}))",
            f"DELETE FROM employment_requests WHERE student_id IN ({sub})",
            f"DELETE FROM employment_surveys WHERE student_id IN ({sub})",
            f"DELETE FROM student_documents WHERE student_id IN ({sub})",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE telegram_id = :t)",
            "DELETE FROM students WHERE user_id IN (SELECT id FROM users WHERE telegram_id = :t)",
            "DELETE FROM audit_log WHERE target_id IN (SELECT id::text FROM users WHERE telegram_id = :t)",
            "DELETE FROM users WHERE telegram_id = :t",
        ):
            await db.execute(text(q), {"t": tg})
        await db.execute(text("DELETE FROM student_registry WHERE source_sheet = :x"), {"x": _SHEET})
        await db.commit()


async def _profile(c, tg: int, sid: str, *, first="Aziz", last="Karimov", born="15.03.2004", course="2") -> dict:
    """Profil qismini bot kabi qadamma-qadam to'ldiradi."""
    r = await c.post("/auth/bot/register", headers=_h(tg), json={"telegram_id": tg, "language": "UZ"})
    assert r.status_code in (200, 201), r.text
    async with AsyncSessionLocal() as db:
        pid = str(await program_id(db))
    st = None
    for step, value in (
        ("first_name", first), ("last_name", last), ("birth_date", born),
        ("student_id_number", sid), ("identity_confirm", True),
        ("phone", "90 123 45 67"), ("gender", "MALE"),
        ("region_id", None), ("program_id", pid), ("course", course),
    ):
        r = await c.patch("/registration/me", headers=_h(tg), json={"step": step, "value": value})
        assert r.status_code == 200, (step, r.text)
        st = r.json()
    return st


# ── Toza funksiyalar ─────────────────────────────────────────────────────

def test_next_step_follows_the_owner_flow() -> None:
    a: dict = {}
    order = []
    for k in rs.PROFILE_STEPS:
        order.append(rs.next_step(a))
        a[k] = "x"
    assert order == list(rs.PROFILE_STEPS)
    assert rs.next_step(a) == "employment"

    emp = {**a, "employment": "EMPLOYED"}
    seen = []
    while (s := rs.next_step(emp)) is not None:
        seen.append(s)
        emp[s] = True
    assert seen == ["company", "position", "employment_proof", "suggestion", "confirm"]

    help_ = {**a, "employment": "UNEMPLOYED"}
    assert rs.next_step(help_) == "wants_help"
    help_["wants_help"] = True
    seen = []
    while (s := rs.next_step(help_)) is not None:
        seen.append(s)
        help_[s] = True
    assert seen == ["share_with_employers", "cv", "certificates", "suggestion", "confirm"]

    # O'zi uchun ishlaydigan — ish joyi tarmog'i; "boshqa" — avval izoh.
    self_emp = {**a, "employment": "SELF_EMPLOYED"}
    assert rs.next_step(self_emp) == "company"
    other = {**a, "employment": "OTHER"}
    assert rs.next_step(other) == "other_note"
    other["other_note"] = "Harbiy xizmat"
    assert rs.next_step(other) == "wants_help"
    assert rs.next_step({**a, "employment": "STUDYING"}) == "wants_help"

    # Yordam istamaydi — taklif va TAMOM (tasdiq so'ralmaydi).
    no = {**a, "employment": "UNEMPLOYED", "wants_help": False}
    assert rs.next_step(no) == "suggestion"
    no["suggestion"] = None   # o'tkazib yuborilgan ham javob
    assert rs.next_step(no) is None


def test_birth_date_and_phone_normalisation() -> None:
    today = date(2026, 9, 24)
    assert rs.parse_birth_date("15.03.2004", today=today) == date(2004, 3, 15)
    assert rs.parse_birth_date("5/3/2004", today=today) == date(2004, 3, 5)
    assert rs.parse_birth_date("2004-03-15", today=today) == date(2004, 3, 15)
    assert rs.parse_birth_date("31.02.2004", today=today) is None
    assert rs.parse_birth_date("15.03.2020", today=today) is None, "6 yoshli talaba"
    assert rs.parse_birth_date("Aziz", today=today) is None
    assert rs.normalize_phone("90 123 45 67") == "+998901234567"
    assert rs.normalize_phone("+998 (90) 123-45-67") == "+998901234567"
    assert rs.normalize_phone("12345") is None


def test_assistant_prompts_carry_scope_rules() -> None:
    """Jonli sinovda model kod tuzatdi va qaysi model ekanini aytdi — chegara
    ikkala rejimda ham, vakansiyaga moslangan suhbatda ham bo'lishi SHART."""
    from app.ai_pipeline.prompts.assistant import (
        CAREER_SYSTEM,
        INTERVIEW_SYSTEM,
        SCOPE_RULES,
        interview_system,
    )

    for prompt in (
        CAREER_SYSTEM, INTERVIEW_SYSTEM,
        interview_system(job_title="Muhandis", requirements=["CAD"], program=None),
    ):
        assert SCOPE_RULES in prompt
    assert "kod yozish" in SCOPE_RULES and "qaysi model" in SCOPE_RULES


def test_language_certificate_result_is_validated() -> None:
    from types import SimpleNamespace

    from app.workers.verification_tasks import language_result

    topik = SimpleNamespace(cefr_level="b2", language_code="KO", certificate_type="TOPIK", score_or_grade="Level 4")
    assert language_result(topik) == ("B2", "ko")
    # Model CEFR bermasa — eski yo'l (IELTS balidan), til kodi so'z bo'lsa None.
    ielts = SimpleNamespace(cefr_level=None, language_code="English", certificate_type="IELTS", score_or_grade="7.0")
    assert language_result(ielts) == ("C1", None)


def test_foreign_language_level_does_not_satisfy_english_requirement() -> None:
    """Koreys B2 `language_level` ga (vakansiyadagi ingliz talabi) YOZILMAYDI,
    lekin tillar ro'yxatiga tasdiqlangan bo'lib tushadi."""
    from app.models.enums import CEFRLevel
    from app.workers.verification_tasks import _apply_side_effects, _Outcome

    st = Student(first_name="A", last_name="B")
    st.skills, st.languages = [], []
    doc_id = uuid.uuid4()
    _apply_side_effects(st, _Outcome(status=None, reason=None, extracted={}, cefr="B2", language_code="ko"),
                        document_id=doc_id)
    assert st.language_level is None
    assert [(x.language_code, x.level, x.is_verified) for x in st.languages] == [("ko", CEFRLevel.B2, True)]
    _apply_side_effects(st, _Outcome(status=None, reason=None, extracted={}, cefr="C1", language_code="en"),
                        document_id=doc_id)
    assert st.language_level == CEFRLevel.C1


# ── To'liq oqim (API orqali, bot kabi) ───────────────────────────────────

async def test_employed_branch_saves_each_step_and_finishes_with_a_survey() -> None:
    tg, sid = _ids()
    try:
        async with await _client() as c:
            st = await _profile(c, tg, sid)
            assert st["step"] == "employment" and not st["completed"]
            # Qolib ketdi -> qaytdi: server shu joydan davom ettiradi.
            again = (await c.get("/registration/me", headers=_h(tg))).json()
            assert again["step"] == "employment"
            assert again["answers"]["phone"] == "+998901234567"
            for step, value in (
                ("employment", "EMPLOYED"), ("company", "Uzauto Motors"),
                ("position", "Muhandis"), ("employment_proof", "done"),
                ("suggestion", "Amaliyot ko'proq bo'lsin"),
            ):
                r = await c.patch("/registration/me", headers=_h(tg), json={"step": step, "value": value})
                assert r.status_code == 200, (step, r.text)
            assert r.json()["step"] == "confirm"
            done = (await c.patch("/registration/me", headers=_h(tg),
                                  json={"step": "confirm", "value": True})).json()
            assert done["completed"] and done["step"] is None
        async with AsyncSessionLocal() as db:
            student = (await db.execute(select(Student).where(Student.student_id_number == sid))).scalar_one()
            assert student.birth_date == date(2004, 3, 15) and student.gender.value == "MALE"
            assert student.current_gpa is None, "GPA so'ralmaydi (egasi qarori)"
            survey = (await db.execute(
                select(EmploymentSurvey).where(EmploymentSurvey.student_id == student.id)
            )).scalar_one()
            assert (survey.status.value, survey.company_name, survey.position) == (
                "EMPLOYED", "Uzauto Motors", "Muhandis")
            assert survey.answers["suggestion"] == "Amaliyot ko'proq bo'lsin"
            assert not (await db.execute(
                select(EmploymentRequest).where(EmploymentRequest.student_id == student.id)
            )).scalars().all(), "ishlayotganga yordam arizasi ochilmaydi"
    finally:
        await _purge(tg)


async def test_confirm_no_restarts_from_first_name_and_keeps_the_rest() -> None:
    """Qaror LL (2026-10-15): yakuniy tasdiqda "Yo'q" — ismdan boshlanadi (shaxsiy ma'lumot
    to'g'rimi?). Telefon, jins, hudud, yo'nalish, kurs javoblari saqlanadi."""
    tg, sid = _ids()
    try:
        async with await _client() as c:
            await _profile(c, tg, sid)
            for step, value in (
                ("employment", "UNEMPLOYED"), ("wants_help", True),
                ("share_with_employers", True), ("cv", "done"), ("certificates", "done"),
                ("suggestion", None),
            ):
                r = await c.patch("/registration/me", headers=_h(tg), json={"step": step, "value": value})
                assert r.status_code == 200, (step, r.text)
            st = (await c.patch("/registration/me", headers=_h(tg),
                                json={"step": "confirm", "value": False})).json()
            assert st["step"] == "first_name" and not st["completed"]
            assert "wants_help" not in st["answers"] and "first_name" not in st["answers"]
            assert st["answers"]["phone"] and st["answers"]["course"] == "2"
    finally:
        await _purge(tg)


async def test_help_without_sharing_opens_a_request_but_keeps_student_off_lists() -> None:
    """Yordam so'radi, ulashishga "yo'q" dedi: xodim navbatiga ariza tushadi,
    lekin talaba nomzodlar ro'yxatiga qo'shilmaydi (egasi qarori)."""
    from fastapi import HTTPException

    from app.models.enums import DocStatus, DocType
    from app.models.document import StudentDocument

    tg, sid = _ids()
    try:
        async with await _client() as c:
            await _profile(c, tg, sid)
            for step, value in (("employment", "UNEMPLOYED"), ("wants_help", True),
                                ("share_with_employers", False)):
                assert (await c.patch("/registration/me", headers=_h(tg),
                                      json={"step": step, "value": value})).status_code == 200
            # Ikki sertifikat yuklangan — qadam javobi ularni o'zi oladi.
            async with AsyncSessionLocal() as db:
                student = (await db.execute(select(Student).where(Student.student_id_number == sid))).scalar_one()
                for i in range(2):
                    db.add(StudentDocument(student_id=student.id, doc_type=DocType.LANGUAGE_CERTIFICATE,
                                           file_path=f"t/{i}", file_hash=f"{i:064d}", status=DocStatus.PENDING))
                await db.commit()
            for step, value in (("cv", "done"), ("certificates", "done"), ("suggestion", None)):
                r = await c.patch("/registration/me", headers=_h(tg), json={"step": step, "value": value})
                assert r.status_code == 200, r.text
            assert len(r.json()["answers"]["certificates"]) == 2
            assert r.json()["answers"]["cv"] is None
            done = (await c.patch("/registration/me", headers=_h(tg),
                                  json={"step": "confirm", "value": True})).json()
            assert done["completed"]
        async with AsyncSessionLocal() as db:
            student = (await db.execute(select(Student).where(Student.student_id_number == sid))).scalar_one()
            assert student.share_with_employers is False
            req = (await db.execute(
                select(EmploymentRequest).where(EmploymentRequest.student_id == student.id)
            )).scalar_one()
            assert (req.type.value, req.status.value) == ("JOB", "SUBMITTED")
            survey = (await db.execute(
                select(EmploymentSurvey).where(EmploymentSurvey.student_id == student.id)
            )).scalar_one()
            assert survey.status.value == "SEEKING"

            from app.services import candidate_list_service

            # Test REESTRGA emas, ulashish rad etilganiga (409) tegishli. Busiz
            # natija DB holatiga bog'liq edi: reestr bo'sh bo'lsa 409, reestrga
            # biror qator import qilingan bo'lsa 403 (E2E sinovida ko'rindi).
            from datetime import UTC, datetime

            student.registry_matched_at = datetime.now(UTC)
            clist = type("L", (), {"status": None, "members": []})()
            with pytest.raises(HTTPException) as exc:
                await candidate_list_service.add_member(db, None, clist, student.id)
            assert exc.value.status_code == 409
    finally:
        await _purge(tg)


async def test_no_help_branch_finishes_without_confirmation() -> None:
    tg, sid = _ids()
    try:
        async with await _client() as c:
            await _profile(c, tg, sid)
            for step, value in (("employment", "UNEMPLOYED"), ("wants_help", False)):
                await c.patch("/registration/me", headers=_h(tg), json={"step": step, "value": value})
            done = (await c.patch("/registration/me", headers=_h(tg),
                                  json={"step": "suggestion", "value": "Kutubxona kechgacha ochiq bo'lsin"})).json()
            assert done["completed"], "yordam istamagan talabaga tasdiq so'ralmaydi"
        async with AsyncSessionLocal() as db:
            student = (await db.execute(select(Student).where(Student.student_id_number == sid))).scalar_one()
            survey = (await db.execute(
                select(EmploymentSurvey).where(EmploymentSurvey.student_id == student.id)
            )).scalar_one()
            assert survey.status.value == "NOT_SEEKING", "alohida guruh"
    finally:
        await _purge(tg)


async def test_invalid_answers_are_rejected_and_profile_is_locked_after_creation() -> None:
    tg, sid = _ids()
    tg2, _ = _ids()
    try:
        async with await _client() as c:
            await c.post("/auth/bot/register", headers=_h(tg), json={"telegram_id": tg, "language": "UZ"})
            bad = await c.patch("/registration/me", headers=_h(tg), json={"step": "first_name", "value": "Aziz1"})
            assert bad.status_code == 422
            jump = await c.patch("/registration/me", headers=_h(tg), json={"step": "program_id", "value": None})
            assert jump.status_code == 409, "navbatdan tashqari qadam qabul qilindi"
            await _profile(c, tg, sid)
            locked = await c.patch("/registration/me", headers=_h(tg), json={"step": "first_name", "value": "Ali"})
            assert locked.status_code == 409
            # Boshqa hisob shu ID bilan — band.
            await c.post("/auth/bot/register", headers=_h(tg2), json={"telegram_id": tg2, "language": "UZ"})
            for step, value in (("first_name", "Ali"), ("last_name", "Valiyev")):
                await c.patch("/registration/me", headers=_h(tg2), json={"step": step, "value": value})
            date_bad = await c.patch("/registration/me", headers=_h(tg2),
                                     json={"step": "birth_date", "value": "2004.15.03"})
            assert date_bad.status_code == 422
            await c.patch("/registration/me", headers=_h(tg2), json={"step": "birth_date", "value": "01.02.2003"})
            taken = await c.patch("/registration/me", headers=_h(tg2),
                                  json={"step": "student_id_number", "value": sid})
            assert taken.status_code == 409 and "boshqa hisob" in taken.json()["detail"]
    finally:
        await _purge(tg)
        await _purge(tg2)


async def test_registry_check_uses_name_and_birth_date_and_staff_can_verify() -> None:
    tg, sid = _ids()
    tg2, sid2 = _ids()
    try:
        async with AsyncSessionLocal() as db:
            for s in (sid, sid2):
                db.add(StudentRegistryEntry(
                    student_id_number=s, full_name="KARIMOV AZIZ VALI O'G'LI", birth_date=date(2004, 3, 15),
                    source_sheet=_SHEET, source_file="m41.xlsx", import_batch=uuid.uuid4(),
                ))
            await db.commit()
        async with await _client() as c:
            ok = await _profile(c, tg, sid)
            assert ok["registry"] == "ok" and ok["verified"]
            # Begona ID: ism mos emas -> tasdiqlanmaydi, menyu yopiq.
            bad = await _profile(c, tg2, sid2, first="Ali", last="Valiyev")
            assert bad["registry"] == "name_mismatch" and not bad["verified"]

        async with AsyncSessionLocal() as db:
            student = (await db.execute(select(Student).where(Student.student_id_number == sid2))).scalar_one()
            assert student.registry_matched_at is None
            officer = (await db.execute(
                select(User).where(User.role != "STUDENT").limit(1)
            )).scalar_one()
            await rs.staff_verify(db, student, actor=officer)
            await db.commit()
            assert student.registry_verified_by == officer.id
            outbox = (await db.execute(text(
                "SELECT template_key FROM notification_outbox WHERE recipient_user_id = :u"
            ), {"u": student.user_id})).scalars().all()
            assert "notify.registry_verified" in outbox
        async with await _client() as c:
            assert (await c.get("/registration/me", headers=_h(tg2))).json()["verified"]
    finally:
        await _purge(tg)
        await _purge(tg2)


async def test_menu_gate_blocks_unfinished_and_unverified_students() -> None:
    """Menyu middleware'i: anketa chala -> "avval yakunlang"; tugagan, lekin
    tasdiqlanmagan -> "tasdiqlang"; tasdiqlangan -> handler ishlaydi."""
    from app.bot.middlewares import gate

    calls, answers = [], []

    class _State:
        def __init__(self):
            self.d = {}

        async def get_data(self):
            return self.d

        async def update_data(self, **kw):
            self.d.update(kw)

    class _Msg:
        async def answer(self, text, **kw):
            answers.append(text)

    async def handler(event, data):
        calls.append(event)

    user = type("U", (), {"id": 1})()
    mw = gate.VerifiedOnly()
    for st, expect_call in (
        ({"completed": False, "verified": False}, False),
        ({"completed": True, "verified": False}, False),
        ({"completed": True, "verified": True}, True),
    ):
        async def fake(tg, _st=st):
            return _st
        gate.api.registration_status, orig = fake, gate.api.registration_status
        try:
            calls.clear()
            await mw(handler, _Msg(), {"event_from_user": user, "state": _State()})
        finally:
            gate.api.registration_status = orig
        assert bool(calls) is expect_call, st
    assert any("/start" in a for a in answers) and any(settings.REGISTRY_VERIFY_OFFICE in a for a in answers)


def test_every_button_handler_removes_its_buttons() -> None:
    """Egasi qoidasi: "har bir tugma kerakli o'rinda paydo bo'lsin va yo'q bo'lsin —
    qolib ketishi bu xatolik". Jonli sinovda telefon tugmasi, eski «O'tkazib
    yuborish», «Ha/Yo'q» va til tugmalari qolib ketgan edi.

    Manba darajasida: har `callback_query` handleri o'z tugmalarini yopadi.
    Ruxsat etilgan istisnolar — ATAYLAB qoladiganlar: vakansiyadagi
    «Tayyorgarlik» (qayta bosiladi) va rozilikdagi hujjat belgilash (tanlov).
    """
    import re

    keep = ("prep:", "cdoc:")
    closes = re.compile(r"close_buttons|edit_reply_markup|_callback_step|_finish_consent")
    handlers = Path(__file__).resolve().parent.parent / "app" / "bot" / "handlers"
    offenders = []
    for path in handlers.glob("*.py"):
        for block in re.split(r"\n(?=@router\.)", path.read_text()):
            if not block.startswith("@router.callback_query"):
                continue
            head = block.splitlines()[0]
            if not any(k in head for k in keep) and not closes.search(block):
                offenders.append(f"{path.name}: {head}")
    assert not offenders, f"tugmasi qolib ketadigan handlerlar: {offenders}"


async def test_admin_students_list_and_profile() -> None:
    """Admin «Talabalar» bo'limi: ro'yxatda yangi maydonlar, profilda reestr
    qatori (xodim solishtiradi), anketa taklifi va bandlik; talabaga yopiq."""
    from app.core.security import create_access_token

    tg, sid = _ids()
    try:
        async with AsyncSessionLocal() as db:
            db.add(StudentRegistryEntry(
                student_id_number=sid, full_name="BOSHQA ODAM", birth_date=date(2001, 1, 1),
                source_sheet=_SHEET, source_file="m41.xlsx", import_batch=uuid.uuid4(),
            ))
            officer = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
            await db.commit()
        oh = {"Authorization": f"Bearer {create_access_token(str(officer.id), officer.role.value)}"}
        async with await _client() as c:
            await _profile(c, tg, sid)
            for step, value in (("employment", "UNEMPLOYED"), ("wants_help", False),
                                ("suggestion", "Kutubxona kechgacha")):
                await c.patch("/registration/me", headers=_h(tg), json={"step": step, "value": value})
            rows = (await c.get("/admin/students?newest_first=true&registry_verified=false", headers=oh)).json()
            row = next(r for r in rows if r["student_id_number"] == sid)
            assert row["phone_number"] == "+998901234567" and row["employment_status"] == "NOT_SEEKING"
            assert row["created_at"] and not row["registry_verified"]

            prof = (await c.get(f"/admin/students/{row['student_id']}", headers=oh)).json()
            assert prof["registry"]["check"] == "name_mismatch"
            assert prof["registry"]["entries"][0]["full_name"] == "BOSHQA ODAM", "xodim solishtira olmaydi"
            assert prof["registration"]["suggestion"] == "Kutubxona kechgacha"
            assert prof["surveys"][0]["status"] == "NOT_SEEKING"
            assert prof["gender"] == "MALE" and prof["telegram_linked"] is True

            student_tok = {"Authorization": f"Bearer {create_access_token(str(prof['user_id']), 'STUDENT')}"}
            assert (await c.get(f"/admin/students/{row['student_id']}", headers=student_tok)).status_code == 403
    finally:
        await _purge(tg)


async def test_admin_student_bulk_actions() -> None:
    """Tanlanganlar ustida amallar: tasdiqlash, botga xabar, CSV eksport.
    Xabar faqat markaz xodimiga (rahbar — 403); Telegramsiz talaba sanaladi."""
    from app.core.security import create_access_token
    from app.models.enums import UserRole

    tg, sid = _ids()
    try:
        async with AsyncSessionLocal() as db:
            db.add(StudentRegistryEntry(   # reestr BO'SH bo'lmasin — aks holda hamma "tasdiqlangan"
                student_id_number="ZZ00000", full_name="X Y", source_sheet=_SHEET,
                source_file="m41.xlsx", import_batch=uuid.uuid4(),
            ))
            officer = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
            head = (await db.execute(select(User).where(User.role == UserRole.DEPARTMENT_HEAD).limit(1))).scalar_one()
            await db.commit()
        oh = {"Authorization": f"Bearer {create_access_token(str(officer.id), officer.role.value)}"}
        hh = {"Authorization": f"Bearer {create_access_token(str(head.id), head.role.value)}"}
        async with await _client() as c:
            await _profile(c, tg, sid)
            async with AsyncSessionLocal() as db:
                st = (await db.execute(select(Student).where(Student.student_id_number == sid))).scalar_one()
                seed = (await db.execute(select(Student.id).where(Student.student_id_number == "AUT2100101"))).scalar_one()
            ids = [str(st.id), str(seed)]

            r = await c.post("/admin/students/message", headers=oh, json={"student_ids": ids, "text": "Ertaga 10:00 da"})
            assert r.status_code == 200, r.text
            assert r.json()["queued"] == 1 and r.json()["no_telegram"] == ["AUT2100101"]
            assert (await c.post("/admin/students/message", headers=hh,
                                 json={"student_ids": ids, "text": "x"})).status_code == 403

            xl = await c.post("/admin/students/export.xlsx", headers=oh, json={"student_ids": [str(st.id)]})
            assert xl.status_code == 200
            import io

            from openpyxl import load_workbook
            cells = [v for row in load_workbook(io.BytesIO(xl.content)).active.iter_rows(values_only=True) for v in row]
            assert sid in cells and "+998901234567" in cells

            v = (await c.post("/admin/students/bulk-verify", headers=oh, json={"student_ids": [str(st.id)]})).json()
            assert v == {"verified": 1, "already": 0}
            assert (await c.get("/registration/me", headers=_h(tg))).json()["verified"]
        async with AsyncSessionLocal() as db:
            keys = (await db.execute(text(
                "SELECT template_key FROM notification_outbox WHERE recipient_user_id = :u"
            ), {"u": st.user_id})).scalars().all()
            assert {"notify.staff_message", "notify.registry_verified"} <= set(keys)
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM notification_outbox WHERE dedup_key LIKE 'staffmsg:%'"))
            await db.commit()
        await _purge(tg)



def test_academic_year_rolls_over_on_september_first() -> None:
    """Egasi misoli: 2025-yil bahorida 1-kurs -> 2026-yil bahorida 2-kurs.
    O'quv yili 1-sentabrda boshlanadi; 4-kursdan keyin — bitirgan (5)."""
    from app.core import academic as ac

    assert ac.academic_year(date(2025, 8, 31)) == 2024
    assert ac.academic_year(date(2025, 9, 1)) == 2025
    cohort = ac.cohort_from_course(1, date(2025, 4, 10))
    assert cohort == 2024
    assert ac.course_of(cohort, date(2025, 8, 31)) == 1
    assert ac.course_of(cohort, date(2025, 9, 1)) == 2
    assert ac.course_of(cohort, date(2026, 4, 10)) == 2
    assert ac.course_of(cohort, date(2028, 9, 1)) == ac.GRADUATED
    assert ac.graduation_year(cohort) == 2028


async def test_course_answer_is_stored_as_cohort_and_filters_by_current_course() -> None:
    from app.core import academic as ac
    from app.services import student_service

    tg, sid = _ids()
    tg2, sid2 = _ids()
    try:
        async with await _client() as c:
            st = await _profile(c, tg, sid, course="2")
            assert st["step"] == "employment"
            await _profile(c, tg2, sid2, course="GRADUATED")
        async with AsyncSessionLocal() as db:
            s1 = (await db.execute(select(Student).where(Student.student_id_number == sid))).scalar_one()
            s2 = (await db.execute(select(Student).where(Student.student_id_number == sid2))).scalar_one()
            assert s1.cohort_year == ac.academic_year() - 1 and s1.course_year == 2
            assert s1.graduation_year == s1.cohort_year + ac.PROGRAM_YEARS, "bitiruv yili kursdan"
            assert s2.course_year == ac.GRADUATED and s2.graduation_year is None
            # Keyingi o'quv yilida kurs O'ZI oshadi — hech kim yangilamaydi.
            next_year = date(ac.academic_year() + 1, 10, 1)
            assert ac.course_of(s1.cohort_year, next_year) == 3
            # SQL filtri ham joriy kursni ko'radi (hybrid expression).
            found = await student_service.staff_search(db, q=sid, course_year=2)
            assert [x.student_id_number for x in found] == [sid]
            assert not await student_service.staff_search(db, q=sid, course_year=3)
    finally:
        await _purge(tg)
        await _purge(tg2)



@pytest.mark.parametrize(
    ("steps", "status", "request_opened"),
    [
        ([("employment", "SELF_EMPLOYED"), ("company", "Frilanser"), ("position", "Veb-dasturlash"),
          ("employment_proof", "done"), ("suggestion", None), ("confirm", True)], "SELF_EMPLOYED", False),
        ([("employment", "STUDYING"), ("wants_help", True), ("share_with_employers", True), ("cv", "done"),
          ("certificates", "done"), ("suggestion", None), ("confirm", True)], "STUDYING", True),
        ([("employment", "OTHER"), ("other_note", "Harbiy xizmatda"), ("wants_help", False),
          ("suggestion", None)], "OTHER", False),
    ],
)
async def test_new_employment_answers_map_to_survey_status(steps, status, request_opened) -> None:
    """Egasi (2026-09-25): bandlik 5 javob — admin filtridagi har holat botdan keladi."""
    tg, sid = _ids()
    try:
        async with await _client() as c:
            await _profile(c, tg, sid)
            for step, value in steps:
                r = await c.patch("/registration/me", headers=_h(tg), json={"step": step, "value": value})
                assert r.status_code == 200, (step, r.text)
            assert r.json()["completed"]
        async with AsyncSessionLocal() as db:
            st = (await db.execute(select(Student).where(Student.student_id_number == sid))).scalar_one()
            survey = (await db.execute(
                select(EmploymentSurvey).where(EmploymentSurvey.student_id == st.id)
            )).scalar_one()
            assert survey.status.value == status
            reqs = (await db.execute(
                select(EmploymentRequest).where(EmploymentRequest.student_id == st.id)
            )).scalars().all()
            assert bool(reqs) is request_opened
            if status == "SELF_EMPLOYED":
                assert (survey.company_name, survey.position) == ("Frilanser", "Veb-dasturlash")
            if status == "OTHER":
                assert survey.answers["other_note"] == "Harbiy xizmatda"
    finally:
        await _purge(tg)


async def test_bot_waits_out_telegram_flood_limit(monkeypatch) -> None:
    """Yuk testi (1000 talaba bir vaqtda): Telegram 429 `retry after N` deydi.
    Bot shuncha kutib QAYTA yuboradi — aks holda keyingi savol yo'qolardi."""
    from aiogram.exceptions import TelegramRetryAfter

    from app.bot import bot_instance

    slept: list[float] = []

    async def fake_sleep(s: float) -> None:
        slept.append(s)

    monkeypatch.setattr(bot_instance.asyncio, "sleep", fake_sleep)
    calls = 0

    async def make_request(bot, method):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise TelegramRetryAfter(method, "Too Many Requests", retry_after=7)
        return "sent"

    assert await bot_instance.RetryTransient()(make_request, None, None) == "sent"
    assert (calls, slept) == (2, [7])

    async def always_flooded(bot, method):
        raise TelegramRetryAfter(method, "Too Many Requests", retry_after=1)

    with pytest.raises(TelegramRetryAfter):  # cheksiz kutmaydi — 3 urinish
        await bot_instance.RetryTransient()(always_flooded, None, None)


async def test_stale_button_is_answered_and_removed() -> None:
    """Jonli sinov: kechagi «O'zbekcha» bosilsa hech kim javob bermasdi — soat
    aylanib, tugma qolib ketardi. Oxirgi router har qanday egasiz tugmani yopadi."""
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    from _helpers import dispatcher
    from app.bot import bot_instance

    assert dispatcher().sub_routers[-1] is bot_instance.stale   # oxirida bo'lmasa hammani yutadi
    calls: list = []

    class _Msg:
        text = "Tilni tanlang"
        reply_markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="O'zbekcha", callback_data="reg:lang:UZ")]])

        async def edit_reply_markup(self, reply_markup=None):
            calls.append(("markup", reply_markup))

    class _Cb:
        data = "reg:lang:UZ"
        message = _Msg()

        async def answer(self, text=None, show_alert=False):
            calls.append(("answer", show_alert))

    class _State:
        async def get_data(self):
            return {}

    await bot_instance.stale_button(_Cb(), _State())
    assert calls == [("answer", True), ("markup", None)]


def test_confirm_summary_shows_every_answer() -> None:
    """Jonli sinov: ariza ko'rinishida hudud, yo'nalish, kurs, jins va "yordam
    kerakmi" yo'q edi — talaba nima yuborayotganini to'liq ko'rmasdi."""
    from app.bot.handlers.registration import _summary

    a = {
        "first_name": "Sinov", "last_name": "Talaba", "birth_date": "2004-03-15", "student_id_number": "DEMO1",
        "phone": "+998901112233", "gender": "MALE", "region_id": "r1", "program_id": "p1", "course": "3",
        "employment": "UNEMPLOYED", "wants_help": False, "suggestion": None,
    }
    text = _summary(a, "UZ", {"r1": "Samarqand viloyati", "p1": "Kompyuter injiniringi"})
    for part in ("Erkak", "Samarqand viloyati", "Kompyuter injiniringi", "3-kurs", "yordam kerak emas"):
        assert part in text, part


async def test_student_profile_carries_computed_course() -> None:
    """Jonli sinov: talaba saytidagi profilda kurs yo'q, bitiruv yili esa
    izohsiz "· 2028" edi. Kurs hisoblanadi (0023) va profilda qaytadi."""
    from app.core import academic

    tg, sid = _ids()
    try:
        async with await _client() as c:
            await _profile(c, tg, sid, course="3")
            me = (await c.get("/students/me", headers=_h(tg))).json()
        assert me["course_year"] == 3
        assert me["graduation_year"] == academic.graduation_year(academic.cohort_from_course(3))
    finally:
        await _purge(tg)


def test_student_texts_are_polite_and_translated() -> None:
    """Egasi (2026-09-25): talabaga murojaat samimiy va rasmiy bo'lsin.

    Ikki qo'riqchi: (1) talaba ko'radigan matnlarda KATTA HARF bilan
    "baqirish" yo'q ("BERA OLMAYSIZ", "SIZ boshladingizmi"); (2) bot
    handlerlarida qotirilgan matn yo'q — hammasi `tr()` orqali, aks holda
    ruscha tanlagan talaba ham o'zbekcha quruq buyruq olardi."""
    import json
    import re

    root = Path(__file__).resolve().parent.parent
    # Fayl formatlari va o'lchov birligi ham qisqartma — baqirish emas.
    acronyms = {"TTPU", "IELTS", "TOPIK", "TORFL", "PDF", "GPA", "CEFR", "YYYY", "ГГГГ", "ММ", "ДД", "ИИ",
                "PNG", "JPEG", "МБ",
                "STIR", "ИНН"}   # soliq raqami (qaror LO) — rasmiy qisqartma
    # lotin 3+ ("SIZ"), kirill 2+ ("ВЫ") — qisqaroq lotin so'zlar (AI, ID, CV) atama
    shout = re.compile(r"\b(?:[A-Z]{3,}|[А-ЯЁ]{2,})\b")
    loud = []
    for lang in ("uz", "ru", "en"):
        for key, value in json.loads((root / "app" / "locales" / f"{lang}.json").read_text()).items():
            if key.startswith(("employer.", "channel.")):   # talabaga emas
                continue
            loud += [f"{lang}:{key}:{w}" for w in shout.findall(value) if w not in acronyms]
    assert not loud, loud

    literal = re.compile(r"""\.answer\(\s*f?["'][A-Za-zА-Яа-яЁё]""")
    allowed = ("Til / Язык / Language:",)   # til tanlovi — uch tilda ataylab
    hard = [
        f"{p.name}:{n}"
        for p in (root / "app" / "bot" / "handlers").glob("*.py")
        for n, line in enumerate(p.read_text().splitlines(), 1)
        if literal.search(line) and not any(a in line for a in allowed)
    ]
    assert not hard, hard


async def test_document_result_is_queued_and_shown_in_student_language() -> None:
    """Jonli sinov (2026-09-26): hujjat natijasi to'g'ridan-to'g'ri Telegramga
    ketardi — Telegram javob bermasa yo'qolardi va saytdagi bildirishnomalarda
    ko'rinmasdi. Endi navbatga, hujjat bilan bir tranzaksiyada yoziladi."""
    from app.core import notifications
    from app.models.document import StudentDocument
    from app.models.enums import DocStatus, DocType, UserLanguage
    from app.models.event import NotificationOutbox
    from app.services import outbox_service

    tg, sid = _ids()
    try:
        async with await _client() as c:
            await _profile(c, tg, sid)
        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User).where(User.telegram_id == tg))).scalar_one()
            st = (await db.execute(select(Student).where(Student.user_id == user.id))).scalar_one()
            doc = StudentDocument(
                student_id=st.id, doc_type=DocType.LANGUAGE_CERTIFICATE, file_path="t/x.pdf",
                file_hash=uuid.uuid4().hex, status=DocStatus.REJECTED, review_notes="Soxta belgilari bor",
            )
            db.add(doc)
            await db.flush()
            await notifications.notify_document_result(db, user, doc)
            await notifications.notify_document_result(db, user, doc)   # takror — bitta xabar
            await db.commit()
            rows = (await db.execute(
                select(NotificationOutbox).where(NotificationOutbox.recipient_user_id == user.id)
            )).scalars().all()
        assert [r.template_key for r in rows] == ["notify.doc_rejected"]
        text_uz = outbox_service.render(rows[0].template_key, UserLanguage.UZ, rows[0].payload)
        text_ru = outbox_service.render(rows[0].template_key, UserLanguage.RU, rows[0].payload)
        assert "til sertifikati" in text_uz and "Soxta belgilari bor" in text_uz
        assert "языковой сертификат" in text_ru
    finally:
        await _purge(tg)
