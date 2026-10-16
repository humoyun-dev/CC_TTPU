"""Hisobot va ro'yxatlarni Excel (.xlsx) va PDF qilish (qaror LM).

CSV (`reports._csv_bytes`) o'z holicha qoladi — bu yerda faqat yangi ikki shakl.
Ikkalasi ham BIR XIL jadvalni oladi: `meta` (izoh qatorlari), `columns` (qator
kalitlari), `headers` (ustun nomi, so'rov tilida), `rows`.

Formula himoyasi: talaba kiritgan matn `=`/`+`/`-`/`@` bilan boshlansa Excel uni
bajarmasligi kerak — xlsx'da katak aniq MATN turida yoziladi.
"""
from __future__ import annotations

import io
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape as _xml_escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.core.i18n import t

_FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
_MAX_WIDTH = 50   # ustun kengligi chegarasi (belgi)
_MAX_SHEET_TITLE = 31   # Excel varaq nomi chegarasi
_NUMERIC = (int, float, Decimal)


def column_labels(columns: tuple[str, ...], lang: str) -> tuple[str, ...]:
    """Ustun nomi so'rov tilida; tarjimasi yo'q kalit o'zi qoladi (`t()` kalitni qaytaradi)."""
    out = []
    for c in columns:
        key = f"export.col.{c}"
        label = t(key, lang)
        out.append(c if label == key else label)
    return tuple(out)


def meta_label(key: str, lang: str) -> str:
    full = f"export.meta.{key}"
    label = t(full, lang)
    return key if label == full else label


def val_label(kind: str, value: object, lang: str) -> str | None:
    """Enum qiymati so'rov tilida (`export.val.<kind>.<VALUE>`); bo'sh qiymat — bo'sh katak, tarjimasiz — o'zi."""
    if value is None or value == "":
        return None
    raw = getattr(value, "value", value)
    key = f"export.val.{kind}.{raw}"
    label = t(key, lang)
    return str(raw) if label == key else label


def yes_no(value: bool | None, lang: str) -> str | None:
    return None if value is None else t("export.val.yes" if value else "export.val.no", lang)


def course_label(course: int | None, lang: str) -> str | None:
    return None if course is None else val_label("course", min(course, 5), lang)


def age_years(born: date | None, today: date) -> int | None:
    """To'liq yil bilan yosh (tug'ilgan kun hali kelmagan bo'lsa bittaga kam)."""
    if born is None:
        return None
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def local_dt(value: datetime | None) -> str | None:
    """Excel vaqt zonasini bilmaydi — Toshkent vaqtida matn ("2026-10-15 14:30")."""
    from app.core.academic import TZ

    return value.astimezone(TZ).strftime("%Y-%m-%d %H:%M") if value else None


def _num(value):
    return float(value) if isinstance(value, Decimal) else value


def xlsx_bytes(
    *, title: str, meta: list[tuple[str, str]], columns: tuple[str, ...],
    headers: tuple[str, ...], rows: list[dict],
) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = (title or "Hisobot").translate(str.maketrans("", "", "[]:*?/\\"))[:_MAX_SHEET_TITLE] or "Hisobot"

    bold = Font(bold=True)
    r = 1
    ws.cell(r, 1, title).font = Font(bold=True, size=14)
    r += 1
    # Izoh (sana maydoni, denominator, ogohlantirish) faylning O'ZIDA: fayl dashboarddan ajralib
    # ketadi va o'quvchi "bu sonlar nimani anglatadi" degan savolga shu yerda javob topishi kerak.
    for key, value in meta:
        ws.cell(r, 1, key).font = bold
        _put(ws.cell(r, 2), value)
        r += 1
    r += 1
    head_row = r
    fill = PatternFill("solid", fgColor="E8EEF7")
    edge = Border(bottom=Side(style="thin", color="1F3B73"))
    for i, h in enumerate(headers, 1):
        c = ws.cell(r, i, h)
        c.font, c.fill, c.border = bold, fill, edge
        c.alignment = Alignment(vertical="center", wrap_text=True)
    for row in rows:
        r += 1
        for i, col in enumerate(columns, 1):
            _put(ws.cell(r, i), row.get(col))

    ws.freeze_panes = ws.cell(head_row + 1, 1)
    if rows:
        ws.auto_filter.ref = f"A{head_row}:{get_column_letter(len(columns))}{r}"
    for i in range(1, len(columns) + 1):
        cells = [headers[i - 1], *(row.get(columns[i - 1]) for row in rows[:500])]
        width = max((len(str(v)) for v in cells if v is not None), default=8)
        ws.column_dimensions[get_column_letter(i)].width = min(max(width + 2, 8), _MAX_WIDTH)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _put(cell, value) -> None:
    if value is None:
        return
    if isinstance(value, bool):
        cell.value = "ha" if value else "yo'q"
    elif isinstance(value, _NUMERIC):
        cell.value = _num(value)
    elif isinstance(value, (date, datetime)):
        cell.value = value
    else:
        cell.value = str(value)
        cell.data_type = "s"   # "=..." formula emas, matn


