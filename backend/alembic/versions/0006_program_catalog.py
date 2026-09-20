"""yo'nalish ENUM dan katalogga — students.program_id / jobs.target_program_id

Revision ID: 0006
Revises: 0005
Create Date: 2026-09-18

NEGA: TTPU'ning yo'nalishlar ro'yxati noma'lum va HAR YILI o'zgarishi mumkin
(2026-09-18 foydalanuvchi qarori). PostgreSQL ENUM bunga yaramaydi — har yangi
qiymat migratsiya talab qiladi va `ALTER TYPE` dan qiymatni OLIB TASHLAB
bo'lmaydi. Ro'yxat endi `catalog_items` qatorlarida turadi va administrator uni
`POST/PATCH /api/v1/catalog` orqali migratsiyasiz to'ldiradi.

SARALASHGA TA'SIRI YO'Q: `department_type` faqat TENGLIK bilan solishtirilgan
(`Student.department == job.target_department`, shortlisting_tasks.py:83). PG enum
TARTIBIGA tayanadigan yagona joy — `cefr_level`
(`language_level >= min_language_level`, :90) — u O'ZGARMAYDI.

JIM ISHDAN CHIQISH XAVFI (shu migratsiya hal qiladi): agar `department` yozilishi
to'xtatilib, filtr o'zi qoldirilsa, SQL'da `NULL = NULL` -> NULL bo'lib filtr NOL
qator qaytaradi va `run_shortlist` xatosiz `{"scored": 0}` beradi — logsiz,
istisnosiz. Shuning uchun filtr shu relizda `program_id` ga o'tkazildi va
`target_program_id` NOT NULL qilindi.

ESKI USTUNLAR: `students.department` va `jobs.target_department` NULLABLE qilinadi
va boshqa YOZILMAYDI — muzlatilgan tarixiy snapshot bo'lib qoladi (eski qatorlarda
enum aynan nima deganini saqlaydi; `program_id` ko'rsatgan katalog qatori keyin
qayta nomlanishi mumkin). 0007 ularni va `TYPE department_type` ni o'chiradi.

`applications.status` dan farqi: u YOZILADIGAN ustun edi, ya'ni ikkita manba
drift berardi — shuning uchun 0005 da darhol o'chirilgan. `department` esa 0006
dan keyin hech kim yozmaydi, demak drift xavfi yo'q.

INDEKSLAR: `idx_students_department_gpa` va `idx_jobs_status_dept` (0001) endi
ishlatilmaydigan ustunlarda qolib ketardi. Ular o'rniga `program_id` bo'yicha
indekslar qo'yiladi va ORM `__table_args__` da E'LON QILINADI — 0001 dagilari
e'lon qilinmagani uchun `alembic revision --autogenerate` ularni "ortiqcha" deb
o'chirishni taklif qilardi.

EMBEDDING: `profile_embedding` / `job_embedding` matnlari ilgari enum KODIdan
(`COMPUTER_ENGINEERING`) qurilgan, endi katalogdagi inson nomidan
(`Kompyuter injiniringi`). Eski va yangi vektorlar bir indeksda aralashsa semantik
ball JIMGINA siljiydi, shuning uchun migratsiyadan keyin
`python scripts/reembed.py` ni ishga tushirish SHART (migratsiya o'zi tashqi AI
xizmatini chaqirmaydi).

asyncpg bitta prepared statement'da bir nechta buyruqni bajara olmaydi — gaplar
bittalab yuboriladi. `DO $$...$$` bloki bitta gap hisoblanadi.
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# ── 1. EXPAND ───────────────────────────────────────────────────────────────
EXPAND = [
    "ALTER TABLE jobs ADD COLUMN target_program_id UUID "
    "REFERENCES catalog_items(id) ON DELETE RESTRICT",
]

# ── 2. BACKFILL ─────────────────────────────────────────────────────────────
# `catalog_items.code` 0005 da aynan enum qiymati bilan yaratilgan
# (`AUTOMOTIVE_ENGINEERING` va h.k.), shuning uchun matn bo'yicha mos keladi.
BACKFILL = [
    """UPDATE jobs j SET target_program_id = ci.id
        FROM catalog_items ci
        WHERE ci.type = 'PROGRAM' AND ci.code = j.target_department::text""",
    # `students.program_id` 0005 da backfill qilingan — bu yerda faqat qoldiqni
    # yopamiz (0005 dan keyin qo'lda qo'shilgan qatorlar bo'lishi mumkin).
    """UPDATE students s SET program_id = ci.id
        FROM catalog_items ci
        WHERE s.program_id IS NULL
          AND ci.type = 'PROGRAM' AND ci.code = s.department::text""",
]

# ── 3. QO'RIQCHI — NOT NULL dan OLDIN baland ovozda to'xtash ────────────────
# Xom `NotNullViolation` o'rniga nima qilish kerakligi aytilgan xabar beriladi.
GUARDS = [
    """DO $$
    DECLARE n bigint;
    BEGIN
        SELECT count(*) INTO n FROM students WHERE program_id IS NULL;
        IF n > 0 THEN
            RAISE EXCEPTION
                '0006 to''xtatildi: % ta talabada program_id NULL. Sabab — '
                'catalog_items ichida students.department kodiga mos PROGRAM '
                'yozuvi yo''q. Avval yetishmagan yo''nalishni katalogga qo''shib '
                'backfill qiling, keyin migratsiyani qayta ishga tushiring.', n;
        END IF;
    END $$""",
    """DO $$
    DECLARE n bigint;
    BEGIN
        SELECT count(*) INTO n FROM jobs WHERE target_program_id IS NULL;
        IF n > 0 THEN
            RAISE EXCEPTION
                '0006 to''xtatildi: % ta vakansiyada target_program_id NULL. '
                'catalog_items ichida jobs.target_department kodiga mos PROGRAM '
                'yozuvi yo''q.', n;
        END IF;
    END $$""",
]

# ── 4. CONSTRAINT ───────────────────────────────────────────────────────────
CONSTRAIN = [
    "ALTER TABLE students ALTER COLUMN program_id SET NOT NULL",
    "ALTER TABLE jobs ALTER COLUMN target_program_id SET NOT NULL",
    # Eski enum ustunlari — muzlatilgan snapshot, boshqa yozilmaydi.
    "ALTER TABLE students ALTER COLUMN department DROP NOT NULL",
    "ALTER TABLE jobs ALTER COLUMN target_department DROP NOT NULL",
    # Indekslarni ishlatiladigan ustunga ko'chirish (ORM'da ham e'lon qilingan).
    "DROP INDEX IF EXISTS idx_students_department_gpa",
    "CREATE INDEX idx_students_program_gpa ON students (program_id, current_gpa)",
    "DROP INDEX IF EXISTS idx_jobs_status_dept",
    "CREATE INDEX idx_jobs_status_program ON jobs (status, target_program_id)",
]

UPGRADE = EXPAND + BACKFILL + GUARDS + CONSTRAIN

# ── DOWNGRADE ───────────────────────────────────────────────────────────────
# Snapshot ustunlari saqlanib qolgani uchun teskari yo'l ma'lumot yo'qotmaydi.
# DIQQAT: 0006 dan KEYIN yaratilgan qatorlarda `department` NULL bo'ladi —
# downgrade ularni katalog kodidan qayta tiklaydi.
DOWNGRADE = [
    """UPDATE students s SET department = ci.code::department_type
        FROM catalog_items ci
        WHERE s.department IS NULL AND ci.id = s.program_id
          AND ci.code = ANY (enum_range(NULL::department_type)::text[])""",
    """UPDATE jobs j SET target_department = ci.code::department_type
        FROM catalog_items ci
        WHERE j.target_department IS NULL AND ci.id = j.target_program_id
          AND ci.code = ANY (enum_range(NULL::department_type)::text[])""",
    # Enumda mavjud bo'lmagan yangi yo'nalishni qaytarib bo'lmaydi — baland
    # ovozda to'xtaymiz, jimgina ma'lumot yo'qotmaymiz.
    """DO $$
    DECLARE n bigint;
    BEGIN
        SELECT count(*) INTO n FROM students WHERE department IS NULL;
        IF n > 0 THEN
            RAISE EXCEPTION
                'downgrade imkonsiz: % ta talabaning yo''nalishi department_type '
                'enumida yo''q (0006 dan keyin katalogga qo''shilgan). Enumga '
                'qo''lda qiymat qo''shib qayta urinib ko''ring.', n;
        END IF;
    END $$""",
    "DROP INDEX IF EXISTS idx_jobs_status_program",
    "CREATE INDEX idx_jobs_status_dept ON jobs (status, target_department)",
    "DROP INDEX IF EXISTS idx_students_program_gpa",
    "CREATE INDEX idx_students_department_gpa ON students (department, current_gpa)",
    "ALTER TABLE jobs ALTER COLUMN target_department SET NOT NULL",
    "ALTER TABLE students ALTER COLUMN department SET NOT NULL",
    "ALTER TABLE jobs ALTER COLUMN target_program_id DROP NOT NULL",
    "ALTER TABLE students ALTER COLUMN program_id DROP NOT NULL",
    "ALTER TABLE jobs DROP COLUMN IF EXISTS target_program_id",
]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
