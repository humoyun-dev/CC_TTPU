"""Hisobotlar va eksport (reja §12) — `REPORT_READ` ruxsati ostida.

EKSPORT UI BILAN BIR XIL RUXSATNI ISHLATADI va bu ataylab bir xil
bog'liqlik (`ReportReader`) orqali: alohida "eksport ruxsati" kiritilsa,
matritsa ikki joyda yashab bir-biridan uzoqlashardi (reja §12: "Excel/PDF
eksportda UI bilan bir xil ruxsatlar ishlasin").

PII CHIQMAYDI: hisobotlar agregat sonlar va guruh nomlaridan iborat.
Nomzodlar ro'yxati kerak bo'lsa alohida yo'l bor
(`/admin/jobs/{id}/candidates`, `CANDIDATE_READ`).
"""
from __future__ import annotations

import csv
import io
import re
import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.audit import ClientIP
from app.core.database import get_db
from app.core.permissions import Perm, require_perm
from app.models.user import User
from app.core.academic import TZ
from app.core.i18n import request_language_or, t
from app.services import coverage_service, export_service, pilot_service, report_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]
ReportReader = Annotated[User, Depends(require_perm(Perm.REPORT_READ))]

DateFrom = Annotated[date | None, Query(description="oraliq boshi (kiradi)")]
DateTo = Annotated[date | None, Query(description="oraliq oxiri (KIRADI)")]

GROUP_BY = ("program", "faculty", "course_year", "graduation_year")


AcademicYear = Annotated[
    int | None, Query(ge=2000, le=2100, description="o'quv yili boshlangan yil (2026 = 2026/27)")
]


@router.get("/requests-coverage")
async def requests_coverage(officer: ReportReader, db: DB, year: AcademicYear = None) -> dict:
    """Bosh sahifa: jami talabalar (reestr), ariza berganlar va qamrov — kurslar
    va yo'nalishlar kesimida, tanlangan o'quv yili uchun."""
    lang = request_language_or(officer.language).value
    return await coverage_service.coverage(db, year=year, lang=lang)


@router.post("/requests-insight")
async def requests_insight(officer: ReportReader, db: DB, ip: ClientIP, year: AcademicYear = None) -> dict:
    """Arizalardagi erkin matnlar bo'yicha AI xulosa (bosish bilan, har safar
    tashqi AI chaqiriladi). Matn tashqariga ketgani uchun jurnalga yoziladi."""
    lang = request_language_or(officer.language).value
    res = await coverage_service.insight(db, year=year, lang=lang)
    audit.record(
        db, action="report.insight", actor=officer,
        meta={"year": res["year"], "sample_size": res["sample_size"]}, ip=ip,
    )
    return res


@router.get("/requests")
async def requests_report(
    officer: ReportReader, db: DB, date_from: DateFrom = None, date_to: DateTo = None
) -> dict:
    """Arizalar: holat, mas'ul, kechikish, ko'rib chiqish muddati."""
    return await report_service.requests_report(db, date_from=date_from, date_to=date_to)


@router.get("/companies")
async def companies_report(
    officer: ReportReader, db: DB, date_from: DateFrom = None, date_to: DateTo = None
) -> dict:
    """Korxonalar: so'rovlar, o'rinlar, yuborilgan nomzodlar, ish boshlaganlar."""
    return await report_service.companies_report(db, date_from=date_from, date_to=date_to)


@router.get("/funnel")
async def funnel_report(
    officer: ReportReader, db: DB, date_from: DateFrom = None, date_to: DateTo = None
) -> dict:
    """Taklif → rozilik → taqdim etish → suhbat → ish boshlash konversiyasi."""
    return await report_service.funnel_report(db, date_from=date_from, date_to=date_to)


@router.get("/pilot")
async def pilot_report(
    officer: ReportReader, db: DB, date_from: DateFrom = None, date_to: DateTo = None
) -> dict:
    """Pilot ko'rsatkichlari — boshlang'ich o'lchov va keyingi taqqoslash.

    Uch o'lchov + voronka: saralash vaqti, korxona fikri qaytganmi,
    rozilik yaxlitligi (roziliksiz hujjat ochilishi NOL bo'lishi shart).

    Har raqam qaysi jadval va ustundan olinganini javobning o'zida aytadi
    (`manba`), o'lchab bo'lmaganlari esa `noma_lum` bo'lib ALOHIDA
    sanaladi — reja qabul mezoni shuni talab qiladi.

    Pilot boshlanishidan OLDIN va keyin bir xil funksiya chaqiriladi,
    ya'ni taqqoslash ikki xil hisoblash usuli emas, bitta usul ikki
    sanada. `scripts/baseline.py` shu endpointni saqlaydi va solishtiradi.
    """
    return await report_service.pilot_report(db, date_from=date_from, date_to=date_to)


