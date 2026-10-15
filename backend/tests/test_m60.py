"""M60 — xodim reestrni shablon bilan yuklaydi (qaror LH).

    docker compose exec -T api python -m pytest -q tests/test_m60.py
"""
from __future__ import annotations

import io
import os
import sys
import uuid
from datetime import date, datetime
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.database import AsyncSessionLocal  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core import tokens
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


# ── 1. Moslash qoidasi ────────────────────────────────────────────────────

def test_match_rules() -> None:
    from app.models.registry import StudentRegistryEntry as E
    from app.services.registry_service import match

    e = E(student_id_number="U13045", full_name="ALIYEVA SEVINCH AKMAL QIZI", birth_date=date(2004, 5, 17))
    kw = {"first_name": "Sevinch", "last_name": "Aliyeva", "birth_date": date(2004, 5, 17)}
    assert match([e], **kw).reason == "ok"
    assert match([], **kw).reason == "not_found"
    assert match([e, e], **kw).reason == "ambiguous"
    assert match([e], **(kw | {"first_name": "Dilnoza"})).reason == "name_mismatch"
    assert match([e], **(kw | {"birth_date": None})).reason == "birth_date_mismatch"
    nodate = E(student_id_number="U13045", full_name="Aliyeva Sevinch", birth_date=None)
    assert match([nodate], **(kw | {"birth_date": None})).reason == "ok"


# ── 2. Shablon va o'qish ──────────────────────────────────────────────────

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
HEAD = ["Talaba ID *", "F.I.Sh. *", "Tug'ilgan sana", "Guruh", "Kurs", "Yo'nalish"]


def _xlsx(rows: list[list], header: list[str] | None = None) -> bytes:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(header or HEAD)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_template_round_trip_has_no_rows() -> None:
    from app.services import registry_import as ri

    for lang in ("uz", "ru", "en"):
        p = ri.parse(ri.build_template(lang))
        assert [e.code for e in p.errors] == ["no_rows"], lang


def test_headers_any_language_and_order() -> None:
    from app.services import registry_import as ri

    p = ri.parse(_xlsx([["1", "u13045", "Aliyeva Sevinch Akmal qizi"]],
                       header=["Курс", "ID студента", "  full name * "]))
    assert not p.errors, p.errors
    assert p.rows == [{"student_id_number": "U13045", "full_name": "Aliyeva Sevinch Akmal qizi",
                       "birth_date": None, "group_name": None, "course_year": 1, "program_hint": None}]


def test_cell_shapes_excel_actually_produces() -> None:
    from app.services import registry_import as ri

    p = ri.parse(_xlsx([
        ["BA16008", "Xo'jayev  Bobur", datetime(2003, 1, 9), "IT1-22", 2.0, "Computer engineering"],
        [None, None, None, None, None, None],                       # o'rtadagi bo'sh qator
        ["U14088", "Karimova Dilnoza", "17.05.2004", None, "3", None],
        ["ADN17002", "Rahimov Jasur", "2002-11-30", "AD-22", None, None],
        [None, None, None, None, None, None],                       # oxirgi bo'sh qator
    ]))
    assert not p.errors, p.errors
    assert [(r["student_id_number"], r["birth_date"], r["course_year"]) for r in p.rows] == [
        ("BA16008", date(2003, 1, 9), 2), ("U14088", date(2004, 5, 17), 3), ("ADN17002", date(2002, 11, 30), None)]
    assert p.rows[0]["full_name"] == "Xo'jayev Bobur" and p.rows[0]["group_name"] == "IT1-22"


def test_row_errors_are_numbered() -> None:
    from app.services import registry_import as ri

    p = ri.parse(_xlsx([
        ["U13045", "Aliyeva Sevinch", "31.02.2004", None, 7, None],   # 2: sana, kurs
        ["Ali Valiyev", "Valiyev Ali", None, None, None, None],        # 3: ID shakli
        ["U13046", None, None, None, None, None],                      # 4: ism yo'q
        ["U13047", "x" * 201, None, "G" * 51, None, None],             # 5: uzun
        ["U13048", "Test Talaba", "01.01.1940", None, None, None],     # 6: sana oralig'idan tashqari
    ]))
    assert {(e.row, e.column, e.code) for e in p.errors} == {
        (2, "birth_date", "bad_date"), (2, "course_year", "bad_course"),
        (3, "student_id_number", "bad_id"), (4, "full_name", "required"),
        (5, "full_name", "too_long"), (5, "group_name", "too_long"), (6, "birth_date", "bad_date")}
    assert p.rows == []


