"""korxonalar bilan aloqa tarixi — company_interactions (reja 2-bosqich)

Revision ID: 0018
Revises: 0017
Create Date: 2026-09-24

MUAMMO: korxona kartochkasida faqat KONTAKTLAR bor edi (kim bilan
gaplashish mumkin), lekin "oxirgi marta qachon gaplashdik va nima
kelishdik" hech qayerda yo'q edi. Bu `internal_notes` ga erkin matn
bo'lib yozilardi — sanasiz, muallifsiz, va ustiga yozilganda eskisi
yo'qolardi. Koordinator almashsa korxona bilan butun munosabat tarixi
uning xotirasi bilan ketardi.

YECHIM: har aloqa — alohida qator (tur, sana, xulosa, kontakt, muallif).
"Keyingi qadam" ixtiyoriy va MUDDATLI: muddat kelganda u mas'ul xodimning
ish joyida chiqadi. Reja qabul mezoni — "keyingi qadam aniq".

TARIX TAHRIRLANMAYDI: xulosani o'zgartirish yoki qatorni o'chirish yo'li
yo'q — noto'g'ri yozilgan bo'lsa yangi qator qo'shiladi. Faqat keyingi
qadamni "bajarildi" deb belgilash mumkin (`next_step_done_at`).

`contact_id` ON DELETE SET NULL: kontakt o'chirilsa (odam ishdan ketdi),
u bilan bo'lgan suhbat TARIXI qolishi kerak.
"""
from __future__ import annotations

from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


UPGRADE = [
    """CREATE TYPE interaction_kind_enum AS ENUM (
        'CALL', 'MEETING', 'EMAIL', 'MESSAGE', 'VISIT', 'OTHER')""",
    """CREATE TABLE company_interactions (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        company_id UUID NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
        contact_id UUID REFERENCES company_contacts(id) ON DELETE SET NULL,
        kind interaction_kind_enum NOT NULL,
        occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        summary TEXT NOT NULL CHECK (length(btrim(summary)) > 0),
        next_step TEXT,
        next_step_due DATE,
        next_step_done_at TIMESTAMPTZ,
        created_by UUID REFERENCES users(id) ON DELETE SET NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        -- Muddat keyingi qadamSIZ ma'nosiz: ish joyida "nima qilish kerak"
        -- bo'sh qator chiqardi.
        CONSTRAINT ck_interaction_due_needs_step
            CHECK (next_step_due IS NULL OR next_step IS NOT NULL)
    )""",
    "CREATE INDEX idx_company_interactions_company ON company_interactions "
    "(company_id, occurred_at DESC)",
    # Ish joyi so'rovi: FAQAT ochiq, muddatli qadamlar — jadvalning kichik qismi.
    """CREATE INDEX idx_company_interactions_open_step ON company_interactions
       (next_step_due) WHERE next_step_due IS NOT NULL AND next_step_done_at IS NULL""",
    "CREATE TRIGGER trg_company_interactions_updated BEFORE UPDATE ON "
    "company_interactions FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
]

DOWNGRADE = [
    "DROP TABLE IF EXISTS company_interactions",
    "DROP TYPE IF EXISTS interaction_kind_enum",
]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