# ── Pilot bahosi (12 haftalik reja, 6-bosqich) ───────────────────────────

class SnapshotIn(BaseModel):
    label: str = Field(min_length=1, max_length=120)   # "Pilot boshlanishi", "4-hafta"
    note: str | None = Field(default=None, max_length=4000)
    date_from: date | None = None
    date_to: date | None = None


class SnapshotOut(BaseModel):
    id: uuid.UUID
    label: str
    note: str | None = None
    period_from: date | None = None
    period_to: date | None = None
    created_at: datetime
    metrics: dict


@router.get("/summary")
async def summary_report(
    officer: ReportReader, db: DB, date_from: DateFrom = None, date_to: DateTo = None
) -> dict:
    """Umumiy hisobot — rahbariyatga beriladigan bitta jadval (0025)."""
    return await report_service.summary_report(db, date_from=date_from, date_to=date_to)


@router.get("/shortlisting")
async def shortlisting_report(
    officer: ReportReader, db: DB, date_from: DateFrom = None, date_to: DateTo = None
) -> dict:
    """Saralash bosqichlari: AI baholagan -> saralagan -> ... -> ish boshlagan;
    xodim xulosasi, rad sabablari va suhbatlar."""
    return await report_service.shortlisting_report(db, date_from=date_from, date_to=date_to)


@router.post("/pilot/snapshots", response_model=SnapshotOut, status_code=201)
async def save_pilot_snapshot(
    payload: SnapshotIn, officer: ReportReader, db: DB, ip: ClientIP
) -> SnapshotOut:
    """Pilot ko'rsatkichlarining SURATI — taqqoslash asosi (o'zgarmaydi).
    Pilot BOSHLANISHIDAN OLDIN oling; yakunida izoh bilan yana bittasini."""
    return await pilot_service.save_snapshot(
        db, officer, label=payload.label, note=payload.note,
        date_from=payload.date_from, date_to=payload.date_to, ip=ip,
    )


@router.get("/pilot/snapshots", response_model=list[SnapshotOut])
async def list_pilot_snapshots(officer: ReportReader, db: DB) -> list[SnapshotOut]:
    return await pilot_service.list_snapshots(db)


@router.get("/pilot/compare")
async def compare_pilot(
    officer: ReportReader, db: DB, snapshot_id: uuid.UUID,
    date_from: DateFrom = None, date_to: DateTo = None,
) -> dict:
    """Joriy holat suratga nisbatan — reja maqsadlari bo'yicha holat bilan."""
    return await pilot_service.compare(db, snapshot_id, date_from=date_from, date_to=date_to)


@router.get("/pilot/records")
async def pilot_records(
    officer: ReportReader, db: DB, metric: str,
    date_from: DateFrom = None, date_to: DateTo = None,
) -> dict:
    """Raqam ortidagi YOZUVLAR (ID, vakansiya, sana) — PII'siz.

    Qabul mezoni: "hisobotdagi har raqam boshlang'ich yozuvlarga bog'langan".
    """
    return await pilot_service.records(db, metric, date_from=date_from, date_to=date_to)


@router.get("/overview")
async def course_overview(officer: ReportReader, db: DB) -> dict:
    """Bosh sahifa: kurs kesimida bandlik, amaliyot va alumni (dekan varag'i)."""
    return await report_service.course_overview(db)


@router.get("/students")
async def students_report(
    officer: ReportReader,
    db: DB,
    group_by: Annotated[
        str, Query(description="program | faculty | course_year | graduation_year")
    ] = "program",
) -> dict:
    """Bandlik: yo'nalish / kurs / bitiruv yili bo'yicha, manba ajratilgan holda."""
    return await report_service.students_report(
        db, group_by=group_by if group_by in GROUP_BY else "program"
    )


@router.get("/staff")
async def staff_report(
    officer: ReportReader, db: DB, date_from: DateFrom = None, date_to: DateTo = None
) -> dict:
    """Xodimlar: biriktirilgan vazifalar, bajarish va kechikish."""
    return await report_service.staff_report(db, date_from=date_from, date_to=date_to)


