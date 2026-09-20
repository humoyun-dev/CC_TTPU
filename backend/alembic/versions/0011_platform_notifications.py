"""ilova ichidagi bildirishnomalar — notification_outbox.read_at (reja §9)

Revision ID: 0011
Revises: 0010
Create Date: 2026-09-20

MUAMMO (kelishtirilmagan ikki talab). Reja §9: "Platforma xabarnomasi
bo'lsin; Telegram bog'lanmagan bo'lsa bu kanalni alohida qayd et."
Qaror S esa `PLATFORM` kanalini doiradan chiqargan edi — sababi
haqiqiy: o'quvchisi ham, ekrani ham yo'q edi, ya'ni bunday qator
abadiy `PENDING` turib har tikda qayta urinardi.

Ikkisi shu migratsiyada kelishtiriladi.

YECHIM: ilova ichidagi ro'yxat — outbox ustidagi KO'RINISH, alohida
kanal emas. Foydalanuvchiga tegishli BARCHA qator (kanalidan qat'i
nazar) `GET /notifications` da ko'rinadi, `read_at` esa o'qilganini
belgilaydi.

NEGA ALOHIDA `PLATFORM` KANALI EMAS (ya'ni har xabarni ikki marta
navbatga qo'yish emas):
  1. har `enqueue` chaqiruvi "platformaga ham yozamizmi?" degan qarorni
     takrorlashi kerak bo'lardi — 20+ joyda, va bittasi unutilsa
     foydalanuvchi o'sha xabarni ilovada KO'RMASDI;
  2. ikki qator bitta hodisa uchun `dedup_key` ni ikkiga bo'ladi va
     "bitta hodisa — bitta xabar" qoidasi (reja §9) buziladi;
  3. eng muhimi: Telegram yetkazilmagan (bog'lanmagan, xato, SKIPPED)
     qator AYNAN ilovada ko'rinishi kerak. Ko'rinish sxemasida bu
     O'ZI-O'ZIDAN ishlaydi; ikki kanal sxemasida esa "yuborilmadi, lekin
     platformaga yozilmadi" teshigi paydo bo'lardi.

`PLATFORM` enum qiymati SAQLANADI va endi MA'NOLI: "faqat ilovada,
yuborish kerak emas" (`SENDABLE` ga kirmaydi -> `SKIPPED`, qayta
urinish yo'q). Qiymatni PG enumdan olib tashlash tipni qayta qurishni
talab qiladi va foyda bermaydi.

O'QILMAGANLAR uchun QISMLI indeks: "nishondagi son" har sahifa
yuklanishida so'raladi, ya'ni eng tez-tez ishlaydigan so'rov.
"""
from __future__ import annotations

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


UPGRADE = [
    "ALTER TABLE notification_outbox ADD COLUMN read_at TIMESTAMPTZ",
    """CREATE INDEX idx_outbox_unread ON notification_outbox (recipient_user_id)
       WHERE read_at IS NULL""",
]

DOWNGRADE = [
    "DROP INDEX IF EXISTS idx_outbox_unread",
    "ALTER TABLE notification_outbox DROP COLUMN IF EXISTS read_at",
]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
