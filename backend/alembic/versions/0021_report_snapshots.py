"""pilot suratlari — report_snapshots (reja 6-bosqich)

Revision ID: 0021
Revises: 0020
Create Date: 2026-09-24

Qabul mezoni: "hisobotdagi har raqam boshlang'ich yozuvlarga bog'langan;
noma'lum natijalar alohida; pilot boshlanishi bilan TAQQOSLASH mavjud".

MUAMMO: boshlang'ich o'lchov faqat CLI orqali FAYLGA saqlanardi
(`scripts/baseline.py --save`). Fayl konteyner ichida qoladi — image qayta
qurilsa yo'qoladi, rahbar esa uni panelda umuman ko'rmaydi. Taqqoslash
qilinmay qolardi.

YECHIM: surat bazada — hisobot funksiyasining O'Z natijasi (JSONB), qachon,
kim, qaysi oraliq uchun va izoh ("Pilot yakuni: keyingi bosqichda ...").
Surat O'ZGARMAYDI: taqqoslash asosi keyin tahrirlansa taqqoslash ma'nosiz.
"""
from __future__ import annotations

from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


UPGRADE = [
    """CREATE TABLE report_snapshots (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        kind VARCHAR(20) NOT NULL DEFAULT 'pilot',
        label VARCHAR(120) NOT NULL CHECK (length(btrim(label)) > 0),
        note TEXT,
        period_from DATE,
        period_to DATE,
        metrics JSONB NOT NULL,
        taken_by UUID REFERENCES users(id) ON DELETE SET NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )""",
    "CREATE INDEX idx_report_snapshots_kind ON report_snapshots (kind, created_at DESC)",
]

DOWNGRADE = ["DROP TABLE IF EXISTS report_snapshots"]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
