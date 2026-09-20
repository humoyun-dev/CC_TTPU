"""eskalatsiya holati — followup_tasks.escalated_at (reja §13)

Revision ID: 0012
Revises: 0011
Create Date: 2026-09-20

MUAMMO: eskalatsiya "yuborildimi?" savoliga javob FAQAT outbox
qatorining `dedup_key` ida edi (`followup_overdue:{task}:{user}`).

Bu ikki jihatdan noto'g'ri:

  1. OUTBOX — NAVBAT, arxiv emas. Jadval cheksiz o'sadi va bir kun
     tozalash (retention) kerak bo'ladi. Tozalash kunida esa BARCHA
     eski kechikkan vazifa QAYTA eskalatsiya qiladi — bir necha yuz
     xabar bir tikda. "Xabar ketdimi" holatini navbatda saqlash mumkin
     emas.
  2. So'rov CHEKLANMAGAN edi: har tikda barcha kechikkan vazifa BITTA
     tranzaksiyada qayta ko'rilardi (+ har biri uchun `db.get(User)`).
     Cheklov qo'yish esa ustunsiz IMKONSIZ: allaqachon eskalatsiya
     qilingan qatorlar birinchi N o'rinni abadiy egallab, keyingilari
     hech qachon navbatga kelmasdi (starvation).

YECHIM: ustun. Endi so'rov `escalated_at IS NULL` bilan filtrlanadi,
ya'ni ish MIQDORI kamayib boradi va cheklov xavfsiz.

`flag_for_staff` ustunni `NULL` ga QAYTARADI: vazifa qayta belgilansa
(yangi bosqich, yangi sabab) yangi eskalatsiya kerak.

BACKFILL YO'Q va bu ataylab: mavjud kechikkan vazifalar uchun xabar
HALI KETMAGAN (eskalatsiya shu relizda paydo bo'ldi), ya'ni `NULL`
to'g'ri boshlang'ich holat. Migratsiyadan keyingi birinchi tik ularga
xabar yuboradi — bu kutilgan xatti-harakat.
"""
from __future__ import annotations

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


UPGRADE = [
    "ALTER TABLE followup_tasks ADD COLUMN escalated_at TIMESTAMPTZ",
    # Worker navbati: FAQAT belgilangan, to'xtatilmagan va hali
    # eskalatsiya qilinmagan qatorlar.
    """CREATE INDEX idx_followups_escalation ON followup_tasks (due_at)
       WHERE flagged_for_staff AND stopped_at IS NULL AND escalated_at IS NULL""",
]

DOWNGRADE = [
    "DROP INDEX IF EXISTS idx_followups_escalation",
    "ALTER TABLE followup_tasks DROP COLUMN IF EXISTS escalated_at",
]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