def test_file_level_errors(monkeypatch) -> None:
    from app.services import registry_import as ri

    assert [e.code for e in ri.parse(b"ID,Ism\nU13045,Ali\n").errors] == ["not_xlsx"]
    p = ri.parse(_xlsx([["U13045"]], header=["Talaba ID"]))
    # Qaror LK: ism va familiya ustuni kerak (eski bitta F.I.Sh. ustuni ham qabul qilinadi)
    assert {(e.code, e.column) for e in p.errors} == {
        ("missing_column", "first_name"), ("missing_column", "last_name")}
    monkeypatch.setattr(ri, "MAX_ROWS", 3)
    many = [[f"U{100000 + i}", "Aliyev Vali"] for i in range(4)]
    assert [e.code for e in ri.parse(_xlsx(many, header=["Talaba ID", "F.I.Sh."])).errors] == ["too_many_rows"]


def test_exact_duplicates_collapse_but_namesakes_stay() -> None:
    from app.services import registry_import as ri

    p = ri.parse(_xlsx([
        ["U13045", "Aliyeva Sevinch", "17.05.2004"],
        ["u13045", "ALIYEVA  SEVINCH", "17.05.2004"],     # aynan takror (registr, bo'shliq)
        ["BMN18003", "Rahimov Jasur", None],
        ["BMN18003", "Toshmatov Eldor", None],            # bitta ID — ikki odam (qaror HU)
    ], header=["Talaba ID", "F.I.Sh.", "Tug'ilgan sana"]))
    assert not p.errors and p.collapsed == 1
    assert [r["student_id_number"] for r in p.rows] == ["U13045", "BMN18003", "BMN18003"]


# ── 3. Ko'rib chiqish va yozish ───────────────────────────────────────────

@pytest.fixture
async def registry_guard():
    """Reestr UMUMIY jadval: testlar uni to'liq almashtiradi — keyin aslini tiklaymiz.

    Dev bazada haqiqiy reestr bo'lishi mumkin; tiklanmasa ishlab chiquvchi
    keyingi safar hammani "tasdiqlanmagan" ko'rardi.
    """
    async with AsyncSessionLocal() as db:
        active = list((await db.execute(text("SELECT id FROM student_registry WHERE is_active"))).scalars())
    yield
    async with AsyncSessionLocal() as db:
        await db.execute(text("DELETE FROM student_registry WHERE source_file LIKE 'm60-%'"))
        await db.execute(text("UPDATE student_registry SET is_active = true WHERE id = ANY(:ids)"),
                         {"ids": active})
        await db.commit()


async def _staff(tag: str, role):
    from app.models.user import User

    async with AsyncSessionLocal() as db:
        u = User(corporate_email=f"m60.{tag}.{role.value.lower()}@turin.uz", email_verified=True,
                 role=role, full_name=f"Xodim {tag}")
        db.add(u)
        await db.commit()
        return u.id


async def _student(tag: str, n: int, *, sid: str, first: str, last: str, birth: date | None):
    from app.models.enums import EmploymentStatus
    from app.models.user import User
    from app.schemas.student import StudentOnboarding
    from app.services import student_service
    from tests._helpers import program_id

    async with AsyncSessionLocal() as db:
        u = User(corporate_email=f"m60.{tag}.{n}@turin.uz", email_verified=True,
                 telegram_id=uuid.uuid4().int % 10**12 + 10**12)
        db.add(u)
        await db.flush()
        st = await student_service.onboard(db, u, StudentOnboarding(
            student_id_number=sid, first_name=first, last_name=last, program_id=await program_id(db),
            birth_date=birth, employment_status=EmploymentStatus.SEEKING))
        await db.commit()
        return st.id


