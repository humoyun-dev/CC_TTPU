"""outbox xabariga tugmalar — kuzatuv savoli uchun (reja §11)

Revision ID: 0008
Revises: 0007
Create Date: 2026-09-20

NEGA: reja §11 kuzatuv savolining javobini "bir martalik identifikator bilan"
tekshirishni talab qiladi va "eski tugma yangi bosqichni o'zgartirmasin"
deydi — ya'ni savol TUGMA bilan yuboriladi. Lekin `notification_outbox` da
tugma uchun joy yo'q edi: faqat `template_key`, `payload`, `language`.

IKKI YO'L bor edi va biri tanlandi:

  (a) Kuzatuv outboxni CHETLAB O'TIB, to'g'ridan-to'g'ri Telegram API'ga
      yuborsin. Bu oson, lekin reja §9 ning butun ishonchlilik apparatini
      (tranzaksion yozuv, dedup, retry/backoff, `provider_message_id`)
      YO'QOTADI: DB rollback bo'lsa xabar ketib qolardi, provayder xatosi
      qayta urinishga tushmasdi.

  (b) Outbox kengaytirilsin. Bitta JSONB ustun, va butun navbat mexanizmi
      kuzatuv uchun ham ishlaydi.

(b) tanlandi.

FORMAT: `[{"text_key": "...", "callback_data": "..."}]`. Matn KALITI
saqlanadi, matnning o'zi emas — xabar yetkazish paytida foydalanuvchi tilida
renderlanadi (`payload` bilan bir xil mantiq).

FAQAT TELEGRAM: pochtada tugma yo'q. Telegram bog'lanmagan talaba savolni
pochtadan matn sifatida oladi va javobni WEB'da beradi
(`/followups/pending` -> `/followups/{token}/answer`). Shuning uchun tugma
yo'qligi yetkazishni BUZMAYDI — `notification_tasks` tugmani mavjud bo'lsa
qo'shadi, bo'lmasa oddiy matn yuboradi.
"""
from __future__ import annotations

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


UPGRADE = [
    "ALTER TABLE notification_outbox "
    "ADD COLUMN buttons JSONB NOT NULL DEFAULT '[]'::jsonb",
    # Kuzatuv navbati uchun QISMLI indeks: worker faqat to'xtatilmagan va
    # muddati kelgan vazifalarni oladi. To'liq indeks bo'lsa yopilgan
    # nomzodliklarning eski qatorlari ham skanerlanardi.
    "CREATE INDEX IF NOT EXISTS idx_followups_due_active "
    "ON followup_tasks (next_send_at) "
    "WHERE stopped_at IS NULL AND flagged_for_staff = false",
]

DOWNGRADE = [
    "DROP INDEX IF EXISTS idx_followups_due_active",
    "ALTER TABLE notification_outbox DROP COLUMN IF EXISTS buttons",
]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
