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
    assert [(e.code, e.column) for e in p.errors] == [("missing_column", "full_name")]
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