@router.get("/unique-counts")
async def unique_counts(
    officer: ReportReader, db: DB, date_from: DateFrom = None, date_to: DateTo = None
) -> dict:
    """Noyob talaba / nomzodlik / ish boshlash hodisalari — ALOHIDA sanoq."""
    return await report_service.unique_counts(db, date_from=date_from, date_to=date_to)


# ── Eksport ───────────────────────────────────────────────────────────────

_CSV_SPECS: dict[str, tuple[str, tuple[str, ...]]] = {
    # nom -> (hisobot kaliti, ustunlar)
    "summary": ("rows", ("section", "label", "value")),
    "companies": (
        "rows",
        ("company", "requests", "seats", "shared_candidacies", "started_events", "started_students"),
    ),
    "students": (
        "rows",
        ("label", "students", "employed", "employed_confirmed",
         "employed_self_reported", "seeking", "no_survey", "employment_rate_pct"),
    ),
    "staff": (
        "rows",
        ("staff", "assigned", "closed", "open", "overdue_open", "completion_pct",
         "avg_close_hours"),
    ),
    "funnel": ("stages", ("stage", "count", "pct_of_invited")),
    "shortlisting": ("stages", ("stage", "count", "pct_of_shortlisted")),
}


XLSX_MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# Excel `=`, `+`, `-`, `@` (va tab/CR) bilan boshlangan katakni FORMULA deb
# bajaradi: talaba o'zi kiritgan ism `=HYPERLINK(...)` bo'lsa, xodim faylni
# ochganda havola/buyruq ishlaydi. Oldiga `'` qo'yilsa — oddiy matn.
# Faqat raqamdan iborat qiymat (telefon `+998 90 ...`, manfiy son) tegilmaydi.
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
_PLAIN_NUMBER = re.compile(r"[+-]?[\d\s().-]+")


def _cell(value):
    if value is None:
        return ""
    if (
        isinstance(value, str)
        and value.startswith(_FORMULA_START)
        and not _PLAIN_NUMBER.fullmatch(value)
    ):
        return "'" + value
    return value


def _csv_bytes(
    meta: list[tuple[str, str]], columns: tuple[str, ...], rows: list[dict]
) -> bytes:
    """CSV. BOM QO'SHILADI — busiz Excel kirill/o'zbek harflarini buzadi.

    Excel (.xlsx) va PDF alohida — `export_service` (qaror LM); CSV mavjud
    fayllarni o'qiydiganlar uchun o'zgarishsiz qoldi.
    """
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    # Sana maydoni va denominator IZOHI faylning O'ZIDA — fayl dashboarddan
    # ajralib ketadi va o'quvchi "bu sonlar nimani anglatadi" degan savolga
    # javobni shu yerda topishi kerak.
    #
    # IKKI USTUNLI qator, `# matn` emas: izoh ichida vergul bo'lsa csv uni
    # qo'shtirnoqqa oladi va Excelda bitta katakda chiroyli ko'rinmaydi.
    for key, value in meta:
        w.writerow([f"# {key}", value])
    w.writerow([])
    w.writerow(columns)
    for r in rows:
        w.writerow([_cell(r.get(c)) for c in columns])
    return b"\xef\xbb\xbf" + buf.getvalue().encode("utf-8")


async def _load_report(db, name: str, date_from, date_to, group_by: str) -> dict:
    """Eksport uchun hisobot — dashboard bilan BIR XIL funksiyalar (alohida SQL yo'q)."""
    if name == "students":
        return await report_service.students_report(
            db, group_by=group_by if group_by in GROUP_BY else "program"
        )
    if name == "companies":
        return await report_service.companies_report(db, date_from=date_from, date_to=date_to)
    if name == "staff":
        return await report_service.staff_report(db, date_from=date_from, date_to=date_to)
    if name == "shortlisting":
        return await report_service.shortlisting_report(db, date_from=date_from, date_to=date_to)
    if name == "summary":
        return await report_service.summary_report(db, date_from=date_from, date_to=date_to)
    return await report_service.funnel_report(db, date_from=date_from, date_to=date_to)


# CSV izoh kalitlari — o'zgarmagan (mavjud fayllarni o'qiydiganlar uchun); xlsx/pdf `export.meta.*`.
_CSV_META_LABELS = {
    "report": "hisobot", "range": "oraliq", "date_field": "sana maydoni",
    "denominator": "denominator", "caveat": "diqqat", "stage_source": "bosqich manbai",
}


