"""OTP -> parol autentifikatsiyasi: users.username, password_hash, email_verified

Revision ID: 0004
Revises: 0003
Create Date: 2026-09-16

Xodim `username` bilan, talaba @turin.uz pochtasi bilan kiradi; ikkalasi ham parol.
Mavjud qatorlar `email_verified = TRUE` bilan belgilanadi — ular OTP davrida
yaratilgan va bu o'zgarish tufayli kirishdan mahrum bo'lmasligi kerak.
`password_hash` ataylab NULLable: parolsiz hisob KIRA OLMAYDI (ilova qatlami
tekshiradi), lekin migratsiya mavjud ma'lumotni buzmaydi.

asyncpg bitta prepared statement'da bir nechta buyruqni bajara olmaydi — gaplar
bittalab yuboriladi.
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = [
    "ALTER TABLE users ADD COLUMN username VARCHAR(50)",
    "ALTER TABLE users ADD COLUMN password_hash VARCHAR(255)",
    "ALTER TABLE users ADD COLUMN email_verified BOOLEAN NOT NULL DEFAULT FALSE",
    # Qisman unikallik: username NULL bo'lgan talabalar bir-biriga xalaqit bermaydi
    # (PostgreSQL'da bir nechta NULL unique indeksga sig'adi).
    "CREATE UNIQUE INDEX uq_users_username ON users (username)",
    # OTP davridagi hisoblar allaqachon "tasdiqlangan" deb hisoblanadi.
    "UPDATE users SET email_verified = TRUE",
]

DOWNGRADE = [
    "DROP INDEX IF EXISTS uq_users_username",
    "ALTER TABLE users DROP COLUMN IF EXISTS email_verified",
    "ALTER TABLE users DROP COLUMN IF EXISTS password_hash",
    "ALTER TABLE users DROP COLUMN IF EXISTS username",
]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
