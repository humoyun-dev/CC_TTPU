"""ariza muddati eslatmasi — employment_requests.reminded_at (reja 2-bosqich)

Revision ID: 0014
Revises: 0013
Create Date: 2026-09-21

MUAMMO: arizaga muddat (`due_at`) qo'yish mumkin edi, lekin muddat
o'tganda HECH NARSA bo'lmasdi. Kechikkan ariza faqat navbatda ko'rinardi
— ya'ni koordinator o'zi qarab ko'rmaguncha bilmasdi. Muddat qo'yishning
butun ma'nosi esa "vaqtida eslatilsin" edi.

YECHIM: `followup_tasks.escalated_at` (0012) bilan BIR XIL dizayn —
"xabar ketdi" holati alohida ustunda.

NEGA OUTBOX `dedup_key` YETARLI EMAS: outbox — NAVBAT, arxiv emas.
Tozalash kunida (retention) barcha eski kechikkan ariza QAYTA eslatma
yuborardi — bir necha yuz xabar bir tikda.

TAKRORIY eslatma ATAYLAB yo'q: "har tikda yana bir xabar" holatida xodim
ularni o'qishni to'xtatadi va keyingi HAQIQIY eslatma ham e'tiborsiz
qoladi. Muddat O'ZGARTIRILSA ustun `NULL` ga qaytadi — yangi muddat
yangi eslatmaga haqli.

BACKFILL YO'Q: mavjud kechikkan arizalar uchun eslatma HALI KETMAGAN
(bu imkoniyat shu relizda paydo bo'ldi), ya'ni `NULL` to'g'ri boshlang'ich
holat. Migratsiyadan keyingi birinchi tik ularga xabar yuboradi.
"""
from __future__ import annotations

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


UPGRADE = [
    "ALTER TABLE employment_requests ADD COLUMN reminded_at TIMESTAMPTZ",
    # Worker navbati: FAQAT muddati bor, hali eslatilmagan va YOPILMAGAN
    # arizalar. Qismli indeks — bu jadvalning kichik qismi.
    """CREATE INDEX idx_requests_reminder ON employment_requests (due_at)
       WHERE due_at IS NOT NULL AND reminded_at IS NULL
             AND status NOT IN ('CLOSED', 'DRAFT')""",
]

DOWNGRADE = [
    "DROP INDEX IF EXISTS idx_requests_reminder",
    "ALTER TABLE employment_requests DROP COLUMN IF EXISTS reminded_at",
]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
