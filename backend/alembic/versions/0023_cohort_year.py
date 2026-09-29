"""kurs hisoblanadi — students.cohort_year (egasi qarori, 2026-09-25)

Revision ID: 0023
Revises: 0022
Create Date: 2026-09-25

MUAMMO: `students.course_year` qotirilgan son edi — 2025-yil bahorida "1-kurs"
degan talaba 2026-yil bahorida ham 1-kurs bo'lib turardi. Uni har sentabrda
yangilaydigan vazifa unutilsa butun hisobot jimgina noto'g'ri bo'lardi.

YECHIM: saqlanadi — 1-kursni boshlagan o'quv yili (`cohort_year`); kurs
`app/core/academic.py` da hisoblanadi (o'quv yili 1-sentabrda, Asia/Tashkent).

Mavjud qatorlar: `cohort = joriy o'quv yili - course_year + 1` (5 = bitirgan
ham shu formulaga tushadi va hisoblashda 5 bo'lib qoladi).
"""
from __future__ import annotations

from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None

# Joriy o'quv yili SQL'da — `academic.academic_year()` bilan bir xil qoida.
_ACADEMIC_YEAR = (
    "(EXTRACT(YEAR FROM (now() AT TIME ZONE 'Asia/Tashkent'))::int"
    " - CASE WHEN EXTRACT(MONTH FROM (now() AT TIME ZONE 'Asia/Tashkent')) < 9 THEN 1 ELSE 0 END)"
)

UPGRADE = [
    "ALTER TABLE students ADD COLUMN cohort_year SMALLINT",
    f"UPDATE students SET cohort_year = {_ACADEMIC_YEAR} - course_year + 1 WHERE course_year IS NOT NULL",
    "ALTER TABLE students DROP CONSTRAINT IF EXISTS ck_students_course_year_range",
    "ALTER TABLE students DROP COLUMN course_year",
]

DOWNGRADE = [
    "ALTER TABLE students ADD COLUMN course_year SMALLINT",
    f"UPDATE students SET course_year = LEAST(GREATEST({_ACADEMIC_YEAR} - cohort_year + 1, 1), 5)"
    " WHERE cohort_year IS NOT NULL",
    "ALTER TABLE students ADD CONSTRAINT ck_students_course_year_range"
    " CHECK (course_year IS NULL OR (course_year >= 1 AND course_year <= 5))",
    "ALTER TABLE students DROP COLUMN cohort_year",
]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
