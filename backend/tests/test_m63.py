"""M63 — Excel (.xlsx) va PDF eksport (qaror LM).

    docker compose exec -T api python -m pytest -q tests/test_m63.py
"""
from __future__ import annotations

import csv
import io
import os
import sys
import uuid
import zipfile
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
import pytest  # noqa: E402
from openpyxl import load_workbook  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from app.models.enums import UserRole  # noqa: E402
from app.models.student import Student  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services import export_service  # noqa: E402

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core import tokens
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


def _client() -> httpx.AsyncClient:
    from main import app

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1")


async def _staff(role: UserRole, tag: str) -> dict[str, str]:
    async with AsyncSessionLocal() as db:
        u = User(corporate_email=f"m63.{role.value.lower()}.{tag}@turin.uz", email_verified=True,
                 role=role, username=f"m63{role.value[:3].lower()}{tag}")
        db.add(u)
        await db.commit()
        return {"Authorization": "Bearer " + create_access_token(str(u.id), u.role.value)}


async def _cleanup(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        like = {"u": f"m63.%.{tag}@turin.uz"}
        await db.execute(text(
            "DELETE FROM audit_log WHERE actor_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)"), like)
        await db.execute(text("DELETE FROM users WHERE corporate_email LIKE :u"), like)
        await db.commit()


def _sheet_rows(content: bytes) -> list[list]:
    ws = load_workbook(io.BytesIO(content)).active
    return [[c.value for c in row] for row in ws.iter_rows()]


def _csv_rows(content: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))


# ── 1. Birlik: .xlsx ──────────────────────────────────────────────────────

def test_xlsx_has_meta_header_and_real_numbers() -> None:
    body = export_service.xlsx_bytes(
        title="Hisobot", meta=[("Hisobot", "funnel"), ("Oraliq", "— .. —")],
        columns=("stage", "count"), headers=("Bosqich", "Soni"),
        rows=[{"stage": "Taklif", "count": 12}, {"stage": "Boshladi", "count": None}],
    )
    rows = _sheet_rows(body)
    flat = [r for r in rows if any(v is not None for v in r)]
    assert ["Bosqich", "Soni"] in flat, "sarlavha o'qiladigan nom bilan"
    assert ["Taklif", 12] in flat and isinstance(flat[flat.index(["Bosqich", "Soni"]) + 1][1], int), \
        "son — son sifatida (matn emas)"
    assert ["Boshladi", None] in flat, "bo'sh qiymat bo'sh katak"
    assert any(r[:2] == ["Hisobot", "funnel"] for r in flat), "izoh (denominator, oraliq) faylning o'zida"


def test_xlsx_formula_like_text_is_stored_as_text() -> None:
    """Talaba o'zi kiritgan ism `=HYPERLINK(...)` bo'lsa, Excel uni bajarmasin (CSV'dagi himoyaning xlsx shakli)."""
    evil = '=HYPERLINK("http://evil.example","bosing")'
    body = export_service.xlsx_bytes(
        title="T", meta=[], columns=("name",), headers=("Ism",), rows=[{"name": evil}, {"name": "+998 90 123 45 67"}],
    )
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        sheet = z.read("xl/worksheets/sheet1.xml").decode()
    assert "<f>" not in sheet and "<f " not in sheet, "formula yozilmagan"
    values = [v for r in _sheet_rows(body) for v in r]
    assert evil in values and "+998 90 123 45 67" in values


# ── 2. Birlik: PDF ───────────────────────────────────────────────────────

def test_pdf_renders_cyrillic_and_uzbek_letters() -> None:
    from pypdf import PdfReader

    body = export_service.pdf_bytes(
        title="Талабалар ҳисоботи", meta=[("Oraliq", "2026-09-01 .. 2026-10-15")],
        columns=("label", "students"), headers=("Yo'nalish", "Talabalar"),
        rows=[{"label": "Дастурий таъминот", "students": 41}, {"label": "Bitiruvchilar o‘rtacha g‘oya", "students": 7}],
    )
    assert body.startswith(b"%PDF")
    text_out = " ".join(p.extract_text() for p in PdfReader(io.BytesIO(body)).pages)
    assert "Дастурий" in text_out and "o‘rtacha" in text_out and "41" in text_out


def test_pdf_with_many_rows_repeats_header_on_every_page() -> None:
    from pypdf import PdfReader

    rows = [{"label": f"Yo'nalish {i}", "students": i} for i in range(160)]
    body = export_service.pdf_bytes(
        title="Uzun", meta=[], columns=("label", "students"), headers=("Yo'nalish", "Talabalar"), rows=rows,
    )
    pages = PdfReader(io.BytesIO(body)).pages
    assert len(pages) >= 2
    assert all("Talabalar" in p.extract_text() for p in pages), "jadval sarlavhasi har sahifada"


# ── 3. Hisobot endpointlari ───────────────────────────────────────────────

