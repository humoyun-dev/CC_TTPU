"""M62 — botda ism urg'usi va shaxsiy ma'lumot tasdig'i (qaror LL).

    docker compose exec -T api python -m pytest -q tests/test_m62.py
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
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sqlalchemy import select, text  # noqa: E402

from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.registry import StudentRegistryEntry  # noqa: E402
from app.models.student import Student  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services import registration_service as rs  # noqa: E402
from test_m41 import _SHEET, _client, _dispose, _h, _ids, _profile, _purge  # noqa: E402,F401

IDENTITY = ("first_name", "last_name", "birth_date", "student_id_number")


async def _patch(c, tg: int, step: str, value) -> dict:
    r = await c.patch("/registration/me", headers=_h(tg), json={"step": step, "value": value})
    assert r.status_code == 200, (step, r.status_code, r.text)
    return r.json()


async def _identity(c, tg: int, sid: str, *, first="Aziz", last="Karimov", born="15.03.2004") -> dict:
    r = await c.post("/auth/bot/register", headers=_h(tg), json={"telegram_id": tg, "language": "UZ"})
    assert r.status_code in (200, 201), r.text
    st = None
    for step, value in (("first_name", first), ("last_name", last), ("birth_date", born), ("student_id_number", sid)):
        st = await _patch(c, tg, step, value)
    return st


# ── 1. Server: yangi qadam ────────────────────────────────────────────────

def test_identity_confirm_comes_right_after_student_id() -> None:
    steps = rs.PROFILE_STEPS
    assert steps.index("identity_confirm") == steps.index("student_id_number") + 1
    assert steps.index("identity_confirm") < steps.index("phone")
    assert "identity_confirm" in rs.ALL_STEPS
    answered = dict.fromkeys(IDENTITY, "x")
    assert rs.next_step(answered) == "identity_confirm"


async def test_identity_no_clears_the_block_and_restarts_from_first_name() -> None:
    tg, sid = _ids()
    try:
        async with await _client() as c:
            st = await _identity(c, tg, sid, first="Aziz Karimov", last="Karimov")   # xato: ismga familiya ham yozilgan
            assert st["step"] == "identity_confirm"
            early = await c.patch("/registration/me", headers=_h(tg), json={"step": "phone", "value": "901234567"})
            assert early.status_code == 409, "tasdiqsiz telefonga o'tib bo'lmaydi"
            st = await _patch(c, tg, "identity_confirm", False)
            assert st["step"] == "first_name" and not st["completed"]
            assert not set(IDENTITY) & set(st["answers"]) and "registry_check" not in st["answers"]
            st = None
            for step, value in (("first_name", "Aziz"), ("last_name", "Karimov"),
                                ("birth_date", "15.03.2004"), ("student_id_number", sid)):
                st = await _patch(c, tg, step, value)
            assert st["step"] == "identity_confirm", "qayta kiritgach yana tasdiq so'raladi"
            st = await _patch(c, tg, "identity_confirm", True)
            assert st["step"] == "phone"
    finally:
        await _purge(tg)


async def test_identity_confirm_must_be_yes_or_no() -> None:
    tg, sid = _ids()
    try:
        async with await _client() as c:
            await _identity(c, tg, sid)
            r = await c.patch("/registration/me", headers=_h(tg), json={"step": "identity_confirm", "value": "ha"})
            assert r.status_code == 422
    finally:
        await _purge(tg)


# ── 2. Yakuniy tasdiq: profil yaratilgach ismdan qayta ────────────────────

async def _register_registry(sid: str, name: str, born=None) -> None:

    async with AsyncSessionLocal() as db:
        db.add(StudentRegistryEntry(
            student_id_number=rs.registry_service.normalize_id(sid), full_name=name, birth_date=born,
            source_sheet=_SHEET, source_file="test_m62.xlsx", import_batch=uuid.uuid4()))
        await db.commit()


async def _to_final_confirm(c, tg: int) -> None:
    for step, value in (("employment", "UNEMPLOYED"), ("wants_help", True), ("share_with_employers", True),
                        ("cv", "done"), ("certificates", "done"), ("suggestion", None)):
        await _patch(c, tg, step, value)


async def test_final_no_updates_identity_on_the_existing_profile_and_reverifies() -> None:
    tg, sid = _ids()
    _, sid2 = _ids()
    try:
        await _register_registry(sid, "KARIMOV AZIZ")
        async with await _client() as c:
            await _profile(c, tg, sid, first="Aziz Karimov", last="Karimov")   # ismga familiya ham yozilgan
            await _to_final_confirm(c, tg)
            st = await _patch(c, tg, "confirm", False)
            assert st["step"] == "first_name"
            # Profil qatori qayta kiritishgacha eskicha; tuzatish — qayta kiritishda
            for step, value in (("first_name", "Aziz"), ("last_name", "Karimov"),
                                ("birth_date", "15.03.2004"), ("student_id_number", sid2)):
                st = await _patch(c, tg, step, value)
            assert st["step"] == "identity_confirm"
            st = await _patch(c, tg, "identity_confirm", True)
            assert st["step"] == "employment", "telefon/kurs javoblari saqlangan, bandlikka o'tadi"
        async with AsyncSessionLocal() as db:
            u = (await db.execute(select(User).where(User.telegram_id == tg))).scalar_one()
            s = (await db.execute(select(Student).where(Student.user_id == u.id))).scalar_one()
            assert (s.first_name, s.last_name, s.student_id_number) == ("Aziz", "Karimov", sid2)
            assert s.registry_matched_at is None, "ID o'zgardi va yangi ID reestrda yo'q — tasdiq olinadi"
            assert (u.username or "").lower() == sid2.lower(), "web login ID'ga ergashadi"
    finally:
        await _purge(tg)


async def test_final_no_with_same_values_keeps_verification() -> None:
    tg, sid = _ids()
    try:
        await _register_registry(sid, "KARIMOV AZIZ")
        async with await _client() as c:
            await _profile(c, tg, sid)
            await _to_final_confirm(c, tg)
            await _patch(c, tg, "confirm", False)
            for step, value in (("first_name", "Aziz"), ("last_name", "Karimov"),
                                ("birth_date", "15.03.2004"), ("student_id_number", sid)):
                await _patch(c, tg, step, value)
            await _patch(c, tg, "identity_confirm", True)
        async with AsyncSessionLocal() as db:
            s = (await db.execute(select(Student).join(User, User.id == Student.user_id)
                                  .where(User.telegram_id == tg))).scalar_one()
            assert s.registry_matched_at is not None, "o'zgarmagan ma'lumot tasdiqni yo'qotmasin"
    finally:
        await _purge(tg)


async def test_other_students_id_cannot_be_taken_on_restart() -> None:
    tg, sid = _ids()
    tg2, sid2 = _ids()
    try:
        async with await _client() as c:
            await _profile(c, tg, sid)
            await _profile(c, tg2, sid2)
            await _to_final_confirm(c, tg)
            await _patch(c, tg, "confirm", False)
            for step, value in (("first_name", "Aziz"), ("last_name", "Karimov"), ("birth_date", "15.03.2004")):
                await _patch(c, tg, step, value)
            r = await c.patch("/registration/me", headers=_h(tg), json={"step": "student_id_number", "value": sid2})
            assert r.status_code == 409, "boshqa talabaning ID'si olinmaydi"
    finally:
        await _purge(tg)
        await _purge(tg2)


async def test_staff_fill_skips_the_identity_question() -> None:
    """Xodim ma'lumotni o'zi kiritadi — "to'g'rimi?" savoli unga berilmaydi."""
    tg, sid = _ids()
    try:
        async with await _client() as c:
            await c.post("/auth/bot/register", headers=_h(tg), json={"telegram_id": tg, "language": "UZ"})
        async with AsyncSessionLocal() as db:
            u = (await db.execute(select(User).where(User.telegram_id == tg))).scalar_one()
            staff = User(corporate_email=f"m62.{uuid.uuid4().hex[:6]}@turin.uz", email_verified=True,
                         role=__import__("app.models.enums", fromlist=["UserRole"]).UserRole.PLACEMENT_OFFICER)
            db.add(staff)
            await db.flush()
            for step, value in (("first_name", "Aziz"), ("last_name", "Karimov"),
                                ("birth_date", "15.03.2004"), ("student_id_number", sid)):
                st = await rs.save_answer(db, u, step, value, actor=staff)
            assert st["step"] == "phone" and st["answers"]["identity_confirm"] is True
            await db.rollback()
    finally:
        await _purge(tg)
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM users WHERE corporate_email LIKE 'm62.%'"))
            await db.commit()


# ── 3. Bot: matnlar va ko'rinish ──────────────────────────────────────────

def test_ask_texts_emphasise_what_is_asked_in_every_language() -> None:
    """Egasi (2026-10-15): ism so'ralgan joyda ko'pchilik familiyasini ham yozdi. Ism va familiya
    ALOHIDA va aniq; boshqa savollarda ham so'ralgan narsa qalin (katta harf emas — qoida KS)."""
    import json

    root = Path(__file__).resolve().parent.parent / "app" / "locales"
    must_say = {
        "uz": {"rf.ask.first_name": "familiyangizsiz", "rf.ask.last_name": "ismingizsiz"},
        "ru": {"rf.ask.first_name": "без фамилии", "rf.ask.last_name": "без имени"},
        "en": {"rf.ask.first_name": "without your last name", "rf.ask.last_name": "without your first name"},
    }
    plain_ok = {"rf.ask.confirm", "rf.ask.identity_confirm"}   # {summary} bilan; alohida tekshiriladi
    for lang in ("uz", "ru", "en"):
        d = json.loads((root / f"{lang}.json").read_text(encoding="utf-8"))
        asks = {k: v for k, v in d.items() if k.startswith("rf.ask.")}
        assert "rf.ask.identity_confirm" in asks, lang
        for key, value in asks.items():
            assert value.count("<b>") == value.count("</b>"), (lang, key, "teglar mos emas")
            if key not in plain_ok:
                assert "<b>" in value, (lang, key, "so'ralgan narsa qalin emas")
        for key, phrase in must_say[lang].items():
            assert "<b>" in asks[key] and phrase in asks[key], (lang, key)
        for key in ("rf.restart_identity", "rf.restart_app"):
            assert d[key].strip(), (lang, key)


def test_identity_summary_lists_the_four_fields_escaped() -> None:
    from app.bot.handlers.registration import _identity_summary

    a = {"first_name": "Sevinch <b>", "last_name": "Aliyeva", "birth_date": "2004-05-17",
         "student_id_number": "BA16008"}
    for lang, labels in (("UZ", ("Ism", "Familiya", "17.05.2004", "BA16008")),
                         ("RU", ("Имя", "Фамилия", "17.05.2004", "BA16008")),
                         ("EN", ("First name", "Last name", "17.05.2004", "BA16008"))):
        out = _identity_summary(a, lang)
        for part in labels:
            assert part in out, (lang, part)
        assert "&lt;b&gt;" in out and "<b>" not in out, "HTML qochirilishi shart"


def test_identity_confirm_uses_yes_no_buttons_and_restart_notice() -> None:
    import inspect

    from app.bot.handlers import registration as h

    assert "identity_confirm" in h._YES_NO
    src = inspect.getsource(h._save)
    assert "identity_confirm" in src and "rf.restart_identity" in src
