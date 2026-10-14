# Xodim reestrni shablon bilan yuklaydi — amalga oshirish rejasi

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Koordinator va bo'lim rahbari admin panelda dekanat ro'yxatini shablon bilan yuklaydi: avval ko'rib chiqadi (xatolar, kim tasdiqlanadi, nechta ID chiqadi), keyin bitta tranzaksiyada reestrni almashtiradi.

**Architecture:** `registry_service.match()` — moslash qoidasi sof funksiya (lookup ham, ko'rib chiqish ham). Yangi `services/registry_import.py`: shablon, `parse`, `preview`, `lock`, `replace_snapshot`. Yangi `endpoints/registry.py` (`/admin/registry`: holat, shablon, preview, import). Token = sha256(fayl xeshi + faol `import_batch` lar xeshi) — server oraliq holat saqlamaydi. CLI skript ham `replace_snapshot` orqali yozadi. Admin: `pages/Registry.tsx`.

**Tech Stack:** FastAPI, async SQLAlchemy 2.0, PostgreSQL 16 (`pg_advisory_xact_lock`), openpyxl 3.1.5 (allaqachon `requirements.txt` da), React 19 + Vite (admin).

**Spec:** `docs/superpowers/specs/2026-10-14-reestr-yuklash-design.md` (qaror LH)

## Global Constraints

- Kod izohlari, hujjatlar, commit va UI matni **o'zbekcha**; commit: `feat(reestr): … (qaror LH)`.
- Backend `app/locales/{uz,ru,en}.json`: kalitlar uch tilda bir xil; qiymatlarda 3+ katta lotin harfli so'z (`XLSX`, `BUTUN`) va 2+ katta kirill harfli so'z (`ФИО`) YO'Q — `test_m41::test_student_texts_are_polite_and_translated` (ruxsat: `YYYY`, `ГГГГ`, `ММ`, `ДД`, `МБ`, `PDF`, `GPA`…). Ruscha F.I.Sh. — "Фамилия, имя, отчество".
- Admin `src/locales/{uz,ru,en}.json`: kalitlar paritet (`npm run build` → `check:locales`); interpolatsiya `{{n}}`.
- Yangi `Perm` `MATRIX` da ham bo'lishi shart (`test_m9`: `set(MATRIX) == set(Perm)`); `SUPER_ADMIN` biznes ruxsat olmaydi.
- Talabalarga xabar faqat outbox orqali (`registration_service.announce_verified`); tasdiqlanmaganlarga ommaviy xabar YO'Q.
- Migratsiya va yangi bog'liqlik YO'Q. Testlar haqiqiy AI chaqirmaydi (yangi modul `get_ai_provider` ni import qilmaydi).
- Reestr testlarda UMUMIY jadval: har bir to'liq almashtiruvchi test `registry_guard` fiksturasidan foydalanadi (asl faol qatorlarni tiklaydi).

## Ishga tushirish

Ishchi mashinada `savdochi` konteynerlari 6379/8000 ni band qilgan — override bilan:

```bash
cd backend
printf 'services:\n  redis:\n    ports: !reset []\n  api:\n    ports: !reset []\n' > "$SCRATCH/ttpu-override.yml"   # SCRATCH — vaqtinchalik papka
docker compose -f docker-compose.yml -f "$SCRATCH/ttpu-override.yml" up -d db redis api
docker compose exec -T api python -m pytest -q tests/test_m60.py
docker compose exec -T api ruff check app tests scripts main.py
```

## Review Focus

1. **Excel katakni o'zicha o'zgartiradi** — sana haqiqiy Excel sanasi yoki `17.05.2004` matni, kurs `2.0` (son) yoki `"3"` (matn) bo'lib keladi; ikkalasi ham qabul qilinadi → 2-vazifa `test_cell_shapes_excel_actually_produces`.
2. **Sarlavha xodim qo'lida o'zgaradi** — `*` olib tashlangan, chetida bo'shliq, boshqa tilda, ustunlar tartibi boshqa → baribir taniladi → 2-vazifa `test_headers_any_language_and_order`.
3. **O'rtada va oxirida bo'sh qatorlar** (Excel formatlangan bo'sh qatorlarni ham qaytaradi) — jim o'tkaziladi, "qator yo'q" xatosi chiqmaydi → 2-vazifa `test_cell_shapes_excel_actually_produces`.
4. **Xodim o'sha faylni ikkinchi marta yuklaydi** — eski token 409 beradi (reestr versiyasi o'zgardi), yangi ko'rib chiqishda 0 yangi / 0 chiqadi, import ishlaydi → 4-vazifa `test_http_flow_token_and_reupload`.
5. **Talaba ID'ni boshqa yozilishda kiritgan** (`m60-<tag>-2`, reestrda `M60<TAG>2`) — ko'rib chiqishda ham, importda ham tasdiqlanadi → 3-vazifa `test_preview_equals_import_and_only_new_verified_get_message`.

---

### Task 1: Moslash qoidasi — `registry_service.match()`

**Files:**
- Modify: `backend/app/services/registry_service.py` (`lookup` tanasi → `match`)
- Create: `backend/tests/test_m60.py`

**Interfaces:**
- Produces: `registry_service.match(rows: Sequence[StudentRegistryEntry], *, first_name: str | None = None, last_name: str | None = None, birth_date: date | None = None) -> RegistryMatch` — sof funksiya (DB'siz); `lookup` = faol qatorlarni olish + `match`.

- [ ] **Step 1: Test faylini yaratish va muvaffaqiyatsiz testni yozish**

`backend/tests/test_m60.py`:

```python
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
```

- [ ] **Step 2: Muvaffaqiyatsizligini tekshirish**

Run: `docker compose exec -T api python -m pytest -q tests/test_m60.py -k match_rules`
Expected: FAIL — `ImportError: cannot import name 'match'`

- [ ] **Step 3: `match` ni ajratish**

`backend/app/services/registry_service.py`: `from dataclasses import dataclass` qatoridan keyin `from collections.abc import Sequence` qo'shing. `lookup` dan OLDIN:

```python
def match(
    rows: Sequence[StudentRegistryEntry],
    *,
    first_name: str | None = None,
    last_name: str | None = None,
    birth_date: date | None = None,
) -> RegistryMatch:
    """Bitta ID'ning faol qatorlari bo'yicha qaror (ID + ism + sana, qaror KG).

    SOF funksiya: `lookup` ham, reestr importining ko'rib chiqishi ham (qaror LH)
    SHU qoidadan o'tadi — xodimga "tasdiqlanadi" deb ko'rsatilgan talaba importda
    aynan tasdiqlanadi, ikki joyda yozilgan qoida vaqt o'tib ajralib ketmaydi.
    """
    if not rows:
        return RegistryMatch()
    if len(rows) > 1:
        return RegistryMatch(ambiguous=True)
    entry = rows[0]
    if first_name and last_name and not name_matches(entry.full_name, first_name, last_name):
        return RegistryMatch(entry=entry, mismatch="name")
    # Reestrda sana BOR bo'lsa, u BERILISHI shart. Ilgari `birth_date and ...`
    # edi: sanasiz chaqiruv (web ro'yxatdan o'tish) sanani umuman
    # tekshirmasdi va ID + ism — ikkisi ham oson topiladi — yetib qolardi.
    if entry.birth_date and entry.birth_date != birth_date:
        return RegistryMatch(entry=entry, mismatch="birth_date")
    return RegistryMatch(entry=entry)
```

`lookup` tanasida `rows = list(...)` dan keyingi hamma narsani (`if not rows:` … oxirgi `return RegistryMatch(entry=entry)`) bitta qatorga almashtiring:

```python
    return match(rows, first_name=first_name, last_name=last_name, birth_date=birth_date)
```

- [ ] **Step 4: O'tishini va mavjud reestr testlari buzilmaganini tekshirish**

Run: `docker compose exec -T api python -m pytest -q tests/test_m60.py tests/test_m41.py tests/test_m59.py`
Expected: PASS (hammasi)

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/registry_service.py backend/tests/test_m60.py
git commit -m "refactor(reestr): moslash qoidasi sof funksiyada — lookup va ko'rib chiqish uchun bitta (qaror LH)"
```

---

### Task 2: Shablon va faylni o'qish — `registry_import.parse`

**Files:**
- Create: `backend/app/services/registry_import.py` (shablon + `parse`)
- Modify: `backend/app/locales/uz.json`, `ru.json`, `en.json` (`registry.col.*`, `registry.sheet.*`, `registry.hint.*`, `registry.err.*`)
- Test: `backend/tests/test_m60.py`

**Interfaces:**
- Consumes: `registry_service.is_valid_student_id`, `normalize_id`, `normalize_name`; `app.core.i18n.t(key, lang, **kw)`.
- Produces:
  - `FIELDS: tuple[str, ...] = ("student_id_number", "full_name", "birth_date", "group_name", "course_year", "program_hint")`
  - `REQUIRED = ("student_id_number", "full_name")`, `MAX_ROWS = 20_000`, `MAX_ERRORS = 50`
  - `@dataclass RowError(row: int | None, column: str | None, code: str)` — `column` FIELDS dan biri; `code` ∈ `not_xlsx, missing_column, no_rows, too_many_rows, required, bad_id, bad_date, bad_course, too_long`
  - `@dataclass Parsed(rows: list[dict], errors: list[RowError], collapsed: int, sheet: str)` — `rows` elementi aynan FIELDS kalitlari bilan dict (`student_id_number` normallashtirilgan)
  - `build_template(lang: str) -> bytes`, `parse(data: bytes) -> Parsed`

- [ ] **Step 1: Muvaffaqiyatsiz testlarni yozish**

`backend/tests/test_m60.py` oxiriga:

```python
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
```

- [ ] **Step 2: Muvaffaqiyatsizligini tekshirish**

Run: `docker compose exec -T api python -m pytest -q tests/test_m60.py -k "template or headers or shapes or errors or duplicates"`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.services.registry_import'`

- [ ] **Step 3: Lokal kalitlarini qo'shish**

Har uchala faylga (`backend/app/locales/{uz,ru,en}.json`) `"registry.readonly_staff"` qatoridan keyin (JSON vergullariga e'tibor bering):

uz.json:
```json
  "registry.col.student_id_number": "Talaba ID",
  "registry.col.full_name": "F.I.Sh.",
  "registry.col.birth_date": "Tug'ilgan sana",
  "registry.col.group_name": "Guruh",
  "registry.col.course_year": "Kurs",
  "registry.col.program_hint": "Yo'nalish",
  "registry.sheet.data": "Reestr",
  "registry.sheet.guide": "Yo'riqnoma",
  "registry.hint.student_id_number": "Majburiy. Harf va raqamlar, bo'shliqsiz (masalan, U13045).",
  "registry.hint.full_name": "Majburiy. Familiya, ism va otasining ismi bitta katakda.",
  "registry.hint.birth_date": "Tavsiya etiladi: sana bo'lsa talaba ID, ism va sana bo'yicha tasdiqlanadi. Format: KK.OO.YYYY.",
  "registry.hint.group_name": "Ixtiyoriy. Masalan, IT1-22.",
  "registry.hint.course_year": "Ixtiyoriy. 1 dan 6 gacha butun son.",
  "registry.hint.program_hint": "Ixtiyoriy. Yo'nalish nomi.",
  "registry.hint.full_list": "Diqqat: faylda universitetning butun talabalar ro'yxati bo'lishi kerak. Faylda yo'q talabalar reestrda nofaol bo'ladi.",
  "registry.err.not_xlsx": "Fayl Excel (.xlsx) formatida emas yoki ochilmadi. Iltimos, shablonni yuklab olib to'ldiring.",
  "registry.err.missing_column": "Majburiy ustun topilmadi. Iltimos, shablondagi sarlavhalarni o'zgartirmang.",
  "registry.err.no_rows": "Faylda talaba qatori yo'q.",
  "registry.err.too_many_rows": "Qatorlar juda ko'p: 20 000 tadan oshmasligi kerak.",
  "registry.err.required": "Bo'sh — bu ustun majburiy.",
  "registry.err.bad_id": "Talaba ID noto'g'ri: harf va raqamlar, bo'shliqsiz, 4–20 belgi.",
  "registry.err.bad_date": "Sana noto'g'ri. Format: KK.OO.YYYY (masalan, 17.05.2004).",
  "registry.err.bad_course": "Kurs 1 dan 6 gacha butun son bo'lishi kerak.",
  "registry.err.too_long": "Matn juda uzun.",
```

ru.json:
```json
  "registry.col.student_id_number": "ID студента",
  "registry.col.full_name": "Фамилия, имя, отчество",
  "registry.col.birth_date": "Дата рождения",
  "registry.col.group_name": "Группа",
  "registry.col.course_year": "Курс",
  "registry.col.program_hint": "Направление",
  "registry.sheet.data": "Реестр",
  "registry.sheet.guide": "Инструкция",
  "registry.hint.student_id_number": "Обязательно. Буквы и цифры без пробелов (например, U13045).",
  "registry.hint.full_name": "Обязательно. Фамилия, имя и отчество в одной ячейке.",
  "registry.hint.birth_date": "Рекомендуется: с датой студент подтверждается по ID, имени и дате. Формат: ДД.ММ.ГГГГ.",
  "registry.hint.group_name": "Необязательно. Например, IT1-22.",
  "registry.hint.course_year": "Необязательно. Целое число от 1 до 6.",
  "registry.hint.program_hint": "Необязательно. Название направления.",
  "registry.hint.full_list": "Внимание: в файле должен быть полный список студентов университета. Студенты, которых нет в файле, станут неактивными в реестре.",
  "registry.err.not_xlsx": "Файл не в формате Excel (.xlsx) или не открывается. Пожалуйста, скачайте шаблон и заполните его.",
  "registry.err.missing_column": "Не найден обязательный столбец. Пожалуйста, не меняйте заголовки шаблона.",
  "registry.err.no_rows": "В файле нет строк со студентами.",
  "registry.err.too_many_rows": "Слишком много строк: не более 20 000.",
  "registry.err.required": "Пусто — этот столбец обязателен.",
  "registry.err.bad_id": "Неверный ID студента: буквы и цифры без пробелов, 4–20 символов.",
  "registry.err.bad_date": "Неверная дата. Формат: ДД.ММ.ГГГГ (например, 17.05.2004).",
  "registry.err.bad_course": "Курс должен быть целым числом от 1 до 6.",
  "registry.err.too_long": "Слишком длинный текст.",
```

en.json:
```json
  "registry.col.student_id_number": "Student ID",
  "registry.col.full_name": "Full name",
  "registry.col.birth_date": "Date of birth",
  "registry.col.group_name": "Group",
  "registry.col.course_year": "Year of study",
  "registry.col.program_hint": "Programme",
  "registry.sheet.data": "Registry",
  "registry.sheet.guide": "Instructions",
  "registry.hint.student_id_number": "Required. Letters and digits, no spaces (for example, U13045).",
  "registry.hint.full_name": "Required. Surname, first name and patronymic in one cell.",
  "registry.hint.birth_date": "Recommended: with a date, the student is verified by ID, name and date. Format: DD.MM.YYYY.",
  "registry.hint.group_name": "Optional. For example, IT1-22.",
  "registry.hint.course_year": "Optional. A whole number from 1 to 6.",
  "registry.hint.program_hint": "Optional. Programme name.",
  "registry.hint.full_list": "Note: the file must contain the university's complete student list. Students missing from the file become inactive in the registry.",
  "registry.err.not_xlsx": "The file is not an Excel (.xlsx) file or cannot be opened. Please download the template and fill it in.",
  "registry.err.missing_column": "A required column is missing. Please do not change the template headers.",
  "registry.err.no_rows": "The file has no student rows.",
  "registry.err.too_many_rows": "Too many rows: no more than 20,000.",
  "registry.err.required": "Empty — this column is required.",
  "registry.err.bad_id": "Invalid student ID: letters and digits, no spaces, 4–20 characters.",
  "registry.err.bad_date": "Invalid date. Format: DD.MM.YYYY (for example, 17.05.2004).",
  "registry.err.bad_course": "Year of study must be a whole number from 1 to 6.",
  "registry.err.too_long": "The text is too long.",
```

- [ ] **Step 4: `registry_import.py` — shablon va o'qish**

`backend/app/services/registry_import.py`:

```python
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
```

- [ ] **Step 5: O'tishini tekshirish (lokal testlari bilan)**

Run: `docker compose exec -T api python -m pytest -q tests/test_m60.py tests/test_m41.py -k "match or template or headers or shapes or errors or duplicates or polite or locale"`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add backend/app/services/registry_import.py backend/app/locales backend/tests/test_m60.py
git commit -m "feat(reestr): shablon va faylni o'qish — xatolar qator/ustun bilan (qaror LH)"
```

---

### Task 3: Ko'rib chiqish va yozish — `preview`, `replace_snapshot`, CLI skript

**Files:**
- Modify: `backend/app/services/registry_import.py` (ko'rib chiqish, token, qulf, yozish)
- Modify: `backend/app/services/registration_service.py:539-541` (`announce_verified(actor: User | None)`)
- Modify: `backend/scripts/import_registry.py` (`write` umumiy yo'ldan; `_NOTIFY_UNMATCHED`, `_backfill` o'chiriladi)
- Test: `backend/tests/test_m60.py`

**Interfaces:**
- Consumes: Task 1 `registry_service.match`; Task 2 `Parsed`, `RowError`, `MAX_ERRORS`, `FIELDS`; `registry_service.lookup`; `student_service.apply_registry_match(student, match)`; `registration_service.announce_verified(db, student, *, actor, ip=None, meta=None)`.
- Produces:
  - `LOCK_KEY: int`, `DROP_LIMIT = 0.40`
  - `async registry_version(db) -> str`, `make_token(data: bytes, version: str) -> str`, `async lock(db) -> None`
  - `async preview(db, parsed: Parsed, data: bytes, lang: str) -> dict` — kalitlar: `token, errors (list[{row, column, message}]), error_total, rows, current_active, new_ids, deactivated, large_drop, will_verify (list[{student_id: str, student_id_number, full_name}]), verified_missing, warnings ({duplicate_ids, duplicate_total, collapsed, without_birth_date})`; xato bo'lsa `token, errors, error_total` dan boshqasi `None`
  - `async replace_snapshot(db, rows: list[dict], *, source_file: str, actor: User | None, ip: str | None = None) -> dict` — `{batch: str, inserted, archived, verified}`; commit QILMAYDI; `rows` elementi FIELDS + `source_sheet`
  - `scripts.import_registry.write(entries, source_file) -> dict` — `replace_snapshot` natijasi

- [ ] **Step 1: Muvaffaqiyatsiz testlarni yozish**

`backend/tests/test_m60.py` oxiriga:

```python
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
            " (SELECT id::text FROM students WHERE student_id_number ILIKE :s)",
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
```

- [ ] **Step 2: Muvaffaqiyatsizligini tekshirish**

Run: `docker compose exec -T api python -m pytest -q tests/test_m60.py -k "preview_equals or stays_verified or cli_writes"`
Expected: FAIL — `AttributeError: module 'app.services.registry_import' has no attribute 'preview'`

- [ ] **Step 3: `announce_verified` — tizim nomidan ham**

`backend/app/services/registration_service.py`, `announce_verified` imzosida `actor: User` → `actor: User | None` (CLI import aktorsiz — jurnalda "tizim"). Boshqa o'zgarish yo'q.

- [ ] **Step 4: `registry_import.py` ga ko'rib chiqish va yozish**

Importlarni kengaytiring (fayl boshidagi blok):

```python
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
from app.services.registry_service import is_valid_student_id, normalize_id, normalize_name
```

`_LANGS` dan keyin:

```python
# Reestr importi uchun `pg_advisory_xact_lock` kaliti: ikki xodim (yoki xodim va CLI)
# bir vaqtda yuklasa, ikkinchisi birinchisi tugashini kutadi va tokeni eskiradi.
LOCK_KEY = 7_265_657_301
# Odatdagi yillik almashinuv ~25% (bitta kurs bitiradi, yangisi keladi). Undan ancha
# ko'p chiqib ketish — ko'pincha qisman fayl: xodim aniq tasdiqlashi kerak.
DROP_LIMIT = 0.40
```

Fayl oxiriga:

```python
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
```

- [ ] **Step 5: CLI skript umumiy yo'ldan**

`backend/scripts/import_registry.py`:
1. `_NOTIFY_UNMATCHED`, `_backfill` va eski `write` ni (izohlari bilan, `# ALLAQACHON ro'yxatdan o'tgan…` dan `return {…"notified": notified,}` gacha) o'chiring va o'rniga:

```python
async def write(entries: list[dict], source_file: str) -> dict:
    """Web yuklash bilan BIR XIL yozish (qaror LH): qulf, almashtirish, qayta solishtirish.

    Yangi tasdiqlangan talabaga "tasdiqlandingiz" boradi; tasdiqlanmaganlarga ommaviy
    "kelib tasdiqlang" xabari endi YO'Q (egasi, 2026-10-14) — ular ro'yxatdan o'tganda
    shaxsiy xabarni oladi yoki xodim chaqiradi.
    """
    async with AsyncSessionLocal() as db:
        await registry_import.lock(db)
        result = await registry_import.replace_snapshot(db, entries, source_file=source_file, actor=None)
        await db.commit()
    return result
```

2. `main()` oxiridagi chop etishni almashtiring:

```python
    result = await write(kept, path.name[:255])
    print(f"\nYOZILDI: {result['inserted']} qator, partiya {result['batch']}")
    print(f"eski qatorlar nofaol qilindi: {result['archived']}")
    print(f"mavjud talabalardan tasdiqlandi (botga xabar): {result['verified']}")
    return 0
```

3. Importlar: `from app.services import registry_import` qo'shing; `ruff check scripts` ko'rsatgan ishlatilmaydigan importlarni (`uuid`, `UTC`, `insert`, `select`, `text`, `update`, `settings`, `StudentRegistryEntry`, `Student`, `registry_service`, `student_service`) o'chiring. `normalize_id`, `normalize_name`, `collections`, `date`, `datetime` qoladi.

- [ ] **Step 6: O'tishini tekshirish**

Run: `docker compose exec -T api python -m pytest -q tests/test_m60.py && docker compose exec -T api ruff check app tests scripts main.py`
Expected: PASS, ruff `All checks passed!`

- [ ] **Step 7: Commit**

```bash
git add backend/app/services/registry_import.py backend/app/services/registration_service.py backend/scripts/import_registry.py backend/tests/test_m60.py
git commit -m "feat(reestr): ko'rib chiqish va almashtirish — faqat yangi tasdiqlanganga xabar, CLI ham shu yo'ldan (qaror LH)"
```

---

### Task 4: API — `/admin/registry` (holat, shablon, preview, import) va ruxsat

**Files:**
- Modify: `backend/app/core/permissions.py` (`Perm.REGISTRY_IMPORT` + `MATRIX`)
- Create: `backend/app/api/v1/endpoints/registry.py`
- Modify: `backend/app/api/v1/api.py` (router)
- Modify: `backend/app/locales/{uz,ru,en}.json` (`registry.too_big`, `registry.has_errors`, `registry.stale`, `registry.large_drop`, `audit.registry.import`)
- Test: `backend/tests/test_m60.py`

**Interfaces:**
- Consumes: Task 2 `parse`, `build_template`; Task 3 `preview`, `lock`, `replace_snapshot`; `registry_service.stats`; `audit.record`; `ClientIP`.
- Produces (HTTP, prefiks `/api/v1/admin/registry`):
  - `GET ""` → `{active, archived, duplicate_ids, unverified_students, needs_attention, with_birth_date, last_import: {at, by, file} | null}`
  - `GET /template` → `.xlsx` (`Content-Disposition: attachment; filename="ttpu_reestr_shablon.xlsx"`)
  - `POST /preview` (multipart `file`) → Task 3 `preview` dict; 413
  - `POST /import` (multipart `file`, `token`, `accept_drop`) → `{inserted, deactivated, verified, batch}`; 422 / 409 / 413

- [ ] **Step 1: Muvaffaqiyatsiz testlarni yozish**

`backend/tests/test_m60.py` oxiriga:

```python
# ── 4. API ────────────────────────────────────────────────────────────────

def _client():
    from tests import test_m16

    return test_m16._client()


async def _headers(user_id, role: str) -> dict:
    from app.core.security import create_access_token

    return {"Authorization": f"Bearer {create_access_token(str(user_id), role)}"}


def _file(data: bytes, tag: str) -> dict:
    return {"file": (f"m60-{tag}.xlsx", data, XLSX)}


async def test_only_officer_and_head(registry_guard) -> None:
    from app.models.enums import UserRole

    tag = uuid.uuid4().hex[:8]
    try:
        async with _client() as c:
            for role, code in ((UserRole.PLACEMENT_OFFICER, 200), (UserRole.DEPARTMENT_HEAD, 200),
                               (UserRole.STUDENT, 403), (UserRole.SUPER_ADMIN, 403)):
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
```

- [ ] **Step 2: Muvaffaqiyatsizligini tekshirish**

Run: `docker compose exec -T api python -m pytest -q tests/test_m60.py -k "officer_and_head or http_flow or errors_block"`
Expected: FAIL — 404 (`/admin/registry` yo'q)

- [ ] **Step 3: Ruxsat**

`backend/app/core/permissions.py`: `STUDENT_EDIT` qatoridan keyin

```python
    REGISTRY_IMPORT = "REGISTRY_IMPORT"        # talabalar reestrini yuklash (qaror LH)
```

`MATRIX` oxiriga (`Perm.STUDENT_EDIT` dan keyin):

```python
    Perm.REGISTRY_IMPORT: frozenset({_OFFICER, _HEAD}),
```

- [ ] **Step 4: Lokal kalitlari**

`backend/app/locales/*.json`, Task 2 dagi `registry.err.too_long` dan keyin:

uz:
```json
  "registry.too_big": "Fayl {mb} MB dan katta. Iltimos, kichikroq faylni yuklang.",
  "registry.has_errors": "Faylda {n} ta xato bor. Iltimos, tuzatib, qayta yuklang.",
  "registry.stale": "Reestr boshqa xodim tomonidan yangilangan yoki fayl o'zgargan. Fayl qayta tekshirildi — natijani ko'rib, yana tasdiqlang.",
  "registry.large_drop": "{n} ta talaba ID reestrdan chiqadi. Davom etish uchun buni tasdiqlang.",
```
ru:
```json
  "registry.too_big": "Файл больше {mb} МБ. Пожалуйста, загрузите файл меньшего размера.",
  "registry.has_errors": "В файле ошибок: {n}. Пожалуйста, исправьте и загрузите снова.",
  "registry.stale": "Реестр обновил другой сотрудник или файл изменился. Файл проверен заново — посмотрите результат и подтвердите ещё раз.",
  "registry.large_drop": "Из реестра выйдут ID студентов: {n}. Чтобы продолжить, подтвердите это.",
```
en:
```json
  "registry.too_big": "The file is larger than {mb} MB. Please upload a smaller file.",
  "registry.has_errors": "The file has {n} errors. Please fix them and upload again.",
  "registry.stale": "Another staff member has updated the registry, or the file has changed. The file was checked again — please review the result and confirm once more.",
  "registry.large_drop": "{n} student IDs will leave the registry. Please confirm to continue.",
```

Va `"audit.student.edit"` qatoridan keyin: uz `"audit.registry.import": "Talabalar reestri yuklandi",` · ru `"audit.registry.import": "Реестр студентов загружен",` · en `"audit.registry.import": "Student registry uploaded",`

- [ ] **Step 5: Endpoint**

`backend/app/api/v1/endpoints/registry.py`:

```python
"""Talabalar reestrini xodim yuklaydi — holat, shablon, ko'rib chiqish, almashtirish (qaror LH)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.audit import ClientIP
from app.core.config import settings
from app.core.database import get_db
from app.core.i18n import t
from app.core.permissions import Perm, require_perm
from app.models.audit import AuditLog
from app.models.registry import StudentRegistryEntry
from app.models.user import User
from app.services import registry_import, registry_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]
Importer = Annotated[User, Depends(require_perm(Perm.REGISTRY_IMPORT))]

_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


async def _read(file: UploadFile, lang: str) -> bytes:
    limit = settings.MAX_UPLOAD_MB * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=t("registry.too_big", lang, mb=settings.MAX_UPLOAD_MB))
    return data


@router.get("")
async def registry_status(_: Importer, db: DB) -> dict:
    """Reestr holati + oxirgi yuklash (kim, qachon, qaysi fayl)."""
    out = await registry_service.stats(db)
    active = StudentRegistryEntry.is_active.is_(True)
    out["with_birth_date"] = await db.scalar(
        select(func.count()).select_from(StudentRegistryEntry)
        .where(active, StudentRegistryEntry.birth_date.is_not(None)))
    row = (await db.execute(
        select(AuditLog, func.coalesce(User.full_name, User.username, User.corporate_email))
        .outerjoin(User, User.id == AuditLog.actor_id)
        .where(AuditLog.action == "registry.import")
        .order_by(AuditLog.created_at.desc()).limit(1)
    )).first()
    if row:
        log, name = row
        out["last_import"] = {"at": log.created_at.isoformat(), "by": name,
                              "file": (log.meta or {}).get("file")}
    else:
        # Panel orqali hali yuklanmagan (CLI yoki eski tizimdan) — qatorlarning o'zidan.
        last = (await db.execute(
            select(StudentRegistryEntry.created_at, StudentRegistryEntry.source_file)
            .where(active).order_by(StudentRegistryEntry.created_at.desc()).limit(1)
        )).first()
        out["last_import"] = {"at": last[0].isoformat(), "by": None, "file": last[1]} if last else None
    return out


@router.get("/template")
async def template(user: Importer) -> Response:
    # Fayl nomi ASCII: sarlavha latin-1 — o'zbekcha apostrof uni buzardi.
    return Response(
        registry_import.build_template(user.language.value), media_type=_XLSX,
        headers={"Content-Disposition": 'attachment; filename="ttpu_reestr_shablon.xlsx"'},
    )


@router.post("/preview")
async def preview(user: Importer, db: DB, file: Annotated[UploadFile, File()]) -> dict:
    lang = user.language.value
    data = await _read(file, lang)
    return await registry_import.preview(db, registry_import.parse(data), data, lang)


@router.post("/import")
async def import_registry(
    user: Importer, db: DB, ip: ClientIP,
    file: Annotated[UploadFile, File()],
    token: Annotated[str, Form(min_length=64, max_length=64)],
    accept_drop: Annotated[bool, Form()] = False,
) -> dict:
    """Ko'rib chiqilgan faylni yozadi. Qulf ICHIDA qayta hisoblanadi: token (fayl + reestr
    versiyasi) mos kelmasa 409 — oradagi boshqa import yoki boshqa fayl yozilmaydi."""
    lang = user.language.value
    data = await _read(file, lang)
    parsed = registry_import.parse(data)
    await registry_import.lock(db)
    report = await registry_import.preview(db, parsed, data, lang)
    if report["errors"]:
        raise HTTPException(status_code=422, detail=t("registry.has_errors", lang, n=report["error_total"]))
    if report["token"] != token:
        raise HTTPException(status_code=409, detail=t("registry.stale", lang))
    if report["large_drop"] and not accept_drop:
        raise HTTPException(status_code=409, detail=t("registry.large_drop", lang, n=report["deactivated"]))
    name = (file.filename or "reestr.xlsx")[:255]
    result = await registry_import.replace_snapshot(
        db, [r | {"source_sheet": parsed.sheet or "-"} for r in parsed.rows],
        source_file=name, actor=user, ip=ip,
    )
    audit.record(
        db, action="registry.import", actor=user, target_type="registry", target_id=result["batch"],
        meta={"file": name, "rows": report["rows"], "new_ids": report["new_ids"],
              "deactivated": report["deactivated"], "verified": result["verified"]},
        ip=ip,
    )
    return {"inserted": result["inserted"], "deactivated": report["deactivated"],
            "verified": result["verified"], "batch": result["batch"]}
```

`backend/app/api/v1/api.py`: import ro'yxatiga `registry,` (alifbo bo'yicha `registration,` dan keyin) va `student_edit` routeridan keyin:

```python
api_router.include_router(registry.router, prefix="/admin/registry", tags=["registry"])
```

- [ ] **Step 6: O'tishini tekshirish (ruxsat matritsasi bilan)**

Run: `docker compose exec -T api python -m pytest -q tests/test_m60.py tests/test_m9.py tests/test_m41.py && docker compose exec -T api ruff check app tests scripts main.py`
Expected: PASS; ruff toza. Diqqat: `test_m9` sxemani 0004 ga tushirib qaytaradi — worker ulanmagan bo'lsin.

- [ ] **Step 7: Commit**

```bash
git add backend/app/core/permissions.py backend/app/api/v1/endpoints/registry.py backend/app/api/v1/api.py backend/app/locales backend/tests/test_m60.py
git commit -m "feat(reestr): /admin/registry — holat, shablon, ko'rib chiqish va almashtirish (qaror LH)"
```

---

### Task 5: Admin UI — "Talabalar reestri" sahifasi

**Files:**
- Modify: `admin/src/lib/api.ts` (`downloadFile` — `req` dan keyin)
- Create: `admin/src/lib/apiRegistry.ts`
- Create: `admin/src/pages/Registry.tsx`
- Modify: `admin/src/App.tsx` (lazy sahifa + marshrut)
- Modify: `admin/src/components/AppShell.tsx` (menyu, `FileSpreadsheet` ikonka)
- Modify: `admin/src/pages/Audit.tsx:36` (talabalar toifasiga `registry.`)
- Modify: `admin/src/locales/{uz,ru,en}.json`

**Interfaces:**
- Consumes: Task 4 HTTP API; `req`, `ApiError`, `errorText`, `useApi`, `fmtDateTime`, `PageHeader`.
- Produces: `registryApi.{status, preview, importFile, downloadTemplate}`; `downloadFile(path, filename)` (api.ts).

- [ ] **Step 1: `downloadFile` (api.ts)**

`admin/src/lib/api.ts` da `req` funksiyasidan keyin:

```ts
/** Fayl yuklab olish — token sarlavhada (oddiy havola 403 olardi), `downloadReportCsv` naqshi. */
export async function downloadFile(path: string, filename: string): Promise<void> {
  const headers = new Headers({ "Accept-Language": storage.get("ttpu_lang") ?? "uz" });
  const tk = token.get();
  if (tk) headers.set("Authorization", `Bearer ${tk}`);
  const res = await fetch(`${BASE}${path}`, { headers });
  if (!res.ok) {
    const ct = res.headers.get("content-type") ?? "";
    const d = ct.includes("json") ? (await res.json()).detail : await res.text();
    throw new ApiError(res.status, detailToText(d));
  }
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
```

- [ ] **Step 2: `apiRegistry.ts`**

```ts
import { downloadFile, req } from "./api";

/** Talabalar reestri (qaror LH) — `/admin/registry`. */
export type RegistryStatus = {
  active: number;
  archived: number;
  duplicate_ids: number;
  unverified_students: number;
  needs_attention: number;
  with_birth_date: number;
  last_import: { at: string; by: string | null; file: string | null } | null;
};
export type RegistryError = { row: number | null; column: string | null; message: string };
/** Xato bo'lsa `token`, `errors`, `error_total` dan boshqasi `null`. */
export type RegistryPreview = {
  token: string;
  errors: RegistryError[];
  error_total: number;
  rows: number | null;
  current_active: number | null;
  new_ids: number | null;
  deactivated: number | null;
  large_drop: boolean | null;
  verified_missing: number | null;
  will_verify: { student_id: string; student_id_number: string; full_name: string }[] | null;
  warnings: {
    duplicate_ids: string[];
    duplicate_total: number;
    collapsed: number;
    without_birth_date: number;
  } | null;
};
export type RegistryResult = { inserted: number; deactivated: number; verified: number; batch: string };

function form(fields: Record<string, string | Blob>): FormData {
  const f = new FormData();
  for (const [k, v] of Object.entries(fields)) f.append(k, v);
  return f;
}

export const registryApi = {
  status: () => req<RegistryStatus>("/admin/registry"),
  preview: (file: File) =>
    req<RegistryPreview>("/admin/registry/preview", { method: "POST", body: form({ file }) }),
  importFile: (file: File, token: string, acceptDrop: boolean) =>
    req<RegistryResult>("/admin/registry/import", {
      method: "POST",
      body: form({ file, token, accept_drop: String(acceptDrop) }),
    }),
  downloadTemplate: () => downloadFile("/admin/registry/template", "ttpu_reestr_shablon.xlsx"),
};
```

- [ ] **Step 3: `pages/Registry.tsx`**

```tsx
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { FileSpreadsheet } from "lucide-react";
import { PageHeader } from "@/components/AppShell";
import { ApiError, errorText } from "@/lib/api";
import { registryApi, type RegistryPreview, type RegistryResult } from "@/lib/apiRegistry";
import { useApi } from "@/lib/useApi";
import { fmtDateTime } from "@/lib/utils";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { SkeletonRows } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { toast } from "@/components/ui/sonner";

/**
 * Talabalar reestri (qaror LH): xodim shablonni yuklaydi — avval ko'rib chiqadi
 * (xatolar, kim tasdiqlanadi, nechta ID chiqadi), keyin reestrni almashtiradi.
 * Fayl brauzerda turadi: import o'sha fayl va ko'rib chiqish tokeni bilan ketadi.
 */
export function Registry() {
  const { t } = useTranslation();
  const status = useApi(() => registryApi.status(), []);
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<RegistryPreview | null>(null);
  const [result, setResult] = useState<RegistryResult | null>(null);
  const [notice, setNotice] = useState("");
  const [acceptDrop, setAcceptDrop] = useState(false);
  const [busy, setBusy] = useState(false);

  const check = async (f: File) => {
    setBusy(true);
    setPreview(null);
    setResult(null);
    setAcceptDrop(false);
    try {
      setPreview(await registryApi.preview(f));
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const apply = async () => {
    if (!file || !preview || busy) return;   // ikki marta bosishdan himoya
    setBusy(true);
    try {
      setResult(await registryApi.importFile(file, preview.token, acceptDrop));
      setPreview(null);
      setFile(null);
      setNotice("");
      void status.reload();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        // Reestr o'zgargan yoki tasdiq kerak — o'sha faylni qayta tekshiramiz.
        setNotice(e.message);
        await check(file);
        return;
      }
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const reset = () => {
    setPreview(null);
    setFile(null);
    setNotice("");
  };

  const s = status.data;
  return (
    <div className="space-y-4">
      <PageHeader title={t("registry.title")} subtitle={t("registry.subtitle")} />
      <Card>
        <CardHeader>
          <CardTitle>{t("registry.current")}</CardTitle>
        </CardHeader>
        <CardContent>
          {status.error ? (
            <Alert variant="destructive">
              <AlertDescription>{status.error}</AlertDescription>
            </Alert>
          ) : !s ? (
            <SkeletonRows rows={2} />
          ) : (
            <div className="space-y-3 text-sm">
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <Stat label={t("registry.active")} value={s.active} />
                <Stat label={t("registry.withBirth")} value={s.with_birth_date} />
                <Stat label={t("registry.duplicates")} value={s.duplicate_ids} />
                <Stat label={t("registry.unverified")} value={s.unverified_students} to="/registrations" />
              </div>
              <p className="text-muted-foreground">
                {s.last_import
                  ? t("registry.lastImport", {
                      at: fmtDateTime(s.last_import.at),
                      by: s.last_import.by ?? t("registry.system"),
                      file: s.last_import.file ?? "—",
                    })
                  : t("registry.never")}
              </p>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>{t("registry.uploadTitle")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4 text-sm">
          <ol className="list-decimal space-y-1 pl-5 text-muted-foreground">
            <li>{t("registry.step1")}</li>
            <li>{t("registry.step2")}</li>
            <li>{t("registry.step3")}</li>
          </ol>
          <Alert variant="warning">
            <AlertDescription>{t("registry.fullListWarning")}</AlertDescription>
          </Alert>
          <div className="flex flex-wrap items-center gap-3">
            <Button
              variant="outline"
              onClick={() => void registryApi.downloadTemplate().catch((e) => toast.error(errorText(e)))}
            >
              <FileSpreadsheet /> {t("registry.template")}
            </Button>
            {/* Brauzerning "Choose File" matni tarjima qilinmaydi — yashirin input. */}
            <input
              ref={input}
              type="file"
              accept=".xlsx"
              className="hidden"
              aria-label={t("registry.chooseFile")}
              onChange={(e) => {
                const f = e.target.files?.[0];
                e.target.value = "";   // tuzatilgan o'sha nomli faylni qayta tanlash ham ishlasin
                if (!f) return;
                setFile(f);
                setNotice("");
                void check(f);
              }}
            />
            <Button onClick={() => input.current?.click()} disabled={busy}>
              {t("registry.chooseFile")}
            </Button>
            {file && <span className="text-muted-foreground">{file.name}</span>}
            {busy && <span className="text-muted-foreground">{t("common.loading")}</span>}
          </div>
          {notice && (
            <Alert variant="info">
              <AlertDescription>{notice}</AlertDescription>
            </Alert>
          )}
          {preview && (
            <PreviewView
              p={preview}
              acceptDrop={acceptDrop}
              setAcceptDrop={setAcceptDrop}
              busy={busy}
              onCancel={reset}
              onApply={apply}
            />
          )}
          {result && (
            <Alert variant="success">
              <AlertDescription>
                {t("registry.done", {
                  inserted: result.inserted,
                  deactivated: result.deactivated,
                  verified: result.verified,
                })}
              </AlertDescription>
            </Alert>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function Stat({ label, value, to }: { label: string; value: number; to?: string }) {
  const body = (
    <>
      <div className="text-2xl font-semibold tabular-nums">{value.toLocaleString()}</div>
      <div className="text-xs text-muted-foreground">{label}</div>
    </>
  );
  return to ? (
    <Link to={to} className="rounded-md border p-3 hover:bg-muted/50">
      {body}
    </Link>
  ) : (
    <div className="rounded-md border p-3">{body}</div>
  );
}

function PreviewView({
  p,
  acceptDrop,
  setAcceptDrop,
  busy,
  onCancel,
  onApply,
}: {
  p: RegistryPreview;
  acceptDrop: boolean;
  setAcceptDrop: (v: boolean) => void;
  busy: boolean;
  onCancel: () => void;
  onApply: () => void;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);

  if (p.errors.length) {
    return (
      <div className="space-y-2">
        <Alert variant="destructive">
          <AlertDescription>{t("registry.hasErrors", { n: p.error_total })}</AlertDescription>
        </Alert>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("registry.row")}</TableHead>
              <TableHead>{t("registry.column")}</TableHead>
              <TableHead>{t("registry.problem")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {p.errors.map((e, i) => (
              <TableRow key={i}>
                <TableCell className="tabular-nums">{e.row ?? "—"}</TableCell>
                <TableCell>{e.column ?? "—"}</TableCell>
                <TableCell>{e.message}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {p.error_total > p.errors.length && (
          <p className="text-xs text-muted-foreground">
            {t("registry.moreErrors", { n: p.error_total - p.errors.length })}
          </p>
        )}
      </div>
    );
  }

  // Xato bo'lmasa server barcha maydonni to'ldiradi.
  const w = p.warnings!;
  const verify = p.will_verify ?? [];
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label={t("registry.inFile")} value={p.rows ?? 0} />
        <Stat label={t("registry.newIds")} value={p.new_ids ?? 0} />
        <Stat label={t("registry.deactivated")} value={p.deactivated ?? 0} />
        <Stat label={t("registry.willVerify")} value={verify.length} />
      </div>
      {verify.length > 0 && (
        <div>
          <Button variant="outline" size="sm" onClick={() => setOpen(!open)}>
            {open ? t("registry.hideList") : t("registry.showList")}
          </Button>
          {open && (
            <ul className="mt-2 max-h-64 space-y-0.5 overflow-auto">
              {verify.map((s) => (
                <li key={s.student_id}>
                  <Link to={`/students/${s.student_id}`} className="hover:underline">
                    {s.full_name}
                  </Link>{" "}
                  <span className="text-muted-foreground">· {s.student_id_number}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {(p.verified_missing ?? 0) > 0 && (
        <p className="text-muted-foreground">{t("registry.verifiedMissing", { n: p.verified_missing })}</p>
      )}
      {w.duplicate_total > 0 && (
        <Alert variant="warning">
          <AlertDescription>
            {t("registry.duplicateWarning", { n: w.duplicate_total, ids: w.duplicate_ids.join(", ") })}
          </AlertDescription>
        </Alert>
      )}
      {w.collapsed > 0 && <p className="text-muted-foreground">{t("registry.collapsed", { n: w.collapsed })}</p>}
      {w.without_birth_date > 0 && (
        <p className="text-muted-foreground">{t("registry.noBirth", { n: w.without_birth_date })}</p>
      )}
      {p.large_drop && (
        <Alert variant="warning">
          <AlertDescription className="space-y-2">
            <p>{t("registry.largeDrop", { n: p.deactivated, total: p.current_active })}</p>
            <label className="flex items-center gap-2">
              <Checkbox checked={acceptDrop} onCheckedChange={(v) => setAcceptDrop(v === true)} />
              {t("registry.acceptDrop", { n: p.deactivated })}
            </label>
          </AlertDescription>
        </Alert>
      )}
      <div className="flex gap-2">
        <Button variant="outline" onClick={onCancel} disabled={busy}>
          {t("registry.cancel")}
        </Button>
        <Button onClick={onApply} disabled={busy || (p.large_drop === true && !acceptDrop)}>
          {t("registry.apply")}
        </Button>
      </div>
    </div>
  );
}
```

- [ ] **Step 4: Marshrut, menyu, jurnal toifasi**

`admin/src/App.tsx`: `const Knowledge = page(...)` qatoridan keyin

```tsx
const Registry = page(() => import("@/pages/Registry"), "Registry");
```

va `<Route path="/students/:studentId" … />` dan keyin

```tsx
        <Route path="/registry" element={<Registry />} />
```

`admin/src/components/AppShell.tsx`: lucide importiga `FileSpreadsheet,` (`Building2,` dan keyin) va `"/registrations"` bandidan keyin:

```tsx
    // /admin/registry -> REGISTRY_IMPORT (koordinator + rahbar; qaror LH)
    { to: "/registry", label: t("nav.registry"), icon: FileSpreadsheet, perm: "REGISTRY_IMPORT", group: "work" },
```

`admin/src/pages/Audit.tsx`: `{ key: "students", prefix: "student.,registration." }` → `{ key: "students", prefix: "student.,registration.,registry." }`

- [ ] **Step 5: Admin lokal kalitlari**

`admin/src/locales/uz.json` (`"nav.students"` dan keyin `nav.registry`; qolganlari fayl oxiriga, oxirgi kalitdan keyin vergul bilan):

```json
  "nav.registry": "Talabalar reestri",
  "audit.target_registry": "reestr",
  "registry.title": "Talabalar reestri",
  "registry.subtitle": "Dekanat ro'yxati: talabalar shu ro'yxat bo'yicha tasdiqlanadi",
  "registry.current": "Joriy holat",
  "registry.active": "Faol qatorlar",
  "registry.withBirth": "Tug'ilgan sanasi bor",
  "registry.duplicates": "Takroriy ID",
  "registry.unverified": "Tasdiqlanmagan talabalar",
  "registry.lastImport": "Oxirgi yangilanish: {{at}} · {{by}} · {{file}}",
  "registry.system": "tizim",
  "registry.never": "Reestr hali yuklanmagan",
  "registry.uploadTitle": "Yangi ro'yxatni yuklash",
  "registry.step1": "Shablonni yuklab oling va talabalar ro'yxatini unga ko'chiring.",
  "registry.step2": "To'ldirilgan faylni tanlang — u darhol tekshiriladi, hali hech narsa yozilmaydi.",
  "registry.step3": "Natijani ko'rib chiqing va \"Reestrni almashtirish\" tugmasini bosing.",
  "registry.fullListWarning": "Fayl butun ro'yxat bo'lishi kerak: unda yo'q talabalar reestrda nofaol bo'ladi. Oldin tasdiqlangan talabalar tasdiqlangan qoladi.",
  "registry.template": "Shablonni yuklab olish",
  "registry.chooseFile": "Faylni tanlash",
  "registry.hasErrors": "Faylda {{n}} ta xato bor — tuzatib, qayta yuklang.",
  "registry.row": "Qator",
  "registry.column": "Ustun",
  "registry.problem": "Nima noto'g'ri",
  "registry.moreErrors": "Yana {{n}} ta xato — avval yuqoridagilarni tuzating.",
  "registry.inFile": "Faylda",
  "registry.newIds": "Yangi ID",
  "registry.deactivated": "Reestrdan chiqadi",
  "registry.willVerify": "Tasdiqlanadi",
  "registry.showList": "Tasdiqlanadigan talabalarni ko'rsatish",
  "registry.hideList": "Ro'yxatni yashirish",
  "registry.verifiedMissing": "{{n}} ta tasdiqlangan talaba yangi ro'yxatda yo'q — ularning tasdig'i saqlanadi.",
  "registry.duplicateWarning": "{{n}} ta ID turli odamlarda uchraydi ({{ids}}) — bu talabalar avtomatik tasdiqlanmaydi.",
  "registry.collapsed": "{{n}} ta aynan takror qator bittaga qisqartirildi.",
  "registry.noBirth": "{{n}} ta qatorda tug'ilgan sana yo'q — ular ID va ism bo'yicha tasdiqlanadi.",
  "registry.largeDrop": "Diqqat: faol {{total}} qatordan {{n}} ta talaba ID reestrdan chiqadi. Fayl to'liq ro'yxat ekaniga ishonch hosil qiling.",
  "registry.acceptDrop": "Tushunaman: {{n}} ta talaba ID reestrdan chiqadi",
  "registry.cancel": "Bekor qilish",
  "registry.apply": "Reestrni almashtirish",
  "registry.done": "Reestr yangilandi: {{inserted}} ta qator yozildi, {{deactivated}} ta ID chiqdi, {{verified}} ta talaba tasdiqlandi (botga xabar ketdi)."
```

`ru.json`:

```json
  "nav.registry": "Реестр студентов",
  "audit.target_registry": "реестр",
  "registry.title": "Реестр студентов",
  "registry.subtitle": "Список деканата: по нему подтверждаются студенты",
  "registry.current": "Текущее состояние",
  "registry.active": "Активные строки",
  "registry.withBirth": "С датой рождения",
  "registry.duplicates": "Повторяющиеся ID",
  "registry.unverified": "Неподтверждённые студенты",
  "registry.lastImport": "Последнее обновление: {{at}} · {{by}} · {{file}}",
  "registry.system": "система",
  "registry.never": "Реестр ещё не загружен",
  "registry.uploadTitle": "Загрузить новый список",
  "registry.step1": "Скачайте шаблон и перенесите в него список студентов.",
  "registry.step2": "Выберите заполненный файл — он сразу проверяется, пока ничего не записывается.",
  "registry.step3": "Посмотрите результат и нажмите «Заменить реестр».",
  "registry.fullListWarning": "Файл должен содержать полный список: студенты, которых в нём нет, станут неактивными в реестре. Ранее подтверждённые студенты остаются подтверждёнными.",
  "registry.template": "Скачать шаблон",
  "registry.chooseFile": "Выбрать файл",
  "registry.hasErrors": "В файле ошибок: {{n}} — исправьте и загрузите снова.",
  "registry.row": "Строка",
  "registry.column": "Столбец",
  "registry.problem": "Что не так",
  "registry.moreErrors": "Ещё ошибок: {{n}} — сначала исправьте указанные выше.",
  "registry.inFile": "В файле",
  "registry.newIds": "Новые ID",
  "registry.deactivated": "Выйдут из реестра",
  "registry.willVerify": "Будут подтверждены",
  "registry.showList": "Показать студентов, которые будут подтверждены",
  "registry.hideList": "Скрыть список",
  "registry.verifiedMissing": "Подтверждённых студентов нет в новом списке: {{n}} — их подтверждение сохраняется.",
  "registry.duplicateWarning": "ID у разных людей: {{n}} ({{ids}}) — эти студенты не подтверждаются автоматически.",
  "registry.collapsed": "Полностью повторяющихся строк объединено: {{n}}.",
  "registry.noBirth": "Строк без даты рождения: {{n}} — они подтверждаются по ID и имени.",
  "registry.largeDrop": "Внимание: из {{total}} активных строк выйдут ID студентов: {{n}}. Убедитесь, что файл — полный список.",
  "registry.acceptDrop": "Понимаю: из реестра выйдут ID студентов — {{n}}",
  "registry.cancel": "Отмена",
  "registry.apply": "Заменить реестр",
  "registry.done": "Реестр обновлён: записано строк — {{inserted}}, вышло ID — {{deactivated}}, подтверждено студентов — {{verified}} (сообщение в боте отправлено)."
```

`en.json`:

```json
  "nav.registry": "Student registry",
  "audit.target_registry": "registry",
  "registry.title": "Student registry",
  "registry.subtitle": "The dean's office list: students are verified against it",
  "registry.current": "Current state",
  "registry.active": "Active rows",
  "registry.withBirth": "With date of birth",
  "registry.duplicates": "Repeated IDs",
  "registry.unverified": "Unverified students",
  "registry.lastImport": "Last update: {{at}} · {{by}} · {{file}}",
  "registry.system": "system",
  "registry.never": "The registry has not been uploaded yet",
  "registry.uploadTitle": "Upload a new list",
  "registry.step1": "Download the template and copy the student list into it.",
  "registry.step2": "Choose the filled-in file — it is checked right away; nothing is written yet.",
  "registry.step3": "Review the result and press \"Replace registry\".",
  "registry.fullListWarning": "The file must be the complete list: students missing from it become inactive in the registry. Students verified earlier stay verified.",
  "registry.template": "Download template",
  "registry.chooseFile": "Choose file",
  "registry.hasErrors": "The file has {{n}} errors — please fix them and upload again.",
  "registry.row": "Row",
  "registry.column": "Column",
  "registry.problem": "What is wrong",
  "registry.moreErrors": "{{n}} more errors — fix the ones above first.",
  "registry.inFile": "In file",
  "registry.newIds": "New IDs",
  "registry.deactivated": "Leaving the registry",
  "registry.willVerify": "Will be verified",
  "registry.showList": "Show students who will be verified",
  "registry.hideList": "Hide list",
  "registry.verifiedMissing": "{{n}} verified students are not in the new list — they stay verified.",
  "registry.duplicateWarning": "{{n}} IDs belong to different people ({{ids}}) — these students are not verified automatically.",
  "registry.collapsed": "{{n}} exact duplicate rows were merged into one.",
  "registry.noBirth": "{{n}} rows have no date of birth — they are verified by ID and name.",
  "registry.largeDrop": "Note: {{n}} of {{total}} active student IDs will leave the registry. Make sure the file is the complete list.",
  "registry.acceptDrop": "I understand: {{n}} student IDs will leave the registry",
  "registry.cancel": "Cancel",
  "registry.apply": "Replace registry",
  "registry.done": "Registry updated: {{inserted}} rows written, {{deactivated}} IDs left, {{verified}} students verified (bot message sent)."
```

- [ ] **Step 6: Build (tekshiruv)**

Run: `cd admin && npm run build`
Expected: `check:locales` OK (uch tilda kalitlar bir xil), `check:guards` OK, `tsc` xatosiz, vite build OK.

- [ ] **Step 7: Brauzerda tekshirish (dev stek)**

Dev API (`ttpu-dev-stack-port-conflict` xotira retsepti: API 18000, CORS) + `cd admin && VITE_API_URL=http://localhost:18000/api/v1 npm run dev`. Koordinator bilan kirib: menyuda "Talabalar reestri" → shablon yuklanadi → xato fayl (ID'da bo'shliq) qizil jadval → to'g'ri fayl → kartalar → "Reestrni almashtirish" → yashil xulosa, holat yangilanadi. Texnik admin menyusida band YO'Q. Keyin dev reestrni aslidek tiklang (`registry_guard` dagi SQL yoki `scripts/import_registry.py` bilan qayta import).

- [ ] **Step 8: Commit**

```bash
git add admin/src
git commit -m "feat(reestr): admin — Talabalar reestri sahifasi: shablon, ko'rib chiqish, almashtirish (qaror LH)"
```

---

### Task 6: Hujjatlar, to'liq tekshiruv, PR

**Files:**
- Modify: `docs/employment-crm-spec.md` (§4, `LG` qatoridan keyin `LH`)
- Modify: `docs/implementation-progress.md` (LG bo'limidan oldin yangi bo'lim)
- Modify: `CLAUDE.md` (reestr qanday yuklanadi)

- [ ] **Step 1: Qaror LH (spec §4)**

`docs/employment-crm-spec.md`, `| **LG** |` qatoridan keyin:

```markdown
| **LH** | Xodim reestrni yuklaydi: `REGISTRY_IMPORT` (koordinator, rahbar; texnik admin emas). Faqat tizim shabloni (Talaba ID, F.I.Sh. — majburiy; tug'ilgan sana, guruh, kurs, yo'nalish), sarlavha uch tilda taniladi; faqat to'liq almashtirish. Ikki bosqich: `POST /admin/registry/preview` (hech narsa yozmaydi: xatolar qator/ustun bilan, yangi va chiqadigan ID, kim tasdiqlanadi) → `POST /admin/registry/import` (token = fayl xeshi + faol `import_batch` lar xeshi, `pg_advisory_xact_lock` ichida qayta hisoblanadi — mos kelmasa 409; 40% dan ko'p ID chiqsa `accept_drop`). Moslash qoidasi bitta (`registry_service.match`). Yangi tasdiqlanganga "tasdiqlandingiz"; tasdiqlanmaganlarga ommaviy xabar yo'q — CLI skriptdan ham olib tashlandi. Aynan takror qator bittalanadi; bitta ID ikki odamda — ikkalasi qoladi (HU) | Egasi (2026-10-14): "reestr yuklash — xodim yuklay olishi kerak". Reestr faqat serverda skript bilan yangilanardi. Birinchi yuklashda ommaviy xabar ~569 talabaga ketardi — egasi faqat yangi tasdiqlanganlarni tanladi |
```

- [ ] **Step 2: Progress yozuvi**

`docs/implementation-progress.md`, `## Xodim talabani tahrirlaydi — qaror LG` sarlavhasidan OLDIN:

```markdown
## Xodim reestrni shablon bilan yuklaydi — qaror LH (2026-10-14)

Spec: `docs/superpowers/specs/2026-10-14-reestr-yuklash-design.md` · reja:
`docs/superpowers/plans/2026-10-14-reestr-yuklash.md` · migratsiya yo'q. Egasining uch qismli
so'rovining 2-qismi.

| Qism | Qilingani |
|---|---|
| Ruxsat | `Perm.REGISTRY_IMPORT` → koordinator, rahbar |
| Backend | `services/registry_import.py` (shablon, `parse`, `preview`, `lock`, `replace_snapshot`); `registry_service.match` — lookup va ko'rib chiqish uchun bitta qoida; `endpoints/registry.py` (`GET /admin/registry`, `/template`, `POST /preview`, `/import`) |
| CLI | `scripts/import_registry.py` mazmun bo'yicha o'qishda qoladi, yozish `replace_snapshot` orqali; ommaviy "kelib tasdiqlang" olib tashlandi |
| Admin | "Talabalar reestri" sahifasi: holat, shablon, ko'rib chiqish (xatolar jadvali yoki kartalar), katta qisqarishda majburiy belgi, 409 da avtomatik qayta tekshiruv; jurnal toifasi `registry.` |
| Testlar | `test_m60`: moslash qoidasi, shablon aylanmasi, sarlavha tillari, Excel katak shakllari, xatolar, takrorlar, ko'rib chiqish = import, xabar faqat yangi tasdiqlanganga, tasdiq saqlanishi, CLI yo'li, ruxsatlar, token/qayta yuklash, katta qisqarish, xato va yarim yo'lda yiqilishda reestr o'zgarmasligi, 413 |
```

- [ ] **Step 3: CLAUDE.md**

`CLAUDE.md` da `(registry_service, imported from Excel via scripts/import_registry.py)` → `(registry_service; staff upload the dean's list on the admin "Talabalar reestri" page using the template, or the server script scripts/import_registry.py reads the raw dean file — both write through registry_import.replace_snapshot)`.

- [ ] **Step 4: To'liq tekshiruv**

```bash
cd backend
docker compose exec -T api ruff check app tests scripts main.py
docker compose exec -T api python -m compileall -q app scripts
docker compose exec -T api python -m pytest -q          # to'liq suite (worker ulanmagan bo'lsin — test_m9)
cd ../admin && npm run build && cd ../student && npm run build
```
Keyin CI nusxasi toza muhitda (`ci-replica-clean-env` xotira): `env -i` + faqat `ci.yml` o'zgaruvchilari, alohida baza.
Expected: hammasi yashil; testlar soni 643 + yangi `test_m60`.

- [ ] **Step 5: Commit, push, PR**

```bash
git add docs CLAUDE.md
git commit -m "docs(reestr): qaror LH — spec §4, progress, CLAUDE.md"
git push -u origin feat/reestr-yuklash
GH_TOKEN=$(gh auth token --user humoyun-dev) gh pr create --title "feat(reestr): xodim reestrni shablon bilan yuklaydi (qaror LH)" \
  --body "Spec: docs/superpowers/specs/2026-10-14-reestr-yuklash-design.md. Koordinator va rahbar admin panelda reestrni shablon bilan yuklaydi: ko'rib chiqish (xatolar qator/ustun bilan, yangi/chiqadigan ID, kim tasdiqlanadi) → token bilan almashtirish (qulf, 409, 40% chegarasi). Faqat yangi tasdiqlanganga xabar; CLI skript ham shu yo'ldan. Testlar: test_m60 + to'liq suite, ikkala frontend build."
GH_TOKEN=$(gh auth token --user humoyun-dev) gh pr merge --auto --squash
```
