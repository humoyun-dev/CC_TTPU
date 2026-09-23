"""korxona bilan ishga olish jarayoni (reja 4-bosqich)

Revision ID: 0020
Revises: 0019
Create Date: 2026-09-24

Qabul mezoni: "korxona fikri koordinatorga qaytadi; nomzodning suhbatdan
yakuniy natijagacha tarixi saqlanadi".

1. KORXONA FIKRI — `employer_feedback`. Ilgari korxona havolada faqat
   "qiziqaman" tugmasini bosa olardi (`employer_access_logs`, izohsiz).
   "Rad etamiz — nega?", "suhbatga chaqiramiz — qachon?" degan javoblar
   telefon orqali kelib, hech qayerda qolmasdi. Endi qaror (qiziqadi /
   suhbatga chaqiradi / hozir emas / rad etadi), sabab kodi, izoh va qulay
   vaqt yoziladi. Fikr nomzodlik HOLATINI O'ZGARTIRMAYDI (reja §9: bosqichni
   faqat xodim qayd etadi) — koordinatorga ish sifatida qaytadi
   (`handled_at` bo'sh = hali ko'rilmagan).

2. SUHBATLAR — `interviews`. Suhbat vaqti, formati va joyi; talabaga xabar
   va 24 soat oldin eslatma (`reminded_at` — "xabar ketdi" holatining
   yagona manbasi, 0014 dagi kabi). Holat: rejalashtirilgan / bo'ldi /
   bekor / kelmadi.

3. TAKLIF VA RAD SABABI — `applications.outcome_reason_code` (tahlil uchun
   kod; erkin matn `status_reason` da qoladi) va `offer_details` (lavozim,
   maosh, boshlash sanasi). Kodlar ro'yxati kodda (`candidacy_service`) —
   PG enum emas, ro'yxat kengayadi.
"""
from __future__ import annotations

from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


UPGRADE = [
    """CREATE TABLE employer_feedback (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        application_id UUID NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
        access_link_id UUID REFERENCES employer_access_links(id) ON DELETE SET NULL,
        decision VARCHAR(16) NOT NULL
            CHECK (decision IN ('INTERESTED', 'INTERVIEW', 'NOT_NOW', 'REJECTED')),
        reason_code VARCHAR(32),
        comment TEXT,
        proposed_times TEXT,
        handled_at TIMESTAMPTZ,
        handled_by UUID REFERENCES users(id) ON DELETE SET NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        -- Rad etish SABABSIZ bo'lmaydi: "nega" javobsiz qolsa talaba ham,
        -- markaz ham keyingi safar nimani yaxshilashni bilmaydi.
        CONSTRAINT ck_feedback_reject_reason
            CHECK (decision <> 'REJECTED' OR reason_code IS NOT NULL)
    )""",
    "CREATE INDEX idx_employer_feedback_app ON employer_feedback (application_id, created_at)",
    # Ish joyi: faqat ko'rilmagan fikrlar — jadvalning kichik qismi.
    "CREATE INDEX idx_employer_feedback_open ON employer_feedback (created_at)"
    " WHERE handled_at IS NULL",
    """CREATE TABLE interviews (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        application_id UUID NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
        scheduled_at TIMESTAMPTZ NOT NULL,
        format VARCHAR(8) NOT NULL CHECK (format IN ('ONSITE', 'ONLINE', 'PHONE')),
        location TEXT,
        notes TEXT,
        status VARCHAR(12) NOT NULL DEFAULT 'SCHEDULED'
            CHECK (status IN ('SCHEDULED', 'DONE', 'CANCELLED', 'NO_SHOW')),
        result_note TEXT,
        reminded_at TIMESTAMPTZ,
        created_by UUID REFERENCES users(id) ON DELETE SET NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )""",
    "CREATE INDEX idx_interviews_app ON interviews (application_id, scheduled_at)",
    # Eslatma navbati: faqat rejalashtirilgan va hali eslatilmaganlar.
    "CREATE INDEX idx_interviews_reminder ON interviews (scheduled_at)"
    " WHERE status = 'SCHEDULED' AND reminded_at IS NULL",
    "CREATE TRIGGER trg_interviews_updated BEFORE UPDATE ON interviews "
    "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    """ALTER TABLE applications
        ADD COLUMN outcome_reason_code VARCHAR(32),
        ADD COLUMN offer_details JSONB""",
]

DOWNGRADE = [
    """ALTER TABLE applications
        DROP COLUMN IF EXISTS offer_details,
        DROP COLUMN IF EXISTS outcome_reason_code""",
    "DROP TABLE IF EXISTS interviews",
    "DROP TABLE IF EXISTS employer_feedback",
]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
