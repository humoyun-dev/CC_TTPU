"""sessiya bekor qilish — users.token_version (reja §13)

Revision ID: 0009
Revises: 0008
Create Date: 2026-09-20

MUAMMO: JWT da `jti` ham, versiya ham yo'q edi. Ya'ni parol o'zgartirilganda
yoki hisob o'chirilganda ESKI TOKENLAR muddati tugagunicha ISHLASHDA DAVOM
ETARDI (`ACCESS_TOKEN_EXPIRE_MINUTES`). Reja §13: "Parolni tiklash, zarur
sessiya bekor qilish va mavjud auth qarzlarini yop."

Falokat sahnasi: talabaning telefoni o'g'irlandi, u parolni o'zgartirdi va
"endi xavfsiz" deb o'yladi. O'g'ri esa qo'lidagi token bilan profil, hujjat
va rozilik oqimiga kirishda davom etardi.

YECHIM: `token_version` ustuni + JWT'dagi `tv` da'vosi. Har token o'zi
berilgan paytdagi versiyani olib yuradi; server DB'dagi versiya bilan
solishtiradi. Versiya oshirilsa BARCHA eski tokenlar darhol yaroqsiz.

NEGA Redis blacklist EMAS: blacklist har token uchun yozuv talab qiladi va
Redis o'chsa tokenlar qayta tiriladi. Bitta butun son esa DB'da, biznes
ma'lumoti bilan BIR XIL tranzaksiyada o'zgaradi — parol o'zgarishi rollback
bo'lsa versiya ham qaytadi.

CHEGARA: bu "bitta qurilmadan chiqish" emas — versiya oshirilganda
FOYDALANUVCHINING BARCHA sessiyalari tugaydi. Qurilma bo'yicha bekor qilish
har token uchun ID saqlashni talab qiladi va birinchi relizga kirmaydi.
"""
from __future__ import annotations

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


UPGRADE = [
    "ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 0",
]

DOWNGRADE = [
    "ALTER TABLE users DROP COLUMN IF EXISTS token_version",
]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
