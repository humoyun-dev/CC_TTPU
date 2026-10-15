"""Talabalar reestrini xodim yuklaydi — shablon, o'qish, ko'rib chiqish, yozish (qaror LH).

Faqat SHABLON qabul qilinadi (egasi, 2026-10-14): ustunlar SARLAVHADAN taniladi,
mazmundan emas. Dekanatning xom faylini mazmun bo'yicha o'qish serverdagi
`scripts/import_registry.py` da qoladi; ikkalasi ham `replace_snapshot` orqali yozadi.

Ikki bosqich: `preview` hech narsa yozmaydi va token beradi; import o'sha fayl va
token bilan keladi. Server oraliq holat saqlamaydi — fayl brauzerda turadi.
"""
from __future__ import annotations

import hashlib
import io
import re
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from sqlalchemy import func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.i18n import t
from app.models.registry import StudentRegistryEntry
from app.models.student import Student
from app.models.user import User
from app.services import registration_service, registry_service, student_service
from app.services.registry_service import _APOSTROPHES, is_valid_student_id, normalize_id, normalize_name

# Shablon (qaror LK, egasi 2026-10-15): Talaba ID, Ism, Familiya, Tug'ilgan sana (kun/oy/yil).
TEMPLATE_FIELDS = ("student_id_number", "first_name", "last_name", "birth_date")
# Faylda QABUL qilinadigan ustunlar: shablon + eski bitta "F.I.Sh." ustuni (LH shabloni) va
# ixtiyoriy guruh/kurs/yo'nalish — eski fayllar va qo'shimcha ma'lumot yo'qolmasin.
FIELDS = (*TEMPLATE_FIELDS, "full_name", "group_name", "course_year", "program_hint")
REQUIRED = ("student_id_number", "first_name", "last_name")   # shablonda `*` bilan
MAX_ROWS = 20_000
MAX_ERRORS = 50          # javobda ko'rsatiladigan xatolar; jami soni alohida
_LIMITS = {"first_name": 100, "last_name": 100, "full_name": 200, "group_name": 50, "program_hint": 120}
# Xodim sarlavhani o'zi yozadi: asosiy yorliqdan tashqari shu yozilishlar ham taniladi.
_ALIASES = {
    "first_name": ("ism", "ismi", "name", "first name", "firstname", "имя"),
    "last_name": ("familiya", "familya", "familiyasi", "surname", "last name", "lastname", "фамилия"),
    "birth_date": ("tug'ilgan sana", "tug'ilgan kun", "tug'ilgan sanasi", "birth date", "date of birth",
                   "birthday", "дата рождения"),
}
_LANGS = ("uz", "ru", "en")
# Reestr importi uchun `pg_advisory_xact_lock` kaliti: ikki xodim (yoki xodim va CLI)
# bir vaqtda yuklasa, ikkinchisi birinchisi tugashini kutadi va tokeni eskiradi.
LOCK_KEY = 7_265_657_301
# Odatdagi yillik almashinuv ~25% (bitta kurs bitiradi, yangisi keladi). Undan ancha
# ko'p chiqib ketish — ko'pincha qisman fayl: xodim aniq tasdiqlashi kerak.
DROP_LIMIT = 0.40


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
    ignored: list[str] = field(default_factory=list)   # tanilmagan sarlavhalar


def _text(value) -> str:
    return "" if value is None else " ".join(str(value).split())


def _norm_header(value) -> str:
    """`"  Tugʻilgan sana * "` -> `"tugilgansana"`: `*`, bo'shliq, nuqta va apostrof turlari
    (`'`, `ʻ`, `’`) xodim qo'lida va Excel'da o'zgaradi — solishtirishda ular yo'q. Aks holda
    ixtiyoriy ustun (sana) JIMGINA tushib qolardi va hamma ID + ism bo'yicha tasdiqlanardi."""
    return re.sub(r"[\W_]+", "", _text(value).translate(_APOSTROPHES).lower())


def _header(field_name: str, lang: str) -> str:
    label = t(f"registry.col.{field_name}", lang)
    return f"{label} *" if field_name in REQUIRED else label