async def _verified(tag: str) -> set:
    async with AsyncSessionLocal() as db:
        return set((await db.execute(text(
            "SELECT id FROM students WHERE registry_matched_at IS NOT NULL AND student_id_number ILIKE :s"),
            {"s": f"%{tag}%"})).scalars())


async def _outbox(tag: str) -> list[tuple]:
    async with AsyncSessionLocal() as db:
        return list((await db.execute(text(
            "SELECT id, template_key FROM notification_outbox WHERE recipient_user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u)"), {"u": f"m60.{tag}%"})).all())


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        for q in (
            "DELETE FROM notification_outbox WHERE recipient_user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM audit_log WHERE actor_email LIKE :u OR target_id IN"
            " (SELECT id::text FROM students WHERE student_id_number ILIKE :s)"
            " OR (action = 'registry.import' AND meta->>'file' ILIKE :s)",
            "DELETE FROM employment_surveys WHERE student_id IN"
            " (SELECT id FROM students WHERE student_id_number ILIKE :s)",
            "DELETE FROM consent_records WHERE student_id IN"
            " (SELECT id FROM students WHERE student_id_number ILIKE :s)",
            "DELETE FROM students WHERE student_id_number ILIKE :s",
            "DELETE FROM users WHERE corporate_email LIKE :u",
        ):
            await db.execute(text(q), {"u": f"m60.{tag}%", "s": f"%{tag}%"})
        await db.commit()


async def test_preview_equals_import_and_only_new_verified_get_message(registry_guard) -> None:
    from app.models.enums import UserRole
    from app.models.user import User
    from app.services import registry_import as ri

    tag = uuid.uuid4().hex[:8]
    try:
        officer = await _staff(tag, UserRole.PLACEMENT_OFFICER)
        a = await _student(tag, 1, sid=f"M60{tag}1", first="Sevinch", last="Aliyeva", birth=date(2004, 5, 17))
        # Review Focus 5: talaba ID'ni boshqa yozilishda kiritgan
        b = await _student(tag, 2, sid=f"m60-{tag}-2", first="Jasur", last="Rahimov", birth=date(2003, 1, 9))
        await _student(tag, 3, sid=f"M60{tag}3", first="Dilnoza", last="Karimova", birth=date(2004, 2, 2))
        data = _xlsx([
            [f"M60{tag}1", "ALIYEVA SEVINCH AKMAL QIZI", "17.05.2004"],
            [f"M60{tag}2", "Rahimov Jasur", datetime(2003, 1, 9)],
            [f"M60{tag}9", "Begona Odam", None],
        ], header=["Talaba ID", "F.I.Sh.", "Tug'ilgan sana"])
        parsed = ri.parse(data)
        async with AsyncSessionLocal() as db:
            report = await ri.preview(db, parsed, data, "uz")
        assert report["errors"] == [] and report["rows"] == 3 and report["new_ids"] == 3
        assert {s["student_id"] for s in report["will_verify"]} >= {str(a), str(b)}
        assert report["warnings"]["without_birth_date"] == 1
        before = {r[0] for r in await _outbox(tag)}

        async with AsyncSessionLocal() as db:
            await ri.lock(db)
            actor = await db.get(User, officer)
            rows = [r | {"source_sheet": parsed.sheet} for r in parsed.rows]
            result = await ri.replace_snapshot(db, rows, source_file=f"m60-{tag}.xlsx", actor=actor)
            await db.commit()
        assert result["inserted"] == 3
        assert result["verified"] == len(report["will_verify"]), "ko'rib chiqish importga TENG"
        assert await _verified(tag) == {a, b}
        new = [k for i, k in await _outbox(tag) if i not in before]
        assert new == ["notify.registry_verified"] * 2, "tasdiqlanmaganga xabar YO'Q"
    finally:
        await _purge(tag)


