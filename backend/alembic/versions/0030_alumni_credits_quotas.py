"""bitiruvchi profili, amaliyot krediti, kompaniya kvotasi va STIR

Revision ID: 0030
Revises: 0029
Create Date: 2026-11-19

Dekan varag'i (Bandlik / Alumni / Amaliyot) talab qilgan maydonlar:
  - `alumni_profiles` — bitiruvchining ish joyi, kontakti, magistr/PhD, izoh va
    "dostup" belgisi (1 talaba = 1 qator);
  - `practice_requirements.credits` — amaliyot normasi necha kreditga teng
    (talabaning kreditini tizim soat progressidan hisoblaydi, qo'lda yozilmaydi);
  - `companies.stir`, `practice_quota`, `job_quota` — kompaniya STIR'i va
    amaliyot/ish uchun kvota.

Faqat qo'shiladi: mavjud qatorlarga tegilmaydi (DEFAULT bilan to'ldiriladi).
"""
from __future__ import annotations

from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


UPGRADE = [
    """CREATE TABLE alumni_profiles (
        student_id UUID PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
        workplace VARCHAR(255) NOT NULL DEFAULT '',
        position VARCHAR(255) NOT NULL DEFAULT '',
        contact VARCHAR(255) NOT NULL DEFAULT '',
        study_level VARCHAR(8) NOT NULL DEFAULT 'NONE'
            CHECK (study_level IN ('NONE', 'MASTER', 'PHD')),
        study_place VARCHAR(255) NOT NULL DEFAULT '',
        access_granted BOOLEAN NOT NULL DEFAULT FALSE,
        comment TEXT NOT NULL DEFAULT '',
        updated_by UUID REFERENCES users(id) ON DELETE SET NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""",
    """ALTER TABLE practice_requirements
        ADD COLUMN credits SMALLINT NOT NULL DEFAULT 10
        CONSTRAINT ck_practice_requirements_credits CHECK (credits BETWEEN 1 AND 100)""",
    """ALTER TABLE companies
        ADD COLUMN stir VARCHAR(9)
            CONSTRAINT ck_companies_stir CHECK (stir IS NULL OR stir ~ '^[0-9]{9}$'),
        ADD COLUMN practice_quota SMALLINT NOT NULL DEFAULT 0
            CONSTRAINT ck_companies_practice_quota CHECK (practice_quota BETWEEN 0 AND 10000),
        ADD COLUMN job_quota SMALLINT NOT NULL DEFAULT 0
            CONSTRAINT ck_companies_job_quota CHECK (job_quota BETWEEN 0 AND 10000)""",
]

DOWNGRADE = [
    """ALTER TABLE companies
        DROP COLUMN job_quota, DROP COLUMN practice_quota, DROP COLUMN stir""",
    "ALTER TABLE practice_requirements DROP COLUMN credits",
    "DROP TABLE alumni_profiles",
]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