def _columns(header: tuple) -> tuple[dict[str, int], list[str]]:
    """Sarlavha qatori -> ({maydon: ustun indeksi}, tanilmagan sarlavhalar).

    Sarlavha uch tilning istalganida. Tanilmagan (yoki takror) sarlavha ko'rib chiqishda
    KO'RSATILADI — xodim ustun nega hisobga olinmaganini ko'radi.
    """
    known = {_norm_header(t(f"registry.col.{f}", lang)): f for f in FIELDS for lang in _LANGS}
    for f, names in _ALIASES.items():
        known.update({_norm_header(a): f for a in names})
    cols: dict[str, int] = {}
    ignored: list[str] = []
    for i, cell in enumerate(header):
        if not _text(cell):
            continue
        name = known.get(_norm_header(cell))
        if name and name not in cols:
            cols[name] = i
        else:
            ignored.append(_text(cell))
    return cols, ignored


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
    if "first_name" in cols and "last_name" in cols:
        first, last = normalize_name(_text(raw("first_name"))), normalize_name(_text(raw("last_name")))
        if not first:
            errs.append(RowError(n, "first_name", "required"))
        if not last:
            errs.append(RowError(n, "last_name", "required"))
        # Reestrda "FAMILIYA ISM" tartibi (dekanat fayli kabi); moslashtirish tartibga bog'liq emas.
        name = f"{last} {first}".strip()
        parts = (("first_name", first), ("last_name", last))
    else:                      # eski bitta "F.I.Sh." ustuni
        name = normalize_name(_text(raw("full_name")))
        if not name:
            errs.append(RowError(n, "full_name", "required"))
        parts = (("full_name", name),)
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
    for key, value in (*parts, ("group_name", group), ("program_hint", program)):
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
        cols, out.ignored = _columns(next(it, None) or ())
        # Ism va familiya YOKI eski bitta F.I.Sh. ustuni kerak.
        missing = [] if "student_id_number" in cols else ["student_id_number"]
        if "full_name" not in cols:
            missing += [f for f in ("first_name", "last_name") if f not in cols]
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
    ws.append([_header(f, lang) for f in TEMPLATE_FIELDS])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for col, width in zip("ABCD", (16, 22, 22, 28), strict=True):
        ws.column_dimensions[col].width = width
    # ID va sana ustuni MATN formatida: aks holda Excel "03/04/2004" ni (kompyuter tiliga qarab)
    # kun/oyi almashgan sanaga aylantirib, jimgina boshqa tug'ilgan kun yozardi.
    ws.column_dimensions["A"].number_format = "@"
    ws.column_dimensions["D"].number_format = "@"
    ws.freeze_panes = "A2"
    guide = wb.create_sheet(t("registry.sheet.guide", lang)[:31])
    for f in TEMPLATE_FIELDS:
        guide.append([_header(f, lang), t(f"registry.hint.{f}", lang)])
    guide.append([])
    guide.append([t("registry.hint.optional_columns", lang)])
    guide.append([t("registry.hint.full_list", lang)])
    guide.column_dimensions["A"].width = 24
    guide.column_dimensions["B"].width = 90
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


async def registry_version(db: AsyncSession) -> str:
    """Faol reestrning versiyasi — faol `import_batch` lar xeshi (bo'sh reestr — "empty")."""
    batches = sorted(str(b) for b in (await db.execute(
        select(StudentRegistryEntry.import_batch)
        .where(StudentRegistryEntry.is_active.is_(True)).distinct()
    )).scalars())
    return hashlib.sha256(",".join(batches).encode()).hexdigest() if batches else "empty"


def make_token(data: bytes, version: str) -> str:
    """Fayl + reestr versiyasi: tekshirilgan fayl aynan yoziladi va oradagi import sezildi."""
    return hashlib.sha256(hashlib.sha256(data).digest() + version.encode()).hexdigest()


async def lock(db: AsyncSession) -> None:
    await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": LOCK_KEY})


def _error_out(e: RowError, lang: str) -> dict:
    return {
        "row": e.row,
        "column": t(f"registry.col.{e.column}", lang) if e.column else None,
        "message": t(f"registry.err.{e.code}", lang),
    }