async def test_verified_student_missing_from_new_list_stays_verified(registry_guard) -> None:
    from app.services import registry_import as ri

    tag = uuid.uuid4().hex[:8]
    try:
        a = await _student(tag, 1, sid=f"M60{tag}1", first="Sevinch", last="Aliyeva", birth=None)
        with_a = _xlsx([[f"M60{tag}1", "Aliyeva Sevinch"], [f"M60{tag}2", "Rahimov Jasur"]],
                       header=["Talaba ID", "F.I.Sh."])
        without_a = _xlsx([[f"M60{tag}2", "Rahimov Jasur"]], header=["Talaba ID", "F.I.Sh."])
        for data in (with_a, without_a):
            parsed = ri.parse(data)
            async with AsyncSessionLocal() as db:
                await ri.replace_snapshot(db, [r | {"source_sheet": "R"} for r in parsed.rows],
                                          source_file=f"m60-{tag}.xlsx", actor=None)
                await db.commit()
        assert await _verified(tag) == {a}, "yangi ro'yxatda yo'q — tasdiq SAQLANADI"
        async with AsyncSessionLocal() as db:
            r_with = await ri.preview(db, ri.parse(with_a), with_a, "uz")
            r_without = await ri.preview(db, ri.parse(without_a), without_a, "uz")
        assert r_without["verified_missing"] - r_with["verified_missing"] == 1
        assert r_with["new_ids"] == 1 and r_with["deactivated"] == 0
        assert r_without["deactivated"] == 0 and r_without["new_ids"] == 0
    finally:
        await _purge(tag)


async def test_cli_writes_through_shared_path_without_blast(registry_guard) -> None:
    from scripts import import_registry

    tag = uuid.uuid4().hex[:8]
    try:
        a = await _student(tag, 1, sid=f"M60{tag}1", first="Sevinch", last="Aliyeva", birth=date(2004, 5, 17))
        await _student(tag, 2, sid=f"M60{tag}2", first="Jasur", last="Rahimov", birth=None)
        before = {r[0] for r in await _outbox(tag)}
        entry = {"student_id_number": f"M60{tag}1".upper(), "full_name": "Aliyeva Sevinch", "group_name": None,
                 "course_year": 2, "program_hint": None, "birth_date": date(2004, 5, 17),
                 "source_sheet": "ALL 2025-2026"}
        result = await import_registry.write([entry], f"m60-{tag}.xlsx")
        assert result["inserted"] == 1 and result["verified"] >= 1
        assert await _verified(tag) == {a}
        new = [k for i, k in await _outbox(tag) if i not in before]
        assert new == ["notify.registry_verified"], "ommaviy 'kelib tasdiqlang' xabari yo'q"
    finally:
        await _purge(tag)


# ── 4. API ────────────────────────────────────────────────────────────────

def _client():
    from tests import test_m16

    return test_m16._client()


async def _headers(user_id, role: str) -> dict:
    from app.core.security import create_access_token

    return {"Authorization": f"Bearer {create_access_token(str(user_id), role)}"}


def _file(data: bytes, tag: str) -> dict:
    return {"file": (f"m60-{tag}.xlsx", data, XLSX)}


async def test_all_staff_can_use_registry_students_cannot(registry_guard) -> None:
    """Barcha xodimlar (texnik admin ham, qaror LJ) yuklaydi; talaba yo'q."""
    from app.models.enums import UserRole

    tag = uuid.uuid4().hex[:8]
    try:
        async with _client() as c:
            for role, code in ((UserRole.PLACEMENT_OFFICER, 200), (UserRole.DEPARTMENT_HEAD, 200),
                               (UserRole.SUPER_ADMIN, 200), (UserRole.STUDENT, 403)):
                h = await _headers(await _staff(tag, role), role.value)
                assert (await c.get("/admin/registry", headers=h)).status_code == code, role
                assert (await c.get("/admin/registry/template", headers=h)).status_code == code, role
    finally:
        await _purge(tag)


