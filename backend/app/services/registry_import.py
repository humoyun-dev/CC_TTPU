"""Talabalar reestrini xodim yuklaydi — shablon, o'qish, ko'rib chiqish, yozish (qaror LH).

Faqat SHABLON qabul qilinadi (egasi, 2026-10-14): ustunlar SARLAVHADAN taniladi,
mazmundan emas. Dekanatning xom faylini mazmun bo'yicha o'qish serverdagi
`scripts/import_registry.py` da qoladi; ikkalasi ham `replace_snapshot` orqali yozadi.

Ikki bosqich: `preview` hech narsa yozmaydi va token beradi; import o'sha fayl va
token bilan keladi. Server oraliq holat saqlamaydi — fayl brauzerda turadi.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime

from app.core.i18n import t
from app.services.registry_service import is_valid_student_id, normalize_id, normalize_name

FIELDS = ("student_id_number", "full_name", "birth_date", "group_name", "course_year", "program_hint")
REQUIRED = ("student_id_number", "full_name")
MAX_ROWS = 20_000
MAX_ERRORS = 50          # javobda ko'rsatiladigan xatolar; jami soni alohida
_LIMITS = {"full_name": 200, "group_name": 50, "program_hint": 120}
_LANGS = ("uz", "ru", "en")


@dataclass
class RowError:
    row: int | None      # Excel qator raqami; fayl darajasidagi xato — None
    column: str | None   # FIELDS dan biri
    code: str            # `registry.err.<code>`


@dataclass
class Parsed:
    rows: list[dict] = field(default_factory=list)
    errors: list[RowError] = field(default_factory=list)
    collapsed: int = 0   # aynan takror qatorlar (bittalangan)
    sheet: str = ""


def _text(value) -> str:
    return "" if value is None else " ".join(str(value).split())


def _norm_header(value) -> str:
    """`"  Talaba ID * "` -> `"talaba id"`: `*` va bo'shliqlar xodim qo'lida o'zgaradi."""
    return " ".join(_text(value).replace("*", " ").split()).lower()


def _header(field_name: str, lang: str) -> str:
    label = t(f"registry.col.{field_name}", lang)
    return f"{label} *" if field_name in REQUIRED else label


def _columns(header: tuple) -> dict[str, int]:
    """Sarlavha qatori -> {maydon: ustun indeksi}. Sarlavha uch tilning istalganida."""
    known = {_norm_header(t(f"registry.col.{f}", lang)): f for f in FIELDS for lang in _LANGS}
    cols: dict[str, int] = {}
    for i, cell in enumerate(header):
        name = known.get(_norm_header(cell))
        if name and name not in cols:
            cols[name] = i
    return cols


_DMY = re.compile(r"^(\d{1,2})[./-](\d{1,2})[./-](\d{4})$")
_ISO = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")


def _birth(value) -> date | None:
    """Excel sanasi, `KK.OO.YYYY` yoki `YYYY-MM-DD`; 1950 … (joriy yil − 14)."""
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        d = value
    else:
        s = _text(value)
        dmy, iso = _DMY.match(s), _ISO.match(s)
        try:
            if dmy:
                d = date(int(dmy[3]), int(dmy[2]), int(dmy[1]))
            elif iso:
                d = date(int(iso[1]), int(iso[2]), int(iso[3]))
            else:
                return None
        except ValueError:          # 31.02.2004
            return None
    return d if 1950 <= d.year <= date.today().year - 14 else None


def _course(value) -> int | None:
    """`1`, `1.0`, `"1"` — Excel sonni float qilib beradi."""
    if isinstance(value, bool):
        return None
    try:
        n = float(_text(value).replace(",", "."))
    except ValueError:
        return None
    return int(n) if n.is_integer() and 1 <= n <= 6 else None


