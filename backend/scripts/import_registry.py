"""Dekanat Excel'idan talabalar reestrini import qilish (migratsiya 0016).

    python -m scripts.import_registry "/path/All Students (12).xlsx"           # QURUQ ISH
    python -m scripts.import_registry "/path/All Students (12).xlsx" --apply   # yozish

STANDART — QURUQ ISH. `--apply` berilmasa hech narsa yozilmaydi: skript
har varaq uchun QAYSI USTUNNI nima deb tushunganini va uchta namuna qatorni
chiqaradi. Bu ko'z bilan tekshirish MAJBURIY qadam, sababi pastda.

USTUNLAR MAZMUNI BO'YICHA TOPILADI, sarlavha yoki varaq nomi bo'yicha emas.
Sababi faylning o'zida: sarlavhalar ishlamaydi (`'F'`, `'qam'`, bo'sh),
varaq nomlariga yil yozilgan (`ALL 2025-2026`, `Tiklash (2526)`, `2627`),
ya'ni keyingi yil fayli boshqacha nomlanadi. Nomga bog'langan jadval har
yil buzilardi. Mazmun bo'yicha topish esa chalg'ishi mumkin — shuning
uchun quruq ish natijasi operatorga KO'RSATILADI.

MAXFIYLIK: faylda pasport, JSHSHIR va telefon ham bor — ULAR IMPORT
QILINMAYDI. "Bu odam talabami?" savoliga ular kerak emas (reja §13 ma'lumot
minimizatsiyasi). Tug'ilgan sana 0022 dan beri OLINADI: egasi tasdiqlashni
ID + ism + sana bo'yicha qilishni talab qildi — sana aynan shu savolga kerak.
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import re
import sys
import uuid
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import insert, select, text, update

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.registry import StudentRegistryEntry
from app.models.student import Student
from app.services import registry_service, student_service
from app.services.registry_service import normalize_id, normalize_name

# Talaba ID: harf prefiksi + raqam (`U14088`, `ADN17002`, `BMN17124`).
_ID_RE = re.compile(r"^[A-Z]{1,5}\d{3,7}$")
# Guruh: `IT1-22`, `AD-22`, `ADN1-25`, ba'zan faqat `AD`. ID bilan
# KESISHMAYDI: guruhda kamida 2 harf va ko'pi bilan 2 raqam bor.
_GROUP_RE = re.compile(r"^[A-Z]{2,4}\d{0,2}(-\d{1,2})?$")
_DIGIT = re.compile(r"\d")

# Ustunni aniqlash uchun shuncha qator yetadi (varaqlar 3000 qatorgacha).
_SAMPLE = 200


def _cell(value) -> str:
    """Katakni matnga aylantiradi. `None` -> `""`."""
    return "" if value is None else re.sub(r"\s+", " ", str(value)).strip()


def _fraction(values: list[str], test) -> float:
    return sum(1 for v in values if test(v)) / len(values) if values else 0.0


def _detect(rows: list[tuple]) -> dict[str, int | None]:
    """Varaqdagi ustunlarni MAZMUNI bo'yicha topadi.

    Har ustun uchun to'ldirilgan kataklar olinadi va tekshiriladi:

    id      — ID shakliga mos ulush eng katta ustun (>= 0.6). Eng ishonchli
              belgi, shuning uchun BIRINCHI topiladi: qolgan qoidalar undan
              o'ngdagi ustunlarni ko'radi (chapda qator raqami `№` turadi va
              u kichik varaqlarda kursga o'xshab ketadi).
    ism     — RAQAMSIZ, kamida ikki so'zli matn ustunlari orasidan
              QAYTARILMASLIGI eng yuqori bo'lgani. Raqam sharti pasport
              (`AD 7744441`) va telefonni chiqaradi; qaytarilmaslik sharti
              yo'nalish nomini (918 qatorda ~10 xil qiymat) chiqaradi.
              Ism ustunini ism BO'LAGI bilan almashtirmaslik uchun ikki so'z
              sharti kerak: bir varaqda familiya, ism va to'liq ism uchta
              alohida ustunda turadi.
    yo'nalish — shu ro'yxatdagi IKKINCHI eng yaxshi ustun, agar u ANIQ
              kategoriya bo'lsa (qaytarilmaslik < 0.2). Faqat bitta varaqda
              bor; topilmasa `None`.
    guruh   — guruh shakliga mos, ID'dan o'ngdagi ENG CHAPDAGI ustun. Eng
              chapdagi ATAYLAB: bitta varaqda guruhga o'xshash yordamchi
              ustun ham bor, lekin u o'ng chekkada turadi.
    kurs    — 1..6 oralig'idagi butun son, ID'dan o'ngdagi eng chapdagi.
    """
    width = max((len(r) for r in rows), default=0)
    cols: dict[int, list[str]] = {}
    for c in range(width):
        vals = [_cell(r[c]) for r in rows if c < len(r)]
        vals = [v for v in vals if v]
        if vals:
            cols[c] = vals

    def ratio(c: int) -> float:
        return len({v.upper() for v in cols[c]}) / len(cols[c])

    id_scores = {c: _fraction(v, lambda x: bool(_ID_RE.match(normalize_id(x)))) for c, v in cols.items()}
    id_col = max(id_scores, key=lambda c: id_scores[c], default=None)
    if id_col is None or id_scores[id_col] < 0.6:
        return {"id": None}

    # Qolgan ustunlar FAQAT ma'lumot qatorlarida (ID'si haqiqiy) o'lchanadi.
    # Aks holda sarlavha ("Kurs", "Tug'ilgan sana") ham ulushga kirardi:
    # olti qatorli varaqda kurs 6/7 = 0.86 < 0.9 bo'lib topilmasdi, uch
    # qatorlida esa tug'ilgan sana (0.75 < 0.8) — o'sha talabalar sana
    # bo'yicha tasdiqlanmay qolardi. Katta varaqda sarlavha sezilmaydi,
    # kichigida esa hal qiluvchi.
    rows = [
        r for r in rows
        if id_col < len(r) and _ID_RE.match(normalize_id(_cell(r[id_col])))
    ]
    cols = {}
    for c in range(width):
        vals = [v for v in (_cell(r[c]) for r in rows if c < len(r)) if v]
        if vals:
            cols[c] = vals

    names = sorted(
        (
            c for c, v in cols.items()
            if c != id_col
            and _fraction(v, lambda x: not _DIGIT.search(x)) >= 0.9
            and sum(len(x.split()) for x in v) / len(v) >= 2
        ),
        key=ratio,
        reverse=True,
    )
    # Kategoriya ustuni ismga NISBATAN solishtiriladi, mutlaq chegara bilan
    # emas: kichik varaqda (oltita qator, ikki yo'nalish) har qanday mutlaq
    # chegara noto'g'ri ishlaydi. Ikki HAQIQIY ism ustunining qaytarilmasligi
    # esa bir-biriga yaqin bo'ladi va bu shart ularni ajratmaydi.
    program = (
        names[1] if len(names) > 1 and ratio(names[1]) < 0.5 * ratio(names[0]) else None
    )

    right = sorted(c for c in cols if c > id_col)
    group = next(
        (c for c in right if _fraction(cols[c], lambda x: bool(_GROUP_RE.match(x.upper()))) >= 0.8),
        None,
    )
    year = next(
        (c for c in right if _fraction(cols[c], _is_year) >= 0.9),
        None,
    )
    # Tug'ilgan sana — to'ldirilgan kataklarining 80%+ sana bo'lgan ustun.
    # Faqat asosiy varaqda bor; topilmasa sana solishtirilmaydi.
    raw_cols: dict[int, list] = {}
    for r in rows:
        for c, v in enumerate(r):
            if v is not None and _cell(v):
                raw_cols.setdefault(c, []).append(v)
    birth = next(
        (c for c in sorted(raw_cols) if c != id_col and _fraction(raw_cols[c], lambda x: _birth(x) is not None) >= 0.8),
        None,
    )
    return {
        "id": id_col,
        "birth": birth,
        "name": names[0] if names else None,
        "group": group,
        "year": year,
        "program": program,
    }


_DMY = re.compile(r"^(\d{1,2})[./-](\d{1,2})[./-]((?:19|20)\d\d)$")


def _birth(value) -> date | None:
    """Tug'ilgan sana: Excel sanasi yoki `KK.OO.YYYY` matni; 1950–2015 oralig'i."""
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value if 1950 <= value.year <= 2015 else None
    m = _DMY.match(_cell(value))
    if not m:
        return None
    try:
        parsed = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None
    return parsed if 1950 <= parsed.year <= 2015 else None


def _is_year(value: str) -> bool:
    try:
        n = int(float(value))
    except ValueError:
        return False
    return 1 <= n <= 6


def read_workbook(path: Path) -> tuple[list[dict], dict[str, dict]]:
    """Faylni o'qiydi. `(qatorlar, varaqlar hisoboti)` qaytaradi.

    Import qatori: `student_id_number` (normallashtirilgan), `full_name`,
    `group_name`, `course_year`, `program_hint`, `source_sheet`.
    """
    import openpyxl  # faqat SHU skript uchun bog'liqlik

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out: list[dict] = []
    report: dict[str, dict] = {}
    try:
        for ws in wb.worksheets:
            rows = [r for r in ws.iter_rows(values_only=True) if any(c is not None for c in r)]
            cmap = _detect(rows[:_SAMPLE])
            info = {"cols": cmap, "rows": len(rows), "ok": 0, "skip": collections.Counter(), "samples": []}
            report[ws.title] = info
            if cmap.get("id") is None or cmap.get("name") is None:
                info["skip"]["ustunlar topilmadi"] = len(rows)
                continue
            for row in rows:
                def col(key: str) -> str:
                    c = cmap.get(key)
                    return _cell(row[c]) if c is not None and c < len(row) else ""

                sid = normalize_id(col("id"))
                name = normalize_name(col("name"))
                # Sarlavha qatori ham shu yerdan o'tadi va ID shartida
                # yiqiladi — alohida "sarlavhani tashla" mantiqi kerak emas.
                if not sid or not name:
                    info["skip"]["ID yoki ism yo'q"] += 1
                    continue
                if not _ID_RE.match(sid):
                    # Manba faylda uchraydi: `'0'`, ID ustuniga tushib
                    # qolgan familiya. Bunday qator reestrga YARAMAYDI.
                    info["skip"][f"ID shakli buzuq ({sid[:12]})"] += 1
                    continue
                entry = {
                    "student_id_number": sid,
                    "full_name": name,
                    "group_name": col("group")[:50] or None,
                    "course_year": int(float(col("year"))) if _is_year(col("year")) else None,
                    "program_hint": col("program")[:120] or None,
                    "birth_date": (
                        _birth(row[cmap["birth"]])
                        if cmap.get("birth") is not None and cmap["birth"] < len(row) else None
                    ),
                    "source_sheet": ws.title[:64],
                }
                out.append(entry)
                info["ok"] += 1
                if len(info["samples"]) < 3:
                    info["samples"].append(entry)
    finally:
        wb.close()
    return out, report


def dedupe(entries: list[dict], report: dict[str, dict]) -> tuple[list[dict], list[str]]:
    """Bitta ID bir necha varaqda uchrasa — ENG KATTA varaqdagisi qoladi.

    NEGA ENG KATTA: eng ko'p qatorli varaq — asosiy ro'yxat, qolganlari
    undan olingan kesmalar (qarzdorlar, tiklanayotganlar). Kesmalarda
    xato ko'p: bitta ID bir varaqda `Murodov`, boshqasida `Xojimurodov`
    bo'lib chiqdi.

    Ismni SOLISHTIRMAYMIZ: bir xil talaba turli varaqlarda lotin va kirill
    yozuvida, turli apostrof bilan yozilgan (`O'G'LI` / `O‘G‘LI`). Ismga
    tayansak bu yozuv farqlari "ikki xil odam" bo'lib ko'rinardi va
    HAQIQIY talabani tasdiqlab bo'lmasdi.

    Bitta VARAQ ichidagi takror esa SAQLANADI: u haqiqatan ikki xil odam
    bitta ID bilan yurganini bildiradi (`U13045`) va izlash "bir nechta"
    javobini berib, tasdiqlashni xodimga qoldiradi.
    """
    weight = {name: info["rows"] for name, info in report.items()}
    best: dict[str, str] = {}
    for e in entries:
        sid, sheet = e["student_id_number"], e["source_sheet"]
        if sid not in best or weight.get(sheet, 0) > weight.get(best[sid], 0):
            best[sid] = sheet
    kept = [e for e in entries if e["source_sheet"] == best[e["student_id_number"]]]
    counts = collections.Counter(e["student_id_number"] for e in kept)
    return kept, sorted(sid for sid, n in counts.items() if n > 1)


# ALLAQACHON ro'yxatdan o'tgan talabalarni ham tekshiradi. Kerak, chunki
# `onboard()` dagi tekshiruv faqat YANGI talabaga ishlaydi: reestr paydo
# bo'lishidan oldin kirganlar aks holda abadiy "tasdiqlanmagan" bo'lib
# qolardi. Shu yerda — chunki reestr har importda o'zgaradi, ya'ni qayta
# solishtirishning to'g'ri payti shu.
#
# Teskari yo'nalish YO'Q: qatori nofaol bo'lgan talabadan tasdiqni OLMAYMIZ.
# Bitirgan talaba yangi ro'yxatda bo'lmaydi, lekin u talaba bo'lgan.
# Import PAYTIDA mos kelmagan talabalarga xabar. Kerak, chunki reestr bo'sh
# bo'lganda ro'yxatdan o'tgan talabaga hech narsa aytilmagan (o'sha paytda
# solishtiradigan narsa yo'q edi). Import bo'lgach u to'satdan ariza bera
# olmay qoladi va SABABINI bilmasdi.
#
# `dedup_key` talaba bo'yicha — allaqachon xabar olganlarga TAKRORLANMAYDI,
# ya'ni har importda qayta yozish xavfsiz.
_NOTIFY_UNMATCHED = text(
    """INSERT INTO notification_outbox
           (channel, recipient_user_id, template_key, payload, language, dedup_key)
       SELECT CASE WHEN u.telegram_id IS NOT NULL THEN 'TELEGRAM' ELSE 'EMAIL' END
                ::notification_channel_enum,
              u.id, 'notify.registry_unverified',
              jsonb_build_object('office', CAST(:office AS text)),
              -- Kalit BO'LAKLAB yig'iladi. Yaxlit yozilsa, ikki nuqtadan
              -- keyingi so'zni SQLAlchemy bog'lanish parametri deb o'qiydi
              -- va so'rov yiqiladi (izohda ham shunday).
              u.language, 'registry:' || s.id::text || ':' || 'unverified'
         FROM students s
         JOIN users u ON u.id = s.user_id
        WHERE s.registry_matched_at IS NULL
          AND s.archived_at IS NULL
          -- Kanalsiz hisobga yozmaymiz: u navbatda abadiy qolardi.
          AND (u.telegram_id IS NOT NULL OR u.corporate_email IS NOT NULL)
       ON CONFLICT (dedup_key) DO NOTHING"""
)


async def _backfill(db) -> int:
    """Import OLDIN ro'yxatdan o'tgan talabalarni yangi reestr bilan solishtiradi.

    `registry_service.lookup` ORQALI, SQL bilan emas: tasdiq ID + ism + sana
    bo'yicha (0022), ism solishtirish esa tartibsiz so'z to'plami — SQL'da
    qayta yozilsa ikki qoida vaqt o'tib bir-biridan uzoqlashardi.
    """
    students = (
        await db.execute(
            select(Student).where(
                Student.registry_matched_at.is_(None), Student.archived_at.is_(None)
            )
        )
    ).scalars().all()
    matched = 0
    for st in students:
        m = await registry_service.lookup(
            db, st.student_id_number,
            first_name=st.first_name, last_name=st.last_name, birth_date=st.birth_date,
        )
        if m.verified:
            student_service.apply_registry_match(st, m)
            matched += 1
    await db.flush()
    return matched


async def write(entries: list[dict], source_file: str) -> dict:
    """Snapshotni yozadi: eskisi NOFAOL bo'ladi, yangisi qo'shiladi.

    O'CHIRMAYMIZ: chetlatilgan talabaning qatori `is_active=false` bo'lib
    qoladi va "nega tasdiqlanmadi?" savoliga javob bo'ladi. Qator
    `students.registry_entry_id` dan havola olgan bo'lishi ham mumkin.

    BITTA TRANZAKSIYA: nofaollashtirish va qo'shish bo'linsa, orasida
    ro'yxatdan o'tgan talaba BO'SH reestrni ko'rib tasdiqlanmasdi.
    """
    batch = uuid.uuid4()
    rows = [e | {"import_batch": batch, "source_file": source_file} for e in entries]
    async with AsyncSessionLocal() as db:
        res = await db.execute(
            update(StudentRegistryEntry)
            .where(StudentRegistryEntry.is_active.is_(True))
            .values(is_active=False, updated_at=datetime.now(UTC))
        )
        await db.execute(insert(StudentRegistryEntry), rows)
        matched = await _backfill(db)
        notified = (
            await db.execute(
                _NOTIFY_UNMATCHED,
                {"office": settings.REGISTRY_VERIFY_OFFICE},
            )
        ).rowcount
        await db.commit()
    return {
        "batch": batch,
        "archived": res.rowcount,
        "inserted": len(rows),
        "matched": matched,
        "notified": notified,
    }


def _print_report(report: dict[str, dict], kept: int, dups: list[str]) -> None:
    for sheet, info in report.items():
        cmap = info["cols"]
        shape = ", ".join(f"{k}={v}" for k, v in cmap.items() if v is not None)
        print(f"\n{sheet!r}  ({info['rows']} qator)")
        print(f"  ustunlar: {shape or 'TOPILMADI'}")
        print(f"  qabul: {info['ok']}")
        for reason, n in info["skip"].most_common(5):
            print(f"  tashlandi: {n:5} — {reason}")
        for s in info["samples"]:
            print(f"    · {s['student_id_number']:10} {s['full_name'][:34]:34} "
                  f"{s['group_name'] or '-':8} {s['course_year'] or '-'}")
    print(f"\nvaraqlardan jami: {sum(i['ok'] for i in report.values())}")
    print(f"takroriy ID olib tashlangandan keyin: {kept}")
    if dups:
        # TO'XTATMAYDI: bu manba faylining xatosi va uni reestr ROST
        # ko'rsatishi kerak. Shu ID'li talabalar tasdiqlanmaydi.
        print(f"BITTA ID IKKI XIL ODAMDA ({len(dups)}): {', '.join(dups)}")
        print("  -> ular avtomatik TASDIQLANMAYDI (izlash 'bir nechta' beradi)")


async def main() -> int:
    ap = argparse.ArgumentParser(description="Talabalar reestrini Excel'dan import qilish")
    ap.add_argument("path", help="dekanat Excel fayli (.xlsx)")
    ap.add_argument("--apply", action="store_true", help="haqiqatan yozish")
    args = ap.parse_args()

    path = Path(args.path)
    if not path.is_file():
        print(f"fayl topilmadi: {path}", file=sys.stderr)
        return 1

    entries, report = read_workbook(path)
    kept, dups = dedupe(entries, report)
    _print_report(report, len(kept), dups)

    if not kept:
        print("\nyoziladigan qator yo'q", file=sys.stderr)
        return 1
    if not args.apply:
        print("\nQURUQ ISH — hech narsa yozilmadi. Ustunlarni tekshirib, --apply bering.")
        return 0

    result = await write(kept, path.name[:255])
    print(f"\nYOZILDI: {result['inserted']} qator, partiya {result['batch']}")
    print(f"eski qatorlar nofaol qilindi: {result['archived']}")
    print(f"mavjud talabalardan tasdiqlandi: {result['matched']}")
    print(f"tasdiqlanmaganlarga xabar qo'yildi: {result['notified']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
