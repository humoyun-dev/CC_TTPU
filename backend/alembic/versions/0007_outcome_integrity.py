"""natija qaydi butunligi — STARTED yarim to'ldirilgan bo'lmasin

Revision ID: 0007
Revises: 0006
Create Date: 2026-09-19

NEGA: reja §9 "STARTED uchun korxona, lavozim, boshlash sanasi, natija manbai
va qayd etgan xodim saqlansin" deb talab qiladi. Ustunlar 0005 da qo'shilgan,
lekin HECH QANDAY cheklov yo'q edi — `applications` jadvalida umuman CHECK
yo'q.

Xavf jim: yarim to'ldirilgan `STARTED` qator ("ish boshladi, lekin qayerda va
qachon noma'lum") hisobotda SON bo'lib turadi, ya'ni "ish boshlaganlar: 12"
deb ko'rsatadi, lekin korxona kesimida ularni ko'rsatib bo'lmaydi. Xato emas,
shunchaki ma'nosiz raqam.

`candidacy_service.record_outcome` bu maydonlarni allaqachon MAJBURIY qiladi.
CHECK esa boshqa yo'llarni qoplaydi: xom SQL, ma'lumot ko'chirish skripti,
yoki kelgusida yozilgan ikkinchi endpoint. Reja §5 ruhi: cheklov ilovada emas,
BAZADA bo'lsin.

IKKINCHI CHECK: `shared_at`. `candidate_lists` da `ck_lists_shared_needs_time`
allaqachon bor, `applications` da ekvivalenti yo'q edi — va aynan shu sababli
`share()` `candidacy.shared_at` ni yozishni unutgani JIMGINA o'tib ketdi
(holat `SHARED`, vaqt `NULL`). Kuzatuv navbati (reja §11) va hisobotlar shu
ustunga tayanadi.

BACKFILL: mavjud nomuvofiq qatorlar avval TUZATILADI, keyin CHECK qo'yiladi —
aks holda `ALTER TABLE ... ADD CONSTRAINT` mavjud qatorlarda yiqilardi va
migratsiya yarim yo'lda to'xtardi.
"""
from __future__ import annotations

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


UPGRADE = [
    # ── 1. shared_at backfill: holat SHARED (yoki undan keyin), vaqt NULL ──
    #
    # `updated_at` ishlatiladi — aniq payt emas, lekin mavjud yagona yaqin
    # qiymat. Buni baholashda hisobot o'quvchisi bilishi kerak, shuning uchun
    # migratsiya izohida yozilgan.
    """UPDATE applications
       SET shared_at = updated_at
       WHERE shared_at IS NULL
         AND candidacy_status IN ('SHARED', 'INTERVIEW', 'OFFERED', 'STARTED')""",
    # ── 2. STARTED to'liqligi backfill: to'ldirib bo'lmaydigan qatorlar ──
    #
    # Yarim to'ldirilgan `STARTED` qatorni "to'ldirish" uchun ma'lumot yo'q
    # (qaysi korxona, qaysi lavozim?). Uni `OFFERED` ga qaytaramiz: bu
    # YO'QOTISH emas — "ish taklifi berilgan" fakti saqlanadi, "boshladi"
    # da'vosi esa tasdiqlanmagani uchun olib tashlanadi. Sabab ustunga
    # yoziladi, ya'ni keyin qo'lda tuzatish mumkin.
    """UPDATE applications
       SET candidacy_status = 'OFFERED',
           status_reason = coalesce(status_reason || ' | ', '')
               || '0007: STARTED qaydi to''liq emas edi (korxona/lavozim/sana '
               || 'yo''q) — tasdiqlanmagan holat qaytarildi',
           started_on = NULL,
           started_company_id = NULL,
           started_position = NULL
       WHERE candidacy_status = 'STARTED'
         AND (started_on IS NULL
              OR started_company_id IS NULL
              OR btrim(coalesce(started_position, '')) = '')""",
    # ── 3. Cheklovlar ──
    """ALTER TABLE applications
       ADD CONSTRAINT ck_applications_shared_needs_time
       CHECK (
           candidacy_status NOT IN ('SHARED', 'INTERVIEW', 'OFFERED', 'STARTED')
           OR shared_at IS NOT NULL
       )""",
    """ALTER TABLE applications
       ADD CONSTRAINT ck_applications_started_needs_details
       CHECK (
           candidacy_status <> 'STARTED'
           OR (started_on IS NOT NULL
               AND started_company_id IS NOT NULL
               AND btrim(coalesce(started_position, '')) <> ''
               AND outcome_source IS NOT NULL
               AND outcome_recorded_by IS NOT NULL)
       )""",
    # ── 4. Natija manbai qiymatlari ──
    #
    # Ustun `VARCHAR(20)` bo'lib qoladi (PG enum EMAS): qiymatlar ro'yxati
    # kengayishi mumkin (Bosqich 6 da `EMPLOYER` havolasi orqali kelgan
    # tasdiq) va har safar `ALTER TYPE` yozishdan CHECK arzon. Lekin
    # tekshirilmagan erkin matn ham yaramaydi: "staff"/"STAFF"/"officer"
    # bir xil ma'noda uch xil qiymat bo'lib, reja §12 dagi "o'zi bildirgan /
    # markaz tasdiqlagan" ajratmasi buzilardi.
    "UPDATE applications SET outcome_source = upper(btrim(outcome_source)) "
    "WHERE outcome_source IS NOT NULL",
    """ALTER TABLE applications
       ADD CONSTRAINT ck_applications_outcome_source
       CHECK (outcome_source IS NULL
              OR outcome_source IN ('STAFF', 'STUDENT', 'EMPLOYER'))""",
]

DOWNGRADE = [
    "ALTER TABLE applications DROP CONSTRAINT IF EXISTS ck_applications_outcome_source",
    "ALTER TABLE applications DROP CONSTRAINT IF EXISTS ck_applications_started_needs_details",
    "ALTER TABLE applications DROP CONSTRAINT IF EXISTS ck_applications_shared_needs_time",
    # Backfill QAYTARILMAYDI: `shared_at` ni yana NULL qilish ma'lumot
    # yo'qotish bo'lardi, `OFFERED` ga qaytarilgan qatorlarni esa `STARTED`
    # ga tiklash uchun ma'lumot yo'q (aynan shu sababli qaytarilgan edi).
]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