def _row(row: tuple, cols: dict[str, int], n: int) -> tuple[dict | None, list[RowError]]:
    def raw(name: str):
        i = cols.get(name)
        return row[i] if i is not None and i < len(row) else None

    errs: list[RowError] = []
    sid = _text(raw("student_id_number"))
    if not sid:
        errs.append(RowError(n, "student_id_number", "required"))
    elif not is_valid_student_id(sid):
        errs.append(RowError(n, "student_id_number", "bad_id"))
    name = normalize_name(_text(raw("full_name")))
    if not name:
        errs.append(RowError(n, "full_name", "required"))
    birth = course = None
    if _text(raw("birth_date")):
        birth = _birth(raw("birth_date"))
        if birth is None:
            errs.append(RowError(n, "birth_date", "bad_date"))
    if _text(raw("course_year")):
        course = _course(raw("course_year"))
        if course is None:
            errs.append(RowError(n, "course_year", "bad_course"))
    group = _text(raw("group_name")) or None
    program = _text(raw("program_hint")) or None
    for key, value in (("full_name", name), ("group_name", group), ("program_hint", program)):
        if value and len(value) > _LIMITS[key]:
            errs.append(RowError(n, key, "too_long"))
    if errs:
        return None, errs
    return {
        "student_id_number": normalize_id(sid), "full_name": name, "birth_date": birth,
        "group_name": group, "course_year": course, "program_hint": program,
    }, []


def parse(data: bytes) -> Parsed:
    """Shablonni o'qiydi va tekshiradi. Hech narsa yozmaydi."""
    import openpyxl

    out = Parsed()
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:  # BadZipFile, InvalidFileException, KeyError — hammasi "bu xlsx emas"
        out.errors.append(RowError(None, None, "not_xlsx"))
        return out
    try:
        ws = wb.worksheets[0]
        out.sheet = ws.title[:64]
        it = ws.iter_rows(values_only=True)
        cols = _columns(next(it, None) or ())
        missing = [f for f in REQUIRED if f not in cols]
        if missing:
            out.errors += [RowError(1, f, "missing_column") for f in missing]
            return out
        seen: set[tuple] = set()
        data_rows = 0
        for n, row in enumerate(it, start=2):
            if not any(_text(v) for v in row):
                continue            # Excel formatlangan bo'sh qatorlarni ham qaytaradi
            data_rows += 1
            if data_rows > MAX_ROWS:
                out.errors = [RowError(None, None, "too_many_rows")]
                out.rows = []
                return out
            entry, errs = _row(row, cols, n)
            if errs:
                out.errors += errs
                continue
            # Aynan takror (ID, ism, sana) — nusxa-ko'chirish xatosi: bittalanadi. Aks holda
            # haqiqiy talaba "bir nechta" holatiga tushib, tasdiqlanmay qolardi. Bitta ID'da
            # BOSHQA ism esa ikkala qator bilan qoladi (qaror HU).
            key = (entry["student_id_number"], entry["full_name"].lower(), entry["birth_date"])
            if key in seen:
                out.collapsed += 1
                continue
            seen.add(key)
            out.rows.append(entry)
        if not data_rows:
            out.errors.append(RowError(None, None, "no_rows"))
    finally:
        wb.close()
    return out


def build_template(lang: str) -> bytes:
    """Bo'sh shablon: 1-varaq — faqat sarlavha (namuna qator import qilinib ketardi), 2-varaq — izoh."""
    import openpyxl
    from openpyxl.styles import Font

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = t("registry.sheet.data", lang)[:31]
    ws.append([_header(f, lang) for f in FIELDS])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for col, width in zip("ABCDEF", (14, 42, 16, 12, 8, 36), strict=True):
        ws.column_dimensions[col].width = width
    guide = wb.create_sheet(t("registry.sheet.guide", lang)[:31])
    for f in FIELDS:
        guide.append([_header(f, lang), t(f"registry.hint.{f}", lang)])
    guide.append([])
    guide.append([t("registry.hint.full_list", lang)])
    guide.column_dimensions["A"].width = 24
    guide.column_dimensions["B"].width = 90
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