async def test_http_flow_token_and_reupload(registry_guard) -> None:
    from app.models.enums import UserRole
    from app.services import registry_import as ri

    tag = uuid.uuid4().hex[:8]
    try:
        h = await _headers(await _staff(tag, UserRole.PLACEMENT_OFFICER), "PLACEMENT_OFFICER")
        three = _xlsx([[f"M60{tag}{i}", f"Talaba Ismi{i}"] for i in (1, 2, 3)], header=["Talaba ID", "F.I.Sh."])
        async with _client() as c:
            t = await c.get("/admin/registry/template", headers=h)
            assert t.headers["content-type"].startswith(XLSX)
            assert [e.code for e in ri.parse(t.content).errors] == ["no_rows"]

            p = (await c.post("/admin/registry/preview", headers=h, files=_file(three, tag))).json()
            bad = await c.post("/admin/registry/import", headers=h, files=_file(three, tag),
                               data={"token": "0" * 64, "accept_drop": "true"})
            assert bad.status_code == 409, bad.text
            ok = await c.post("/admin/registry/import", headers=h, files=_file(three, tag),
                              data={"token": p["token"], "accept_drop": "true"})
            assert ok.status_code == 200, ok.text
            assert ok.json()["inserted"] == 3

            # Review Focus 4: o'sha fayl ikkinchi marta — eski token eskirgan
            again = await c.post("/admin/registry/import", headers=h, files=_file(three, tag),
                                 data={"token": p["token"]})
            assert again.status_code == 409
            p2 = (await c.post("/admin/registry/preview", headers=h, files=_file(three, tag))).json()
            assert (p2["new_ids"], p2["deactivated"], p2["large_drop"]) == (0, 0, False)
            assert (await c.post("/admin/registry/import", headers=h, files=_file(three, tag),
                                 data={"token": p2["token"]})).status_code == 200

            # Katta qisqarish: 3 dan 1 tasi qoladi (67% > 40%)
            one = _xlsx([[f"M60{tag}1", "Talaba Ismi1"]], header=["Talaba ID", "F.I.Sh."])
            p3 = (await c.post("/admin/registry/preview", headers=h, files=_file(one, tag))).json()
            assert p3["large_drop"] is True and p3["deactivated"] == 2
            assert (await c.post("/admin/registry/import", headers=h, files=_file(one, tag),
                                 data={"token": p3["token"]})).status_code == 409
            assert (await c.post("/admin/registry/import", headers=h, files=_file(one, tag),
                                 data={"token": p3["token"], "accept_drop": "true"})).status_code == 200

            s = (await c.get("/admin/registry", headers=h)).json()
            assert s["active"] == 1 and s["last_import"]["by"] == f"Xodim {tag}"
            assert s["last_import"]["file"] == f"m60-{tag}.xlsx"
    finally:
        await _purge(tag)


async def test_errors_block_and_registry_stays(registry_guard, monkeypatch) -> None:
    from app.core.config import settings
    from app.models.enums import UserRole
    from app.services import registration_service

    tag = uuid.uuid4().hex[:8]
    try:
        h = await _headers(await _staff(tag, UserRole.DEPARTMENT_HEAD), "DEPARTMENT_HEAD")
        bad = _xlsx([["Ali Valiyev", "Valiyev Ali"]], header=["Talaba ID", "F.I.Sh."])
        async with _client() as c:
            before = (await c.get("/admin/registry", headers=h)).json()["active"]
            p = (await c.post("/admin/registry/preview", headers=h, files=_file(bad, tag))).json()
            assert p["error_total"] == 1 and p["rows"] is None
            assert p["errors"][0]["row"] == 2 and p["errors"][0]["column"] == "Talaba ID"
            r = await c.post("/admin/registry/import", headers=h, files=_file(bad, tag),
                             data={"token": p["token"], "accept_drop": "true"})
            assert r.status_code == 422, r.text

            # Yarim yo'lda yiqilish — reestr avvalgidek (bitta tranzaksiya)
            await _student(tag, 1, sid=f"M60{tag}1", first="Sevinch", last="Aliyeva", birth=None)
            good = _xlsx([[f"M60{tag}1", "Aliyeva Sevinch"]], header=["Talaba ID", "F.I.Sh."])
            p = (await c.post("/admin/registry/preview", headers=h, files=_file(good, tag))).json()

            async def boom(*a, **k):
                raise RuntimeError("bot navbati ishlamadi")

            monkeypatch.setattr(registration_service, "announce_verified", boom)
            with pytest.raises(Exception):   # ASGI qatlami istisnoni o'rashi mumkin
                await c.post("/admin/registry/import", headers=h, files=_file(good, tag),
                             data={"token": p["token"], "accept_drop": "true"})
            monkeypatch.undo()
            assert (await c.get("/admin/registry", headers=h)).json()["active"] == before
            assert await _verified(tag) == set()

            monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 0)
            assert (await c.post("/admin/registry/preview", headers=h,
                                 files=_file(good, tag))).status_code == 413
    finally:
        await _purge(tag)