def _meta_text(v: object) -> str:
    # `str()` EMAS: lug'at Python ko'rinishida (`{'requests': ...}`), bo'sh
    # qiymat esa `None` bo'lib CSV'ga tushardi (E2E sinovi, 2026-09-30).
    if v is None:
        return "—"
    if isinstance(v, dict):
        return " · ".join(f"{k} → {_meta_text(x)}" for k, x in v.items())
    return str(v)


def _report_meta(name: str, data: dict, date_from, date_to) -> list[tuple[str, str]]:
    meta = [
        ("report", name),
        ("range", f"{date_from or '—'} .. {date_to or '—'}"),
        ("date_field", _meta_text(data.get("date_field"))),
        ("denominator", _meta_text(data.get("denominator"))),
    ]
    if data.get("caveat"):
        meta.append(("caveat", _meta_text(data["caveat"])))
    if data.get("stage_source"):
        meta.append(("stage_source", _meta_text(data["stage_source"])))
    return meta


@router.get(
    "/{name}.csv",
    responses={200: {"content": {"text/csv": {}}, "description": "CSV (UTF-8 BOM)"}},
)
async def export_csv(
    name: str,
    officer: ReportReader,
    db: DB,
    ip: ClientIP,
    date_from: DateFrom = None,
    date_to: DateTo = None,
    group_by: Annotated[str, Query()] = "program",
) -> Response:
    """Hisobotni CSV qilib beradi — UI bilan BIR XIL ruxsat va BIR XIL sonlar.

    Sonlar aynan yuqoridagi endpointlardan olinadi (alohida SQL yozilmaydi),
    ya'ni eksport dashboarddan chetga chiqib ketmaydi (reja §12 qabul
    mezoni: "eksport dashboard bilan mos").
    """
    if name not in _CSV_SPECS:
        raise HTTPException(
            status_code=404,
            detail=f"Bunday hisobot yo'q. Mavjud: {', '.join(sorted(_CSV_SPECS))}",
        )
    key, columns = _CSV_SPECS[name]
    data = await _load_report(db, name, date_from, date_to, group_by)
    meta = [(_CSV_META_LABELS[k], v) for k, v in _report_meta(name, data, date_from, date_to)]

    audit.record(
        db, action="report.export", actor=officer, target_type="report",
        meta={"name": name, "from": str(date_from), "to": str(date_to), "format": "csv"}, ip=ip,
    )
    await db.flush()
    await db.commit()

    return Response(
        content=_csv_bytes(meta, columns, data.get(key) or []),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="ttpu_{name}.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.get(
    "/{name}.{fmt}",
    responses={200: {"description": "Excel (.xlsx) yoki PDF"}},
)
async def export_report(
    name: str,
    fmt: str,
    officer: ReportReader,
    db: DB,
    ip: ClientIP,
    date_from: DateFrom = None,
    date_to: DateTo = None,
    group_by: Annotated[str, Query()] = "program",
) -> Response:
    """Hisobotni Excel yoki PDF qilib beradi (qaror LM). CSV bilan BIR XIL ruxsat, BIR XIL sonlar;
    ustun nomlari va izoh so'rov tilida."""
    if fmt not in ("xlsx", "pdf") or name not in _CSV_SPECS:
        raise HTTPException(status_code=404, detail="Bunday hisobot yoki format yo'q.")
    lang = request_language_or(officer.language).value
    key, columns = _CSV_SPECS[name]
    data = await _load_report(db, name, date_from, date_to, group_by)
    # "report" qatori CSV uchun (fayl nomi yo'q); xlsx/pdf'da sarlavhaning o'zi hisobot nomi.
    meta = [
        (export_service.meta_label(k, lang), v)
        for k, v in _report_meta(name, data, date_from, date_to) if k != "report"
    ]
    meta.append((export_service.meta_label("generated", lang), datetime.now(TZ).strftime("%Y-%m-%d %H:%M")))
    title = t(f"export.title.{name}", lang)
    build = export_service.xlsx_bytes if fmt == "xlsx" else export_service.pdf_bytes
    content = build(
        title=title, meta=meta, columns=columns,
        headers=export_service.column_labels(columns, lang), rows=data.get(key) or [],
    )

    audit.record(
        db, action="report.export", actor=officer, target_type="report",
        meta={"name": name, "from": str(date_from), "to": str(date_to), "format": fmt}, ip=ip,
    )
    await db.flush()
    await db.commit()

    media = XLSX_MEDIA if fmt == "xlsx" else "application/pdf"
    return Response(
        content=content, media_type=media,
        headers={"Content-Disposition": f'attachment; filename="ttpu_{name}.{fmt}"', "Cache-Control": "no-store"},
    )