# ── PDF ───────────────────────────────────────────────────────────────────

_fonts_ready = False


def _register_fonts() -> None:
    """reportlab'ning ichki shriftlari kirill harfini ko'rsatmaydi — DejaVu (repo ichida)."""
    global _fonts_ready
    if _fonts_ready:
        return
    pdfmetrics.registerFont(TTFont("DejaVu", str(_FONTS / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("DejaVu-Bold", str(_FONTS / "DejaVuSans-Bold.ttf")))
    pdfmetrics.registerFontFamily("DejaVu", normal="DejaVu", bold="DejaVu-Bold")
    _fonts_ready = True


def _p(value: object, style: ParagraphStyle) -> Paragraph:
    # Paragraph ichki-XML markup: kiritilgan matn escape qilinadi ('&' -> ValueError, '<img>' -> SSRF).
    text = "" if value is None else ("ha" if value is True else "yo'q" if value is False else str(value))
    return Paragraph(_xml_escape(text), style)


def pdf_bytes(
    *, title: str, meta: list[tuple[str, str]], columns: tuple[str, ...],
    headers: tuple[str, ...], rows: list[dict],
) -> bytes:
    _register_fonts()
    wide = len(columns) > 5
    page = landscape(A4) if wide else A4
    base = ParagraphStyle("base", fontName="DejaVu", fontSize=8, leading=10)
    head = ParagraphStyle("head", parent=base, fontName="DejaVu-Bold")
    h1 = ParagraphStyle("h1", parent=base, fontName="DejaVu-Bold", fontSize=13, leading=16, spaceAfter=6)
    note = ParagraphStyle("note", parent=base, textColor=colors.HexColor("#444444"))

    flow: list = [Paragraph(_xml_escape(title), h1)]
    for key, value in meta:
        flow.append(Paragraph(f"<b>{_xml_escape(key)}:</b> {_xml_escape(str(value))}", note))
    flow.append(Spacer(1, 8))

    data = [[_p(h, head) for h in headers]] + [[_p(row.get(c), base) for c in columns] for row in rows]
    table = Table(data, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEF7")),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.HexColor("#1F3B73")),
        ("GRID", (0, 1), (-1, -1), 0.25, colors.HexColor("#BBBBBB")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F7F9FC")]),
    ]))
    flow.append(table)

    def _footer(canvas, doc) -> None:
        canvas.saveState()
        canvas.setFont("DejaVu", 7)
        canvas.setFillColor(colors.grey)
        canvas.drawRightString(page[0] - 12 * mm, 8 * mm, f"TTPU · {doc.page}")
        canvas.restoreState()

    buf = io.BytesIO()
    SimpleDocTemplate(
        buf, pagesize=page, title=title, topMargin=14 * mm, bottomMargin=14 * mm,
        leftMargin=12 * mm, rightMargin=12 * mm,
    ).build(flow, onFirstPage=_footer, onLaterPages=_footer)
    return buf.getvalue()