# ── 5. Yakuniy review tuzatishlari ────────────────────────────────────────

def test_header_typographic_apostrophes_and_dots() -> None:
    """Sarlavhani Excel/nusxa-ko'chirish o'zgartiradi: `ʻ`/`’` apostrof, nuqtasiz `F.I.Sh`.
    Aks holda sana ustuni JIMGINA tushib qolardi va hamma ID + ism bo'yicha tasdiqlanardi."""
    from app.services import registry_import as ri

    p = ri.parse(_xlsx([["U13045", "Aliyeva Sevinch", "17.05.2004", "Computer engineering"]],
                       header=["TALABA ID", "F.I.Sh", "Tugʻilgan sana", "Yo’nalish"]))
    assert not p.errors, p.errors
    assert p.rows[0]["birth_date"] == date(2004, 5, 17)
    assert p.rows[0]["program_hint"] == "Computer engineering"
    assert p.ignored == []


async def test_unrecognised_columns_are_reported(registry_guard) -> None:
    from app.services import registry_import as ri

    data = _xlsx([["U13045", "Aliyeva Sevinch", "AA1234567", "17-may"]],
                 header=["Talaba ID", "F.I.Sh.", "Pasport", "Tug sana"])
    parsed = ri.parse(data)
    assert parsed.ignored == ["Pasport", "Tug sana"]
    async with AsyncSessionLocal() as db:
        report = await ri.preview(db, parsed, data, "uz")
    assert report["ignored_columns"] == ["Pasport", "Tug sana"]


async def test_status_shows_cli_import_after_web_import(registry_guard) -> None:
    """Web importdan keyin CLI import bo'lsa, holat sahifasi CLI faylini ko'rsatadi (eskisini emas)."""
    from app.models.enums import UserRole
    from scripts import import_registry

    tag = uuid.uuid4().hex[:8]
    try:
        h = await _headers(await _staff(tag, UserRole.PLACEMENT_OFFICER), "PLACEMENT_OFFICER")
        web = _xlsx([[f"M60{tag}1", "Talaba Ismi1"]], header=["Talaba ID", "F.I.Sh."])
        async with _client() as c:
            p = (await c.post("/admin/registry/preview", headers=h, files=_file(web, tag))).json()
            assert (await c.post("/admin/registry/import", headers=h, files=_file(web, tag),
                                 data={"token": p["token"], "accept_drop": "true"})).status_code == 200
            entry = {"student_id_number": f"M60{tag}2".upper(), "full_name": "Talaba Ismi2", "group_name": None,
                     "course_year": None, "program_hint": None, "birth_date": None, "source_sheet": "ALL"}
            await import_registry.write([entry], f"m60-{tag}-cli.xlsx")
            s = (await c.get("/admin/registry", headers=h)).json()
        assert s["last_import"]["file"] == f"m60-{tag}-cli.xlsx" and s["last_import"]["by"] is None
    finally:
        await _purge(tag)


# ── 7. Shablon: Talaba ID, Ism, Familiya, Tug'ilgan sana (qaror LK) ──────────

HEAD_NEW = ["Talaba ID *", "Ism *", "Familiya *", "Tug'ilgan sana (kun/oy/yil)"]


