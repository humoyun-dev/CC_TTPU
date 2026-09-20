"""bandlik CRM — korxona, so'rovnoma, ariza, nomzodlar ro'yxati, rozilik, outbox

Revision ID: 0005
Revises: 0004
Create Date: 2026-09-18

Reja §5 (Bosqich 1). `expand → backfill → constraint` tartibi; ma'lumot yo'qolmaydi.

O'ZGARTIRILGAN XATTI-HARAKAT (reja §5 "moslashtirish aniq hujjatlashtiriladi"):

1. `applications.status` (`app_status_enum`) OLIB TASHLANDI va `candidacy_status`
   (`candidacy_status_enum`) bilan almashtirildi. Eski enum biznes holati bilan AI
   natijasini aralashtirardi: SHORTLISTED/RECOMMENDED — AI saralashining natijasi,
   ACCEPTED/REJECTED — biznes natijasi. Endi AI tomoni `ai_shortlisted_at` da.

   Backfill xaritasi:
       APPLIED     -> INTERNAL
       SHORTLISTED -> INTERNAL  + ai_shortlisted_at = updated_at
       RECOMMENDED -> SHARED    + ai_shortlisted_at = updated_at, shared_at = updated_at
       ACCEPTED    -> OFFERED
       REJECTED    -> REJECTED

   `ACCEPTED -> OFFERED` (STARTED emas): eski ma'lumot ish BOSHLANGANINI
   tasdiqlamaydi. `STARTED` faqat xodim qo'lda qayd etganda qo'yiladi (reja §9).

2. `applications` va `jobs` dagi `ON DELETE CASCADE` -> `RESTRICT`. Talaba yoki
   vakansiyani o'chirish nomzodlik tarixini yo'qotardi (reja §5). O'chirish
   o'rniga `archived_at` ishlatiladi.

3. `jobs.visibility` qo'shildi, mavjud qatorlar `PUBLIC` — ular allaqachon ochiq
   edi, ya'ni eski xatti-harakat saqlanadi.

DOWNGRADE CHEKLOVI: PostgreSQL ENUM turidan qiymatni OLIB TASHLAB bo'lmaydi.
`user_role.DEPARTMENT_HEAD` va `job_status_enum.CLOSED` downgrade'dan keyin
turida qolib ketadi (zararsiz — ularni ishlatadigan qator bo'lmaydi).

asyncpg bitta prepared statement'da bir nechta buyruqni bajara olmaydi — gaplar
bittalab yuboriladi.
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# ── 1. Mavjud ENUM turlarini kengaytirish ───────────────────────────────────
# PG 12+ da tranzaksiya ichida ruxsat etilgan; shart — yangi qiymat SHU
# tranzaksiyada ISHLATILMASLIGI. Quyida ularga qator yozilmaydi.
EXTEND_ENUMS = [
    "ALTER TYPE user_role ADD VALUE IF NOT EXISTS 'DEPARTMENT_HEAD' BEFORE 'SUPER_ADMIN'",
    "ALTER TYPE job_status_enum ADD VALUE IF NOT EXISTS 'CLOSED' BEFORE 'ARCHIVED'",
]

# ── 2. Yangi ENUM turlari ───────────────────────────────────────────────────
NEW_ENUMS = [
    "CREATE TYPE visibility_enum AS ENUM ('PUBLIC', 'PRIVATE')",
    """CREATE TYPE candidacy_status_enum AS ENUM (
        'INTERNAL', 'INVITED', 'CONSENTED', 'DECLINED', 'SHARED',
        'INTERVIEW', 'OFFERED', 'STARTED',
        'REJECTED', 'WITHDRAWN', 'CANCELLED')""",
    "CREATE TYPE request_type_enum AS ENUM ('JOB', 'INTERNSHIP', 'TRAINEESHIP')",
    """CREATE TYPE request_status_enum AS ENUM (
        'DRAFT', 'SUBMITTED', 'IN_REVIEW', 'NEEDS_INFO', 'ELIGIBLE_POOL', 'CLOSED')""",
    """CREATE TYPE employment_status_enum AS ENUM (
        'EMPLOYED', 'SELF_EMPLOYED', 'STUDYING', 'SEEKING', 'NOT_SEEKING', 'OTHER')""",
    "CREATE TYPE survey_source_enum AS ENUM ('REGISTRATION', 'SURVEY', 'PLACEMENT')",
    "CREATE TYPE work_mode_enum AS ENUM ('ONSITE', 'REMOTE', 'HYBRID', 'ANY')",
    "CREATE TYPE data_source_enum AS ENUM ('SELF_REPORTED', 'STAFF_VERIFIED', 'REGISTRY')",
    "CREATE TYPE catalog_item_type AS ENUM ('PROGRAM', 'REGION', 'INDUSTRY')",
    """CREATE TYPE partnership_status_enum AS ENUM (
        'PROSPECT', 'NEGOTIATING', 'ACTIVE', 'PAUSED', 'ENDED')""",
    "CREATE TYPE list_status_enum AS ENUM ('DRAFT', 'READY', 'SHARED', 'CLOSED')",
    "CREATE TYPE notification_channel_enum AS ENUM ('PLATFORM', 'TELEGRAM', 'EMAIL')",
    "CREATE TYPE outbox_status_enum AS ENUM ('PENDING', 'SENT', 'FAILED', 'SKIPPED')",
    "CREATE TYPE followup_stage_enum AS ENUM ('CONTACT', 'INTERVIEW', 'OFFER', 'START', 'DONE')",
    "CREATE TYPE access_action_enum AS ENUM ('VIEW', 'DOWNLOAD', 'INTEREST')",
]

# ── 3. Yangi jadvallar ──────────────────────────────────────────────────────
NEW_TABLES = [
    # katalog — yo'nalish/viloyat/soha ro'yxatlari (enum emas: yangi qiymat
    # uchun migratsiya yozilmasin)
    """CREATE TABLE catalog_items (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        type catalog_item_type NOT NULL,
        code VARCHAR(64) NOT NULL,
        name_uz VARCHAR(255) NOT NULL,
        name_ru VARCHAR(255),
        name_en VARCHAR(255),
        parent_id UUID REFERENCES catalog_items(id) ON DELETE RESTRICT,
        sort_order INTEGER NOT NULL DEFAULT 0,
        is_active BOOLEAN NOT NULL DEFAULT TRUE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT uq_catalog_type_code UNIQUE (type, code)
    )""",
    """CREATE TABLE companies (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        name VARCHAR(255) NOT NULL,
        legal_name VARCHAR(255),
        industry_id UUID REFERENCES catalog_items(id) ON DELETE RESTRICT,
        region_id UUID REFERENCES catalog_items(id) ON DELETE RESTRICT,
        website VARCHAR(255),
        address VARCHAR(500),
        description TEXT,
        partnership_status partnership_status_enum NOT NULL DEFAULT 'PROSPECT',
        mou_signed_on DATE,
        internal_notes TEXT,
        owner_id UUID REFERENCES users(id) ON DELETE SET NULL,
        created_by UUID REFERENCES users(id) ON DELETE SET NULL,
        archived_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )""",
    """CREATE TABLE company_contacts (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        company_id UUID NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
        full_name VARCHAR(255) NOT NULL,
        position VARCHAR(255),
        phone VARCHAR(32),
        email VARCHAR(255),
        is_primary BOOLEAN NOT NULL DEFAULT FALSE,
        notes TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )""",
    # ko'p tilli daraja — `students.language_level` bitta maydoni yetmaydi (qaror L)
    """CREATE TABLE student_languages (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        student_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
        language_code VARCHAR(8) NOT NULL,
        level cefr_level NOT NULL,
        is_verified BOOLEAN NOT NULL DEFAULT FALSE,
        source_document_id UUID REFERENCES student_documents(id) ON DELETE SET NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT uq_student_language UNIQUE (student_id, language_code)
    )""",
    # so'rovnoma — APPEND-ONLY, `updated_at` YO'Q (yangi javob eskisini o'chirmaydi)
    """CREATE TABLE employment_surveys (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        student_id UUID NOT NULL REFERENCES students(id) ON DELETE RESTRICT,
        status employment_status_enum NOT NULL,
        company_name VARCHAR(255),
        position VARCHAR(255),
        seeking_goal TEXT,
        source survey_source_enum NOT NULL DEFAULT 'SURVEY',
        answers JSONB NOT NULL DEFAULT '{}',
        idempotency_key VARCHAR(64) UNIQUE,
        recorded_by UUID REFERENCES users(id) ON DELETE SET NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )""",
    """CREATE TABLE employment_requests (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        student_id UUID NOT NULL REFERENCES students(id) ON DELETE RESTRICT,
        type request_type_enum NOT NULL,
        status request_status_enum NOT NULL DEFAULT 'DRAFT',
        interests TEXT,
        preferred_region_id UUID REFERENCES catalog_items(id) ON DELETE RESTRICT,
        work_mode work_mode_enum,
        available_from DATE,
        note TEXT,
        draft_data JSONB NOT NULL DEFAULT '{}',
        assigned_to UUID REFERENCES users(id) ON DELETE SET NULL,
        created_by UUID REFERENCES users(id) ON DELETE SET NULL,
        submitted_at TIMESTAMPTZ,
        due_at TIMESTAMPTZ,
        closed_at TIMESTAMPTZ,
        closure_reason TEXT,
        staff_reply TEXT,
        internal_notes TEXT,
        idempotency_key VARCHAR(64) UNIQUE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT ck_requests_closed_needs_reason CHECK (
            status <> 'CLOSED' OR closure_reason IS NOT NULL
        )
    )""",
    """CREATE TABLE candidate_lists (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        company_id UUID NOT NULL REFERENCES companies(id) ON DELETE RESTRICT,
        job_id UUID REFERENCES jobs(id) ON DELETE SET NULL,
        title VARCHAR(255) NOT NULL,
        status list_status_enum NOT NULL DEFAULT 'DRAFT',
        owner_id UUID REFERENCES users(id) ON DELETE SET NULL,
        created_by UUID REFERENCES users(id) ON DELETE SET NULL,
        shared_at TIMESTAMPTZ,
        closed_at TIMESTAMPTZ,
        closure_reason TEXT,
        internal_notes TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        -- SHARED bo'lsa taqdim etilgan vaqt MAJBURIY: "yuborildi" xabari va
        -- kuzatuv aynan shu vaqtdan boshlanadi (reja §3)
        CONSTRAINT ck_lists_shared_needs_time CHECK (
            status <> 'SHARED' OR shared_at IS NOT NULL
        )
    )""",
    """CREATE TABLE candidate_list_members (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        candidate_list_id UUID NOT NULL REFERENCES candidate_lists(id) ON DELETE CASCADE,
        student_id UUID NOT NULL REFERENCES students(id) ON DELETE RESTRICT,
        candidacy_id UUID REFERENCES applications(id) ON DELETE SET NULL,
        added_by UUID REFERENCES users(id) ON DELETE SET NULL,
        removed_at TIMESTAMPTZ,
        removed_by UUID REFERENCES users(id) ON DELETE SET NULL,
        removal_reason TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )""",
    """CREATE TABLE consent_records (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        student_id UUID NOT NULL REFERENCES students(id) ON DELETE RESTRICT,
        company_id UUID REFERENCES companies(id) ON DELETE RESTRICT,
        job_id UUID REFERENCES jobs(id) ON DELETE RESTRICT,
        allowed_fields JSONB NOT NULL DEFAULT '[]',
        allowed_document_ids JSONB NOT NULL DEFAULT '[]',
        text_version VARCHAR(32) NOT NULL,
        granted_at TIMESTAMPTZ NOT NULL,
        revoked_at TIMESTAMPTZ,
        revoked_by UUID REFERENCES users(id) ON DELETE SET NULL,
        channel VARCHAR(16),
        ip TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        -- Doira MAJBURIY: umumiy "hammaga roziman" roziligi yo'q (reja §8)
        CONSTRAINT ck_consent_scope CHECK (
            company_id IS NOT NULL OR job_id IS NOT NULL
        )
    )""",
    """CREATE TABLE followup_tasks (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        candidacy_id UUID NOT NULL REFERENCES applications(id) ON DELETE RESTRICT,
        stage followup_stage_enum NOT NULL DEFAULT 'CONTACT',
        attempt SMALLINT NOT NULL DEFAULT 0,
        next_send_at TIMESTAMPTZ,
        last_answer BOOLEAN,
        last_answered_at TIMESTAMPTZ,
        question_token VARCHAR(64) UNIQUE,
        question_sent_at TIMESTAMPTZ,
        flagged_for_staff BOOLEAN NOT NULL DEFAULT FALSE,
        assigned_to UUID REFERENCES users(id) ON DELETE SET NULL,
        due_at TIMESTAMPTZ,
        flag_reason TEXT,
        stopped_at TIMESTAMPTZ,
        stop_reason TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT uq_followup_candidacy_stage UNIQUE (candidacy_id, stage)
    )""",
    # havolada faqat token XESHI turadi — xom token saqlanmaydi/loglanmaydi (reja §10)
    """CREATE TABLE employer_access_links (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        candidate_list_id UUID NOT NULL REFERENCES candidate_lists(id) ON DELETE RESTRICT,
        token_hash VARCHAR(64) UNIQUE NOT NULL,
        token_prefix VARCHAR(12) NOT NULL,
        expires_at TIMESTAMPTZ NOT NULL,
        revoked_at TIMESTAMPTZ,
        revoked_by UUID REFERENCES users(id) ON DELETE SET NULL,
        rotated_from_id UUID REFERENCES employer_access_links(id) ON DELETE SET NULL,
        created_by UUID REFERENCES users(id) ON DELETE SET NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )""",
    # RESTRICT: jurnal havola bilan birga o'chib ketmasin (reja §5)
    """CREATE TABLE employer_access_logs (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        access_link_id UUID NOT NULL REFERENCES employer_access_links(id) ON DELETE RESTRICT,
        action access_action_enum NOT NULL,
        target_type VARCHAR(50),
        target_id VARCHAR(64),
        ip TEXT,
        user_agent VARCHAR(512),
        outcome VARCHAR(64),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )""",
    # FK YO'Q (actor_id/entity_id): obyekt o'chsa ham tarix qolsin (reja §5)
    """CREATE TABLE status_events (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        entity_type VARCHAR(50) NOT NULL,
        entity_id UUID NOT NULL,
        old_status VARCHAR(50),
        new_status VARCHAR(50) NOT NULL,
        reason TEXT,
        source VARCHAR(20) NOT NULL,
        actor_id UUID,
        actor_email VARCHAR(255),
        meta JSONB NOT NULL DEFAULT '{}',
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )""",
    """CREATE TABLE notification_outbox (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        channel notification_channel_enum NOT NULL,
        recipient_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
        template_key VARCHAR(100) NOT NULL,
        payload JSONB NOT NULL DEFAULT '{}',
        language user_language NOT NULL DEFAULT 'UZ',
        dedup_key VARCHAR(128) UNIQUE NOT NULL,
        status outbox_status_enum NOT NULL DEFAULT 'PENDING',
        attempts SMALLINT NOT NULL DEFAULT 0,
        next_attempt_at TIMESTAMPTZ,
        last_error TEXT,
        provider_message_id VARCHAR(128),
        sent_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )""",
]

UPDATED_AT_TRIGGERS = [
    f"CREATE TRIGGER trg_{tbl}_updated BEFORE UPDATE ON {tbl} "
    f"FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    for tbl in (
        "catalog_items", "companies", "company_contacts", "student_languages",
        "employment_requests", "candidate_lists", "candidate_list_members",
        "consent_records", "followup_tasks", "employer_access_links",
        "notification_outbox",
    )
]

# ── 4. Mavjud jadvallarni kengaytirish (EXPAND) ─────────────────────────────
EXPAND = [
    # students — qaror H/I/J/L
    "ALTER TABLE students ADD COLUMN program_id UUID REFERENCES catalog_items(id) ON DELETE RESTRICT",
    "ALTER TABLE students ADD COLUMN course_year SMALLINT",
    "ALTER TABLE students ADD COLUMN region_id UUID REFERENCES catalog_items(id) ON DELETE RESTRICT",
    "ALTER TABLE students ADD COLUMN work_mode work_mode_enum",
    "ALTER TABLE students ADD COLUMN available_from DATE",
    "ALTER TABLE students ADD COLUMN portfolio_url VARCHAR(500)",
    "ALTER TABLE students ADD COLUMN data_source data_source_enum NOT NULL DEFAULT 'SELF_REPORTED'",
    "ALTER TABLE students ADD COLUMN verified_by UUID REFERENCES users(id) ON DELETE SET NULL",
    "ALTER TABLE students ADD COLUMN verified_at TIMESTAMPTZ",
    "ALTER TABLE students ADD COLUMN archived_at TIMESTAMPTZ",
    """ALTER TABLE students ADD CONSTRAINT ck_students_course_year_range
        CHECK (course_year IS NULL OR (course_year >= 1 AND course_year <= 5))""",
    # jobs — reja §5, §7
    "ALTER TABLE jobs ADD COLUMN company_id UUID REFERENCES companies(id) ON DELETE RESTRICT",
    "ALTER TABLE jobs ADD COLUMN owner_id UUID REFERENCES users(id) ON DELETE SET NULL",
    "ALTER TABLE jobs ADD COLUMN visibility visibility_enum NOT NULL DEFAULT 'PUBLIC'",
    "ALTER TABLE jobs ADD COLUMN headcount SMALLINT",
    "ALTER TABLE jobs ADD COLUMN deadline DATE",
    "ALTER TABLE jobs ADD COLUMN region_id UUID REFERENCES catalog_items(id) ON DELETE RESTRICT",
    "ALTER TABLE jobs ADD COLUMN work_mode work_mode_enum",
    """ALTER TABLE jobs ADD CONSTRAINT ck_jobs_headcount_positive
        CHECK (headcount IS NULL OR headcount > 0)""",
    # applications -> nomzodlik
    "ALTER TABLE applications ADD COLUMN candidacy_status candidacy_status_enum "
    "NOT NULL DEFAULT 'INTERNAL'",
    "ALTER TABLE applications ADD COLUMN status_reason TEXT",
    "ALTER TABLE applications ADD COLUMN ai_shortlisted_at TIMESTAMPTZ",
    "ALTER TABLE applications ADD COLUMN invited_at TIMESTAMPTZ",
    "ALTER TABLE applications ADD COLUMN shared_at TIMESTAMPTZ",
    "ALTER TABLE applications ADD COLUMN started_on DATE",
    "ALTER TABLE applications ADD COLUMN started_company_id UUID "
    "REFERENCES companies(id) ON DELETE RESTRICT",
    "ALTER TABLE applications ADD COLUMN started_position VARCHAR(255)",
    "ALTER TABLE applications ADD COLUMN outcome_source VARCHAR(20)",
    "ALTER TABLE applications ADD COLUMN outcome_recorded_by UUID "
    "REFERENCES users(id) ON DELETE SET NULL",
    "ALTER TABLE applications ADD COLUMN outcome_recorded_at TIMESTAMPTZ",
]

# ── 5. BACKFILL ─────────────────────────────────────────────────────────────
BACKFILL = [
    # TTPU'ning 4 yo'nalishi `department_type` enumidan katalogga ko'chiriladi.
    # `students.department` ENUM ustuni JOYIDA QOLADI — M3 saralash SQL'i unga
    # tayanadi (`workers/shortlisting_tasks.py:82`).
    """INSERT INTO catalog_items (type, code, name_uz, name_ru, name_en, sort_order) VALUES
        ('PROGRAM', 'AUTOMOTIVE_ENGINEERING', 'Avtomobilsozlik injiniringi',
         'Автомобильная инженерия', 'Automotive Engineering', 1),
        ('PROGRAM', 'MECHANICAL_ENGINEERING', 'Mashinasozlik injiniringi',
         'Машиностроение', 'Mechanical Engineering', 2),
        ('PROGRAM', 'CIVIL_ENGINEERING', 'Qurilish injiniringi',
         'Гражданское строительство', 'Civil Engineering', 3),
        ('PROGRAM', 'COMPUTER_ENGINEERING', 'Kompyuter injiniringi',
         'Компьютерная инженерия', 'Computer Engineering', 4)""",
    """UPDATE students s SET program_id = ci.id
        FROM catalog_items ci
        WHERE ci.type = 'PROGRAM' AND ci.code = s.department::text""",
    # Mavjud `language_level` — LANGUAGE_CERTIFICATE (IELTS/TOEFL/Duolingo)
    # verifikatsiyasidan kelgan, ya'ni INGLIZ tili va AI tomonidan tasdiqlangan
    # (`workers/verification_tasks.py:135` — faqat AI_VERIFIED holatda qo'yiladi).
    """INSERT INTO student_languages (student_id, language_code, level, is_verified)
        SELECT id, 'en', language_level, TRUE FROM students
        WHERE language_level IS NOT NULL""",
    # `jobs.company_name` matnidan korxona qatorlari. `partnership_status`
    # ATAYLAB standart 'PROSPECT' — vakansiya borligi shartnoma holatini
    # bildirmaydi va o'ylab topilgan ma'lumot yozilmaydi (xodim to'g'rilaydi).
    # Nom normallashtiriladi: chetdagi VA ichkaridagi ortiqcha bo'sh joy bir
    # probelga keltiriladi, registr hisobga olinmaydi. `btrim` yolg'iz yetmaydi —
    # "EPAM  Systems" va "EPAM Systems" ikki korxona bo'lib ketardi.
    """INSERT INTO companies (name)
        SELECT DISTINCT ON (lower(regexp_replace(btrim(company_name), '\s+', ' ', 'g')))
               regexp_replace(btrim(company_name), '\s+', ' ', 'g')
        FROM jobs
        WHERE btrim(coalesce(company_name, '')) <> ''
        ORDER BY lower(regexp_replace(btrim(company_name), '\s+', ' ', 'g')),
                 regexp_replace(btrim(company_name), '\s+', ' ', 'g')""",
    # `c.name` allaqachon normallashgan, shuning uchun o'ng tomonda faqat lower().
    """UPDATE jobs j SET company_id = c.id
        FROM companies c
        WHERE lower(regexp_replace(btrim(j.company_name), '\s+', ' ', 'g')) = lower(c.name)""",
    # Nomzodlik statusi: eski `status` -> `candidacy_status` + AI maydonlari.
    """UPDATE applications SET
        candidacy_status = CASE status
            WHEN 'APPLIED'     THEN 'INTERNAL'
            WHEN 'SHORTLISTED' THEN 'INTERNAL'
            WHEN 'RECOMMENDED' THEN 'SHARED'
            WHEN 'ACCEPTED'    THEN 'OFFERED'
            WHEN 'REJECTED'    THEN 'REJECTED'
        END::candidacy_status_enum,
        ai_shortlisted_at = CASE
            WHEN status IN ('SHORTLISTED', 'RECOMMENDED') THEN updated_at
            ELSE NULL
        END,
        shared_at = CASE WHEN status = 'RECOMMENDED' THEN updated_at ELSE NULL END""",
]

# ── 6. CONSTRAINT va INDEKSLAR ──────────────────────────────────────────────
CONSTRAIN = [
    # Bir korxona nomi bir marta (arxivlanganlar hisobga olinmaydi -> qayta qo'shish mumkin)
    "CREATE UNIQUE INDEX uq_companies_name_active ON companies (lower(name)) "
    "WHERE archived_at IS NULL",
    # Bir talabada har tur bo'yicha bir vaqtda BITTA yopilmagan ariza (reja §6)
    "CREATE UNIQUE INDEX uq_active_request_per_student_type ON employment_requests "
    "(student_id, type) WHERE status <> 'CLOSED'",
    # Olib tashlangandan keyin qayta qo'shish mumkin, bir vaqtda ikki marta yo'q (reja §8)
    "CREATE UNIQUE INDEX uq_list_member_active ON candidate_list_members "
    "(candidate_list_id, student_id) WHERE removed_at IS NULL",
    # KASKAD -> RESTRICT: nomzodlik tarixi talaba/vakansiya bilan o'chmasin (reja §5)
    "ALTER TABLE applications DROP CONSTRAINT applications_job_id_fkey",
    "ALTER TABLE applications ADD CONSTRAINT applications_job_id_fkey "
    "FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE RESTRICT",
    "ALTER TABLE applications DROP CONSTRAINT applications_student_id_fkey",
    "ALTER TABLE applications ADD CONSTRAINT applications_student_id_fkey "
    "FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT",
    # Qidiruv va worker navbati indekslari
    "CREATE INDEX idx_catalog_type_active ON catalog_items (type, is_active)",
    "CREATE INDEX idx_companies_partnership ON companies (partnership_status)",
    "CREATE INDEX idx_companies_owner ON companies (owner_id)",
    "CREATE INDEX idx_company_contacts_company ON company_contacts (company_id)",
    "CREATE INDEX idx_surveys_student_time ON employment_surveys (student_id, created_at)",
    "CREATE INDEX idx_surveys_status ON employment_surveys (status)",
    "CREATE INDEX idx_surveys_source ON employment_surveys (source)",
    "CREATE INDEX idx_requests_status_assignee ON employment_requests (status, assigned_to)",
    "CREATE INDEX idx_requests_student ON employment_requests (student_id)",
    "CREATE INDEX idx_requests_due ON employment_requests (due_at)",
    "CREATE INDEX idx_lists_company_status ON candidate_lists (company_id, status)",
    "CREATE INDEX idx_lists_owner ON candidate_lists (owner_id)",
    "CREATE INDEX idx_list_members_student ON candidate_list_members (student_id)",
    "CREATE INDEX idx_consents_student ON consent_records (student_id)",
    "CREATE INDEX idx_consents_company ON consent_records (company_id)",
    "CREATE INDEX idx_consents_job ON consent_records (job_id)",
    "CREATE INDEX idx_followups_candidacy ON followup_tasks (candidacy_id)",
    "CREATE INDEX idx_followups_staff ON followup_tasks (flagged_for_staff, assigned_to)",
    # Worker navbatlari — QISMLI indekslar (faqat kerakli qatorlar)
    "CREATE INDEX idx_followups_due_active ON followup_tasks (next_send_at) "
    "WHERE stopped_at IS NULL",
    "CREATE INDEX idx_outbox_pending ON notification_outbox (next_attempt_at) "
    "WHERE status = 'PENDING'",
    "CREATE INDEX idx_outbox_recipient ON notification_outbox (recipient_user_id)",
    "CREATE INDEX idx_outbox_status_channel ON notification_outbox (status, channel)",
    "CREATE INDEX idx_access_links_list ON employer_access_links (candidate_list_id)",
    "CREATE INDEX idx_access_logs_link_time ON employer_access_logs "
    "(access_link_id, created_at)",
    "CREATE INDEX idx_status_events_entity ON status_events "
    "(entity_type, entity_id, created_at)",
    "CREATE INDEX idx_status_events_new_status ON status_events (entity_type, new_status)",
    "CREATE INDEX idx_jobs_visibility_status ON jobs (visibility, status)",
    "CREATE INDEX idx_jobs_company ON jobs (company_id)",
    "CREATE INDEX idx_applications_candidacy_status ON applications (candidacy_status)",
    "CREATE INDEX idx_applications_shared ON applications (shared_at)",
]

# ── 7. Eski ustunni olib tashlash ───────────────────────────────────────────
# `app_status_enum` TURI SAQLANADI — downgrade unga qaytadi.
CONTRACT = [
    "ALTER TABLE applications DROP COLUMN status",
]

UPGRADE = (
    EXTEND_ENUMS + NEW_ENUMS + NEW_TABLES + UPDATED_AT_TRIGGERS
    + EXPAND + BACKFILL + CONSTRAIN + CONTRACT
)

# ── DOWNGRADE ───────────────────────────────────────────────────────────────
DOWNGRADE = [
    # Eski `status` ustunini qaytaramiz. Teskari xaritalash: `ai_shortlisted_at`
    # INTERNAL ni APPLIED/SHORTLISTED ga ajratib beradi.
    "ALTER TABLE applications ADD COLUMN status app_status_enum NOT NULL DEFAULT 'APPLIED'",
    """UPDATE applications SET status = CASE
        WHEN candidacy_status = 'REJECTED' THEN 'REJECTED'
        WHEN candidacy_status IN ('OFFERED', 'STARTED') THEN 'ACCEPTED'
        WHEN candidacy_status IN ('SHARED', 'INTERVIEW') THEN 'RECOMMENDED'
        WHEN candidacy_status = 'INTERNAL' AND ai_shortlisted_at IS NOT NULL
            THEN 'SHORTLISTED'
        ELSE 'APPLIED'
    END::app_status_enum""",
    # FK'larni kaskadga qaytarish
    "ALTER TABLE applications DROP CONSTRAINT applications_job_id_fkey",
    "ALTER TABLE applications ADD CONSTRAINT applications_job_id_fkey "
    "FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE",
    "ALTER TABLE applications DROP CONSTRAINT applications_student_id_fkey",
    "ALTER TABLE applications ADD CONSTRAINT applications_student_id_fkey "
    "FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE",
    # applications qo'shilgan ustunlar
    "ALTER TABLE applications DROP COLUMN IF EXISTS outcome_recorded_at",
    "ALTER TABLE applications DROP COLUMN IF EXISTS outcome_recorded_by",
    "ALTER TABLE applications DROP COLUMN IF EXISTS outcome_source",
    "ALTER TABLE applications DROP COLUMN IF EXISTS started_position",
    "ALTER TABLE applications DROP COLUMN IF EXISTS started_company_id",
    "ALTER TABLE applications DROP COLUMN IF EXISTS started_on",
    "ALTER TABLE applications DROP COLUMN IF EXISTS shared_at",
    "ALTER TABLE applications DROP COLUMN IF EXISTS invited_at",
    "ALTER TABLE applications DROP COLUMN IF EXISTS ai_shortlisted_at",
    "ALTER TABLE applications DROP COLUMN IF EXISTS status_reason",
    "ALTER TABLE applications DROP COLUMN IF EXISTS candidacy_status",
    # jobs
    "ALTER TABLE jobs DROP CONSTRAINT IF EXISTS ck_jobs_headcount_positive",
    "ALTER TABLE jobs DROP COLUMN IF EXISTS work_mode",
    "ALTER TABLE jobs DROP COLUMN IF EXISTS region_id",
    "ALTER TABLE jobs DROP COLUMN IF EXISTS deadline",
    "ALTER TABLE jobs DROP COLUMN IF EXISTS headcount",
    "ALTER TABLE jobs DROP COLUMN IF EXISTS visibility",
    "ALTER TABLE jobs DROP COLUMN IF EXISTS owner_id",
    "ALTER TABLE jobs DROP COLUMN IF EXISTS company_id",
    # students
    "ALTER TABLE students DROP CONSTRAINT IF EXISTS ck_students_course_year_range",
    "ALTER TABLE students DROP COLUMN IF EXISTS archived_at",
    "ALTER TABLE students DROP COLUMN IF EXISTS verified_at",
    "ALTER TABLE students DROP COLUMN IF EXISTS verified_by",
    "ALTER TABLE students DROP COLUMN IF EXISTS data_source",
    "ALTER TABLE students DROP COLUMN IF EXISTS portfolio_url",
    "ALTER TABLE students DROP COLUMN IF EXISTS available_from",
    "ALTER TABLE students DROP COLUMN IF EXISTS work_mode",
    "ALTER TABLE students DROP COLUMN IF EXISTS region_id",
    "ALTER TABLE students DROP COLUMN IF EXISTS course_year",
    "ALTER TABLE students DROP COLUMN IF EXISTS program_id",
    # jadvallar (FK tartibiga teskari)
    "DROP TABLE IF EXISTS notification_outbox",
    "DROP TABLE IF EXISTS status_events",
    "DROP TABLE IF EXISTS employer_access_logs",
    "DROP TABLE IF EXISTS employer_access_links",
    "DROP TABLE IF EXISTS followup_tasks",
    "DROP TABLE IF EXISTS consent_records",
    "DROP TABLE IF EXISTS candidate_list_members",
    "DROP TABLE IF EXISTS candidate_lists",
    "DROP TABLE IF EXISTS employment_requests",
    "DROP TABLE IF EXISTS employment_surveys",
    "DROP TABLE IF EXISTS student_languages",
    "DROP TABLE IF EXISTS company_contacts",
    "DROP TABLE IF EXISTS companies",
    "DROP TABLE IF EXISTS catalog_items",
    # yangi ENUM turlari
    "DROP TYPE IF EXISTS access_action_enum",
    "DROP TYPE IF EXISTS followup_stage_enum",
    "DROP TYPE IF EXISTS outbox_status_enum",
    "DROP TYPE IF EXISTS notification_channel_enum",
    "DROP TYPE IF EXISTS list_status_enum",
    "DROP TYPE IF EXISTS partnership_status_enum",
    "DROP TYPE IF EXISTS catalog_item_type",
    "DROP TYPE IF EXISTS data_source_enum",
    "DROP TYPE IF EXISTS work_mode_enum",
    "DROP TYPE IF EXISTS survey_source_enum",
    "DROP TYPE IF EXISTS employment_status_enum",
    "DROP TYPE IF EXISTS request_status_enum",
    "DROP TYPE IF EXISTS request_type_enum",
    "DROP TYPE IF EXISTS candidacy_status_enum",
    "DROP TYPE IF EXISTS visibility_enum",
    # DIQQAT: `user_role.DEPARTMENT_HEAD` va `job_status_enum.CLOSED` OLIB
    # TASHLANMAYDI — PostgreSQL ENUM'dan qiymat o'chirishni qo'llab-quvvatlamaydi.
]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
