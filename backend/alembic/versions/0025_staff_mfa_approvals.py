"""tashkilot: xodim hisobi, ikki bosqichli kirish (2FA) va rahbar tasdig'i

Revision ID: 0025
Revises: 0024
Create Date: 2026-10-05

XODIM HISOBI. `users` da xodim uchun ism (`full_name`) yo'q edi — xodimlar
ro'yxatida faqat login ko'rinardi. `last_login_at` — kim tizimdan
foydalanayotganini rahbar ko'rsin (va tark etilgan hisob topilsin).

2FA (TOTP, RFC 6238). Sir SHIFRLANGAN holda saqlanadi (`core/totp.py`).
`totp_last_step` — bir kodni ikki marta ishlatishdan himoya (replay).
`recovery_codes` — bir martalik tiklash kodlarining XESHI (ochiq matn emas).

RAHBAR TASDIG'I (`approvals`). Koordinatorning yuqori ta'sirli amali
(ariza yopish, ro'yxatni korxonaga taqdim etish) darhol bajarilmaydi —
tasdiq so'rovi bo'lib turadi va bo'lim rahbari qaror qiladi. `kind` va
`status` — VARCHAR + CHECK (PG enum emas): ro'yxat kengayishi mumkin.
Qismli UNIQUE: bitta ob'ekt uchun bir vaqtda BITTA kutilayotgan so'rov.
"""
from __future__ import annotations

from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None

UPGRADE = [
    "ALTER TABLE users ADD COLUMN full_name VARCHAR(150)",
    "ALTER TABLE users ADD COLUMN last_login_at TIMESTAMPTZ",
    "ALTER TABLE users ADD COLUMN totp_secret VARCHAR(255)",
    "ALTER TABLE users ADD COLUMN totp_enabled_at TIMESTAMPTZ",
    "ALTER TABLE users ADD COLUMN totp_last_step BIGINT",
    "ALTER TABLE users ADD COLUMN recovery_codes JSONB NOT NULL DEFAULT '[]'::jsonb",
    """
    CREATE TABLE approvals (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        kind VARCHAR(40) NOT NULL,
        target_type VARCHAR(40) NOT NULL,
        target_id UUID NOT NULL,
        payload JSONB NOT NULL DEFAULT '{}'::jsonb,
        status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
        requested_by UUID NOT NULL REFERENCES users(id),
        decided_by UUID REFERENCES users(id),
        decision_note TEXT,
        decided_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        CONSTRAINT ck_approvals_kind CHECK (kind IN ('REQUEST_CLOSURE', 'LIST_SHARE')),
        CONSTRAINT ck_approvals_status
            CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED', 'CANCELLED')),
        CONSTRAINT ck_approvals_decided
            CHECK ((status = 'PENDING') = (decided_at IS NULL))
    )
    """,
    "CREATE UNIQUE INDEX uq_approvals_pending_target ON approvals (kind, target_id)"
    " WHERE status = 'PENDING'",
    "CREATE INDEX ix_approvals_status_created ON approvals (status, created_at)",
    "CREATE INDEX ix_approvals_requested_by ON approvals (requested_by)",
]

DOWNGRADE = [
    "DROP TABLE approvals",
    "ALTER TABLE users DROP COLUMN recovery_codes",
    "ALTER TABLE users DROP COLUMN totp_last_step",
    "ALTER TABLE users DROP COLUMN totp_enabled_at",
    "ALTER TABLE users DROP COLUMN totp_secret",
    "ALTER TABLE users DROP COLUMN last_login_at",
    "ALTER TABLE users DROP COLUMN full_name",
]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
