"""kanalga publish qaydi — jobs.channel_message_id (reja §7)

Revision ID: 0010
Revises: 0009
Create Date: 2026-09-20

MUAMMO: reja §7 qabul mezoni "yopiq vakansiya kanalga publish qilinmaydi"
deydi, lekin publish YO'LINING O'ZI yo'q edi — ya'ni mezon tekshirilmasdi.
Qo'riqchini yo'l bilan BIRGA qo'shish kerak: keyin qo'shiladigan qo'riqchi
kechikadi, chunki publish oldin ishga tushadi.

NEGA USTUN KERAK: publish TAKRORLANMASLIGI kerak. Kanalga ikkinchi post
ketsa, talabalar bir vakansiyani ikki marta ko'radi va biri eskirganda
(masalan muddat o'zgarsa) qaysi biri haqiqiy ekani bilinmaydi. Bu ustun
"allaqachon joylandi" degan YAGONA haqiqat manbasi.

NEGA OUTBOX EMAS: `notification_outbox.recipient_user_id` NOT NULL va
`users` ga FK. Kanal — foydalanuvchi emas. Uni outboxga sig'dirish uchun
ustunni nullable qilish va "manzil" ustuni qo'shish kerak bo'lardi, ya'ni
har bir bildirishnoma qatori uchun yangi, hech qachon ishlatilmaydigan
holat. Publish'ni xodim O'ZI bosadi va natijani DARHOL ko'radi — outboxning
qayta urinishi bu yerda foyda bermaydi (chaqiruvchi qayta bosa oladi).
Chegara: bu "yuborildi-yubormadi noaniq" holatini QOLDIRADI — timeout
bo'lsa ustun bo'sh qoladi va xodim qayta bosganda TAKROR post ketishi
mumkin. Shuning uchun `SendResult.ambiguous` xodimga matn bilan aytiladi.

`ALTER TABLE ... ADD COLUMN` nullable — qulf qisqa, backfill kerak emas
(hech bir vakansiya hali joylanmagan).
"""
from __future__ import annotations

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


UPGRADE = [
    "ALTER TABLE jobs ADD COLUMN channel_message_id VARCHAR(64)",
    "ALTER TABLE jobs ADD COLUMN channel_posted_at TIMESTAMPTZ",
    # PRIVATE vakansiya joylangan bo'lib QOLMASLIGI kerak — bu reja §7
    # mezonining BAZA DARAJASIDAGI kafolati. Servis qatlamidagi tekshiruv
    # kodni o'zgartirgan har kim uchun ishonchli emas; CHECK esa har qanday
    # yo'l bilan (migratsiya, qo'lda SQL, kelajakdagi endpoint) yozilgan
    # qatorni rad etadi.
    """ALTER TABLE jobs ADD CONSTRAINT ck_jobs_private_not_posted
       CHECK (visibility <> 'PRIVATE' OR channel_message_id IS NULL)""",
    # Ikkisi birga yoziladi yoki ikkisi ham bo'sh — yarim holat yo'q.
    """ALTER TABLE jobs ADD CONSTRAINT ck_jobs_channel_post_complete
       CHECK ((channel_message_id IS NULL) = (channel_posted_at IS NULL))""",
]

DOWNGRADE = [
    "ALTER TABLE jobs DROP CONSTRAINT IF EXISTS ck_jobs_channel_post_complete",
    "ALTER TABLE jobs DROP CONSTRAINT IF EXISTS ck_jobs_private_not_posted",
    "ALTER TABLE jobs DROP COLUMN IF EXISTS channel_posted_at",
    "ALTER TABLE jobs DROP COLUMN IF EXISTS channel_message_id",
]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