async def test_report_xlsx_has_same_numbers_as_csv_and_localised_header() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        h = await _staff(UserRole.DEPARTMENT_HEAD, tag)
        async with _client() as c:
            csv_r = await c.get("/admin/reports/summary.csv", headers=h)
            uz = await c.get("/admin/reports/summary.xlsx", headers=h)
            ru = await c.get("/admin/reports/summary.xlsx", headers={**h, "Accept-Language": "ru"})
        assert uz.status_code == 200, uz.text
        assert uz.headers["content-type"].startswith(XLSX)
        assert "ttpu_summary.xlsx" in uz.headers["content-disposition"]
        assert uz.headers.get("cache-control") == "no-store"

        csv_data = _csv_rows(csv_r.content)[_csv_rows(csv_r.content).index(["section", "label", "value"]) + 1:]
        x = [r for r in _sheet_rows(uz.content) if any(v is not None for v in r)]
        data_x = [[("" if v is None else str(v)) for v in r[:3]] for r in x[-len(csv_data):]]
        def _same(a: list[str], b: list[str]) -> bool:
            def n(v: str):
                try:
                    return float(v)   # CSV "0.0", xlsx "0" — qiymat bir xil
                except ValueError:
                    return v
            return [n(v) for v in a] == [n(v) for v in b]

        assert len(data_x) == len(csv_data)
        assert all(_same(a, b[:3]) for a, b in zip(data_x, csv_data, strict=True)), \
            "xlsx sonlari CSV (va dashboard) bilan bir xil"

        head_uz = x[-len(csv_data) - 1][:3]
        head_ru = [r for r in _sheet_rows(ru.content) if any(v is not None for v in r)][-len(csv_data) - 1][:3]
        assert head_uz != ["section", "label", "value"], "ustun nomi kalit emas, o'qiladigan nom"
        assert head_ru != head_uz, "sarlavha so'rov tilida"
    finally:
        await _cleanup(tag)


async def test_report_pdf_and_unknown_names_and_audit() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        h = await _staff(UserRole.DEPARTMENT_HEAD, tag)
        async with _client() as c:
            ok = await c.get("/admin/reports/funnel.pdf", headers=h)
            bad_name = await c.get("/admin/reports/mavjudemas.xlsx", headers=h)
            bad_fmt = await c.get("/admin/reports/funnel.docx", headers=h)
            anon = await c.get("/admin/reports/funnel.xlsx")
        assert ok.status_code == 200 and ok.content.startswith(b"%PDF")
        assert ok.headers["content-type"].startswith("application/pdf")
        assert bad_name.status_code == 404 and bad_fmt.status_code == 404
        assert anon.status_code in (401, 403)
        async with AsyncSessionLocal() as db:
            metas = (await db.execute(text(
                "SELECT meta FROM audit_log WHERE action='report.export' AND actor_id IN "
                "(SELECT id FROM users WHERE corporate_email LIKE :u)"), {"u": f"m63.%.{tag}@turin.uz"})).scalars().all()
        assert any(m.get("format") == "pdf" for m in metas), "kim va qaysi formatda yuklagani auditda"
    finally:
        await _cleanup(tag)


# ── 4. Talabalar ro'yxati ───────────────────────────────────────────────

async def test_students_xlsx_export_is_audited_and_permission_matches_csv() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        officer = await _staff(UserRole.PLACEMENT_OFFICER, tag)
        head = await _staff(UserRole.DEPARTMENT_HEAD, tag)
        async with AsyncSessionLocal() as db:
            sid = (await db.execute(select(Student.id).limit(1))).scalar_one_or_none()
        if sid is None:
            pytest.skip("bazada talaba yo'q (seed kerak)")
        async with _client() as c:
            body = {"student_ids": [str(sid)]}
            r = await c.post("/admin/students/export.xlsx", headers=officer, json=body)
            csv_r = await c.post("/admin/students/export.csv", headers=head, json=body)
            x_head = await c.post("/admin/students/export.xlsx", headers=head, json=body)
        assert r.status_code == 200, r.text
        assert r.headers["content-type"].startswith(XLSX)
        rows = [r_ for r_ in _sheet_rows(r.content) if any(v is not None for v in r_)]
        head_i = next(i for i, r_ in enumerate(rows) if r_[0] == "Talaba ID")
        assert len(rows) == head_i + 2, "sarlavhadan keyin bitta talaba qatori"
        assert "student_id_number" not in rows[head_i], "sarlavha o'qiladigan nomda"
        assert x_head.status_code == csv_r.status_code, "ruxsat CSV bilan bir xil"
        async with AsyncSessionLocal() as db:
            metas = (await db.execute(text(
                "SELECT meta FROM audit_log WHERE action='student.export' AND actor_id IN "
                "(SELECT id FROM users WHERE corporate_email LIKE :u)"), {"u": f"m63.%.{tag}@turin.uz"})).scalars().all()
        assert any(m.get("format") == "xlsx" for m in metas)
    finally:
        await _cleanup(tag)
