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
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.audit import ClientIP
from app.core.database import get_db
from app.core.permissions import Perm, require_perm
from app.models.user import User
from app.services import report_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]
ReportReader = Annotated[User, Depends(require_perm(Perm.REPORT_READ))]

DateFrom = Annotated[date | None, Query(description="oraliq boshi (kiradi)")]
DateTo = Annotated[date | None, Query(description="oraliq oxiri (KIRADI)")]

GROUP_BY = ("program", "course_year", "graduation_year")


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


@router.get("/students")
async def students_report(
    officer: ReportReader,
    db: DB,
    group_by: Annotated[str, Query(description="program | course_year | graduation_year")] = "program",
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
}


def _csv_bytes(
    meta: list[tuple[str, str]], columns: tuple[str, ...], rows: list[dict]
) -> bytes:
    """CSV. BOM QO'SHILADI — busiz Excel kirill/o'zbek harflarini buzadi.

    ponytail: `.xlsx` uchun yangi bog'liqlik (openpyxl) qo'shilmadi. CSV
    Excelda ochiladi va bitta jadval uchun yetarli. Ko'p varaqli formatli
    kitob kerak bo'lsa openpyxl qo'shiladi — o'sha paytda.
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
        w.writerow(["" if r.get(c) is None else r.get(c) for c in columns])
    return b"\xef\xbb\xbf" + buf.getvalue().encode("utf-8")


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
        from fastapi import HTTPException

        raise HTTPException(
            status_code=404,
            detail=f"Bunday hisobot yo'q. Mavjud: {', '.join(sorted(_CSV_SPECS))}",
        )
    key, columns = _CSV_SPECS[name]
    if name == "students":
        data = await report_service.students_report(
            db, group_by=group_by if group_by in GROUP_BY else "program"
        )
    elif name == "companies":
        data = await report_service.companies_report(db, date_from=date_from, date_to=date_to)
    elif name == "staff":
        data = await report_service.staff_report(db, date_from=date_from, date_to=date_to)
    else:
        data = await report_service.funnel_report(db, date_from=date_from, date_to=date_to)

    meta = [
        ("hisobot", name),
        ("oraliq", f"{date_from or '—'} .. {date_to or '—'}"),
        ("sana maydoni", str(data.get("date_field"))),
        ("denominator", str(data.get("denominator"))),
    ]
    if data.get("caveat"):
        meta.append(("diqqat", str(data["caveat"])))
    if data.get("stage_source"):
        meta.append(("bosqich manbai", str(data["stage_source"])))

    audit.record(
        db, action="report.export", actor=officer, target_type="report",
        meta={"name": name, "from": str(date_from), "to": str(date_to)}, ip=ip,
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