async def preview(db: AsyncSession, parsed: Parsed, data: bytes, lang: str) -> dict:
    """Nima o'zgarishini hisoblaydi. HECH NARSA YOZMAYDI.

    `will_verify` — `registry_service.match` bilan, `replace_snapshot` dagi
    `lookup` ham aynan shu qoida: ko'rsatilgan ro'yxat importda tasdiqlanadi.
    """
    out: dict = {
        "token": make_token(data, await registry_version(db)),
        "errors": [_error_out(e, lang) for e in parsed.errors[:MAX_ERRORS]],
        "error_total": len(parsed.errors),
        "ignored_columns": parsed.ignored,
        "rows": None, "current_active": None, "new_ids": None, "deactivated": None,
        "large_drop": None, "will_verify": None, "verified_missing": None, "warnings": None,
    }
    if parsed.errors:
        return out
    by_id: dict[str, list[StudentRegistryEntry]] = defaultdict(list)
    for r in parsed.rows:
        by_id[r["student_id_number"]].append(StudentRegistryEntry(**r))   # bazaga qo'shilmaydi
    active = StudentRegistryEntry.is_active.is_(True)
    current = await db.scalar(select(func.count()).select_from(StudentRegistryEntry).where(active))
    active_ids = set((await db.execute(
        select(StudentRegistryEntry.student_id_number).where(active).distinct())).scalars())
    gone = active_ids - by_id.keys()
    live = Student.archived_at.is_(None)
    will_verify = []
    for sid, number, first, last, birth in (await db.execute(
        select(Student.id, Student.student_id_number, Student.first_name, Student.last_name,
               Student.birth_date).where(Student.registry_matched_at.is_(None), live)
    )).all():
        m = registry_service.match(by_id.get(normalize_id(number), []),
                                   first_name=first, last_name=last, birth_date=birth)
        if m.verified:
            will_verify.append({"student_id": str(sid), "student_id_number": number,
                                "full_name": f"{last} {first}".strip()})
    verified_numbers = (await db.execute(
        select(Student.student_id_number).where(Student.registry_matched_at.is_not(None), live))).scalars()
    dups = sorted(k for k, v in by_id.items() if len(v) > 1)
    out.update(
        rows=len(parsed.rows),
        current_active=current,
        new_ids=len(by_id.keys() - active_ids),
        deactivated=len(gone),
        large_drop=bool(active_ids) and len(gone) / len(active_ids) > DROP_LIMIT,
        will_verify=will_verify,
        verified_missing=sum(1 for n in verified_numbers if normalize_id(n) not in by_id),
        warnings={
            "duplicate_ids": dups[:MAX_ERRORS], "duplicate_total": len(dups),
            "collapsed": parsed.collapsed,
            "without_birth_date": sum(1 for r in parsed.rows if r["birth_date"] is None),
        },
    )
    return out


async def replace_snapshot(
    db: AsyncSession, rows: list[dict], *, source_file: str, actor: User | None, ip: str | None = None
) -> dict:
    """Reestrni almashtiradi — web import ham, CLI skript ham. Commit CHAQIRUVCHIDA.

    Eski qatorlar O'CHIRILMAYDI, nofaol bo'ladi: chetlatilgan talabaning izi qoladi.
    Bitta tranzaksiya: nofaollashtirish va qo'shish orasida ro'yxatdan o'tgan talaba
    bo'sh reestrni ko'rmasin. Tasdiqlanmaganlar qayta solishtiriladi; YANGI tasdiqlangan
    talabaga "tasdiqlandingiz" (jurnal + bot). Tasdiqlanmaganlarga ommaviy xabar YO'Q
    (egasi, 2026-10-14). Tasdiqlangan talabadan tasdiq OLINMAYDI.
    """
    batch = uuid.uuid4()
    archived = (await db.execute(
        update(StudentRegistryEntry).where(StudentRegistryEntry.is_active.is_(True))
        .values(is_active=False, updated_at=datetime.now(UTC))
    )).rowcount
    if rows:
        await db.execute(insert(StudentRegistryEntry),
                         [r | {"import_batch": batch, "source_file": source_file[:255]} for r in rows])
    verified = 0
    students = (await db.execute(select(Student).where(
        Student.registry_matched_at.is_(None), Student.archived_at.is_(None)))).scalars().all()
    for st in students:
        m = await registry_service.lookup(
            db, st.student_id_number,
            first_name=st.first_name, last_name=st.last_name, birth_date=st.birth_date,
        )
        if m.verified:
            student_service.apply_registry_match(st, m)
            await registration_service.announce_verified(
                db, st, actor=actor, ip=ip, meta={"via": "registry_import", "batch": str(batch)})
            verified += 1
    await db.flush()
    return {"batch": str(batch), "inserted": len(rows), "archived": archived, "verified": verified}
