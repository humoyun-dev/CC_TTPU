"""botda ro'yxatdan o'tish anketasi — har qadam bazada (loyiha egasi, 2026-09-24)

Revision ID: 0022
Revises: 0021
Create Date: 2026-09-24

MUAMMO: ro'yxatdan o'tish profil yaratilishi bilan tugardi, ariza esa menyudagi
alohida tugma edi — talaba "ro'yxatdan o'tdim, ariza qani?" deb qolardi.
Javoblar Redis FSM'da yashardi: yarim yo'lda qolgan talabani xodim ko'rmasdi
va unga qo'ng'iroq qilib to'ldirib bera olmasdi.

YECHIM:
  - `registration_drafts` — har javob DARHOL yoziladi; qaysi qadamda qolgani
    (`step`) xodimga ko'rinadi, talaba qaytsa shu joydan davom etadi;
  - talabaning yangi maydonlari: tug'ilgan sana, jins, korxonaga ulashishga
    roziligi, reestr tasdig'ini QO'LDA bergan xodim;
  - reestrga tug'ilgan sana: tasdiqlash ID + ism + sana bo'yicha (egasi
    qarori). 0016 da sana ma'lumot minimizatsiyasi uchun import QILINMAGAN
    edi — endi aynan tekshiruv uchun kerak, shuning uchun olinadi;
  - GPA va bitirish yili IXTIYORIY: botda so'ralmaydi (egasi qarori), saralash
    ularni "ma'lumot yo'q" deb ko'rsatadi, "mos emas" deb emas;
  - hujjat turi `EMPLOYMENT_PROOF` — ishlayotganini tasdiqlovchi hujjat.

DOWNGRADE: `doc_type_enum` dan qiymat o'chirilmaydi (PostgreSQL bilmaydi, 0019
bilan bir xil). GPA/yil bo'sh qatorlar bo'lsa NOT NULL qaytmaydi va downgrade
XATO beradi — soxta qiymat to'qib qo'yishdan ko'ra shu to'g'ri.
"""
from __future__ import annotations

from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


UPGRADE = [
    "CREATE TYPE gender_enum AS ENUM ('MALE', 'FEMALE')",
    "ALTER TABLE students ADD COLUMN birth_date DATE",
    "ALTER TABLE students ADD COLUMN gender gender_enum",
    # NULL = so'ralmagan (0022 dan oldingi talaba) — ulashish nomzodlik
    # rozilig'i bilan boshqarilgan; FALSE = talaba "yo'q" dedi.
    "ALTER TABLE students ADD COLUMN share_with_employers BOOLEAN",
    "ALTER TABLE students ADD COLUMN registry_verified_by UUID REFERENCES users(id) ON DELETE SET NULL",
    "ALTER TABLE students ALTER COLUMN current_gpa DROP NOT NULL",
    "ALTER TABLE students ALTER COLUMN graduation_year DROP NOT NULL",
    "ALTER TABLE student_registry ADD COLUMN birth_date DATE",
    """CREATE TABLE registration_drafts (
        user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        answers JSONB NOT NULL DEFAULT '{}',
        step VARCHAR(40),
        completed_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )""",
    # Xodim ro'yxati: "chala qolganlar, oxirgi harakat bo'yicha".
    "CREATE INDEX idx_registration_drafts_open ON registration_drafts (updated_at DESC) "
    "WHERE completed_at IS NULL",
]

DOWNGRADE = [
    "DROP TABLE IF EXISTS registration_drafts",
    "ALTER TABLE student_registry DROP COLUMN IF EXISTS birth_date",
    "ALTER TABLE students ALTER COLUMN graduation_year SET NOT NULL",
    "ALTER TABLE students ALTER COLUMN current_gpa SET NOT NULL",
    "ALTER TABLE students DROP COLUMN IF EXISTS registry_verified_by",
    "ALTER TABLE students DROP COLUMN IF EXISTS share_with_employers",
    "ALTER TABLE students DROP COLUMN IF EXISTS gender",
    "ALTER TABLE students DROP COLUMN IF EXISTS birth_date",
    "DROP TYPE IF EXISTS gender_enum",
]


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE doc_type_enum ADD VALUE IF NOT EXISTS 'EMPLOYMENT_PROOF'")
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
