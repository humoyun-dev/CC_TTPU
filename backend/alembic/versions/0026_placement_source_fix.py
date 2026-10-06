"""Talaba yoki korxona aytgan ish boshlash "markaz tasdiqlagan" emas (qaror JZ, 2026-10-05)

Revision ID: 0026
Revises: 0025
Create Date: 2026-10-05

MUAMMO: nomzodlik STARTED bo'lganda bandlik surati (`employment_surveys`,
`idempotency_key = placement:<nomzodlik>`) har doim `PLACEMENT` manbai bilan
yozilardi — `outcome_source` STUDENT yoki EMPLOYER bo'lsa ham. Hisobot
(`students_report`) `PLACEMENT` ni "markaz tasdiqlagan" deb sanaydi, pilot
hisoboti esa xuddi shu joylashishni "talaba aytgan" deb ko'rsatardi — bir
raqam ikki hisobotda ikki xil. Kod tuzatildi (`candidacy_service`); bu
migratsiya MAVJUD qatorlarni `SURVEY` (tasdiqlanmagan) ga o'tkazadi.

DOWNGRADE — hech narsa qilmaydi: noto'g'ri manbani qaytarishning ma'nosi yo'q.
"""
from __future__ import annotations

from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE employment_surveys s SET source = 'SURVEY'"
        " FROM applications a"
        " WHERE s.idempotency_key = 'placement:' || a.id::text"
        " AND s.source = 'PLACEMENT'"
        " AND a.outcome_source IS NOT NULL AND a.outcome_source <> 'STAFF'"
    )


def downgrade() -> None:
    pass