def test_template_columns_are_id_first_last_birth() -> None:
    """Egasi (2026-10-15): shablon — talaba ID, ism, familiya, tug'ilgan kun/oy/yil."""
    import openpyxl

    from app.services import registry_import as ri

    expect = {
        "uz": HEAD_NEW,
        "ru": ["ID студента *", "Имя *", "Фамилия *", "Дата рождения (день/месяц/год)"],
        "en": ["Student ID *", "First name *", "Last name *", "Date of birth (day/month/year)"],
    }
    for lang, want in expect.items():
        ws = openpyxl.load_workbook(io.BytesIO(ri.build_template(lang))).worksheets[0]
        assert [c.value for c in ws[1]] == want, lang
        assert ws.max_column == 4, lang
    # ID va sana ustuni MATN formatida: Excel "03/04/2004" ni kun/oyi almashgan sanaga aylantirmasin.
    ws = openpyxl.load_workbook(io.BytesIO(ri.build_template("uz"))).worksheets[0]
    assert ws.column_dimensions["A"].number_format == "@"
    assert ws.column_dimensions["D"].number_format == "@"


def test_first_and_last_name_columns_make_one_registry_name() -> None:
    from app.services import registry_import as ri

    p = ri.parse(_xlsx([
        ["u13045", "Sevinch", "Aliyeva", "17/05/2004"],            # kun/oy/yil, qiyshiq chiziq
        ["BA16008", "Jasur", "Xo'jayev", datetime(2003, 1, 9)],    # haqiqiy Excel sanasi
        ["U14088", "Dilnoza", "Karimova", "03/04/2004"],           # 3-aprel, 4-mart EMAS
    ], header=HEAD_NEW))
    assert not p.errors, p.errors
    assert [(r["student_id_number"], r["full_name"], r["birth_date"]) for r in p.rows] == [
        ("U13045", "Aliyeva Sevinch", date(2004, 5, 17)),
        ("BA16008", "Xo'jayev Jasur", date(2003, 1, 9)),
        ("U14088", "Karimova Dilnoza", date(2004, 4, 3)),
    ]


def test_registry_name_matches_student_first_and_last_name() -> None:
    """Reestrda "Familiya Ism" — talabaning ism va familiyasi shu bilan tasdiqlanadi."""
    from app.models.registry import StudentRegistryEntry as E
    from app.services import registry_import as ri
    from app.services.registry_service import match

    p = ri.parse(_xlsx([["U13045", "Sevinch", "Aliyeva", "17.05.2004"]], header=HEAD_NEW))
    e = E(**p.rows[0])
    kw = {"first_name": "Sevinch", "last_name": "Aliyeva", "birth_date": date(2004, 5, 17)}
    assert match([e], **kw).reason == "ok"
    assert match([e], **(kw | {"last_name": "Karimova"})).reason == "name_mismatch"


def test_missing_name_columns_are_named() -> None:
    from app.services import registry_import as ri

    p = ri.parse(_xlsx([["U13045", "Sevinch"]], header=["Talaba ID", "Ism"]))
    assert [(e.code, e.column) for e in p.errors] == [("missing_column", "last_name")]
    p = ri.parse(_xlsx([["U13045"]], header=["Talaba ID"]))
    assert {(e.code, e.column) for e in p.errors} == {
        ("missing_column", "first_name"), ("missing_column", "last_name")}


def test_each_name_part_is_required_per_row() -> None:
    from app.services import registry_import as ri

    p = ri.parse(_xlsx([["U13045", "Sevinch", None], ["U13046", None, "Rahimov"],
                        ["U13047", "Jasur", "Toshmatov"]], header=HEAD_NEW))
    assert {(e.row, e.column, e.code) for e in p.errors} == {
        (2, "last_name", "required"), (3, "first_name", "required")}


def test_name_and_date_header_aliases() -> None:
    """Xodim sarlavhani o'zi yozadi: "Familya", eski "Tug'ilgan sana", ruscha."""
    from app.services import registry_import as ri

    row = [["U13045", "Sevinch", "Aliyeva", "17.05.2004"]]
    for header in (["Talaba ID", "ism", "Familya", "Tug'ilgan sana"],
                   ["ID студента", "Имя", "Фамилия", "Дата рождения"],
                   ["Student ID", "First name", "Surname", "Date of birth"]):
        p = ri.parse(_xlsx(row, header=header))
        assert not p.errors and p.ignored == [], (header, p.errors, p.ignored)
        assert p.rows[0]["full_name"] == "Aliyeva Sevinch", header
        assert p.rows[0]["birth_date"] == date(2004, 5, 17), header
