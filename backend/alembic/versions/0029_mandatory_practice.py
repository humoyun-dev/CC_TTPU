"""majburiy amaliyot — soat live location bo'yicha avtomatik (qaror LO)

Revision ID: 0029
Revises: 0028
Create Date: 2026-10-30

Talaba universitet belgilagan soatni (masalan, 1-kurs — 20 soat) o'zi topgan
kompaniyada o'taydi. Soatni XODIM EMAS, tizim yozadi: talaba botda live
location ulashadi, ofis nuqtasidan radius ichida turgan vaqti hisoblanadi.

Faqat YANGI jadvallar — mavjudlariga tegilmaydi. Kompaniyalar `companies`
(xodimlarning CRM reestri) ga emas, alohida `practice_companies` ga yoziladi:
talabalar yuborgan STIR'lar u reestrni ifloslantirmasin.

Holatlar PG ENUM emas, CHECK: ro'yxat hali F0 (telefon o'lchovi) natijasiga
qarab o'zgarishi mumkin, ENUM esa har o'zgarishda migratsiya talab qiladi.
"""
from __future__ import annotations

from alembic import op

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


UPGRADE = [
    """CREATE TABLE practice_companies (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        stir VARCHAR(9) NOT NULL CHECK (stir ~ '^[0-9]{9}$'),
        name VARCHAR(500) NOT NULL,
        legal_address VARCHAR(500) NOT NULL DEFAULT '',
        legal_lat NUMERIC(9, 6),
        legal_lng NUMERIC(9, 6),
        geocoded_at TIMESTAMPTZ,
        status VARCHAR(16) NOT NULL DEFAULT 'active'
            CHECK (status IN ('active', 'inactive', 'liquidated')),
        director VARCHAR(255) NOT NULL DEFAULT '',
        oked VARCHAR(255) NOT NULL DEFAULT '',
        phone VARCHAR(32) NOT NULL DEFAULT '',
        registered_on DATE,
        source VARCHAR(10) NOT NULL CHECK (source IN ('registry', 'student')),
        raw JSONB NOT NULL DEFAULT '{}'::jsonb,
        fetched_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )""",
    # STIR bo'yicha YAGONA — faqat reestrdan olingan qator. Talaba kiritgani har
    # arizaga alohida: birinchi talaba yozgan (xato) nom keyingilarga "topildi"
    # bo'lib qotib qolmasin — xodimda uni tuzatish yo'li yo'q.
    """CREATE UNIQUE INDEX uq_practice_company_registry_stir ON practice_companies (stir)
        WHERE source = 'registry'""",
    "CREATE INDEX ix_practice_companies_stir ON practice_companies (stir)",
    # Append-only: xarajat hisoboti va talabaning kunlik limiti.
    """CREATE TABLE practice_lookup_logs (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        student_id UUID REFERENCES students(id) ON DELETE SET NULL,
        stir VARCHAR(9) NOT NULL,
        provider VARCHAR(64) NOT NULL,
        result VARCHAR(16) NOT NULL
            CHECK (result IN ('found', 'not_found', 'inactive', 'error', 'cached')),
        latency_ms INTEGER,
        cost NUMERIC(10, 4),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )""",
    "CREATE INDEX ix_practice_lookup_student ON practice_lookup_logs (student_id, created_at)",
    """CREATE TABLE practice_requirements (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        title VARCHAR(255) NOT NULL,
        course_year SMALLINT NOT NULL CHECK (course_year BETWEEN 1 AND 5),
        program_id UUID REFERENCES catalog_items(id) ON DELETE RESTRICT,
        required_hours SMALLINT NOT NULL CHECK (required_hours >= 1),
        min_session_minutes SMALLINT NOT NULL DEFAULT 60
            CHECK (min_session_minutes BETWEEN 1 AND 1440),
        max_daily_hours SMALLINT NOT NULL DEFAULT 4 CHECK (max_daily_hours BETWEEN 1 AND 24),
        window_start TIME,
        window_end TIME,
        starts_on DATE NOT NULL,
        ends_on DATE NOT NULL,
        is_active BOOLEAN NOT NULL DEFAULT TRUE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CHECK (ends_on >= starts_on),
        CHECK ((window_start IS NULL) = (window_end IS NULL)),
        CHECK (window_start IS NULL OR window_start < window_end)
    )""",
    "CREATE INDEX ix_practice_req_course ON practice_requirements (course_year, is_active)",
    """CREATE TABLE student_practices (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        student_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
        requirement_id UUID NOT NULL REFERENCES practice_requirements(id) ON DELETE RESTRICT,
        company_id UUID NOT NULL REFERENCES practice_companies(id) ON DELETE RESTRICT,
        site_lat NUMERIC(9, 6),
        site_lng NUMERIC(9, 6),
        site_radius_m INTEGER NOT NULL DEFAULT 150,
        site_changes SMALLINT NOT NULL DEFAULT 0,
        geo_checked_at TIMESTAMPTZ,
        counted_minutes INTEGER NOT NULL DEFAULT 0 CHECK (counted_minutes >= 0),
        last_ping_at TIMESTAMPTZ,
        status VARCHAR(16) NOT NULL DEFAULT 'needs_location'
            CHECK (status IN ('needs_location', 'active', 'completed', 'failed')),
        flags JSONB NOT NULL DEFAULT '[]'::jsonb,
        location_consent_at TIMESTAMPTZ,
        completed_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (student_id, requirement_id)
    )""",
    "CREATE INDEX ix_student_practices_status ON student_practices (status)",
    """CREATE TABLE practice_sessions (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        practice_id UUID NOT NULL REFERENCES student_practices(id) ON DELETE CASCADE,
        local_date DATE NOT NULL,
        started_at TIMESTAMPTZ NOT NULL,
        last_inside_at TIMESTAMPTZ NOT NULL,
        outside_since TIMESTAMPTZ,
        ended_at TIMESTAMPTZ,
        end_reason VARCHAR(16) CHECK (end_reason IN (
            'left_zone', 'live_stopped', 'signal_lost', 'daily_cap',
            'window_end', 'day_end', 'completed', 'period_end')),
        raw_minutes INTEGER NOT NULL DEFAULT 0,
        credited_minutes INTEGER NOT NULL DEFAULT 0,
        flags JSONB NOT NULL DEFAULT '[]'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )""",
    # Bitta amaliyotda bir vaqtda faqat BITTA ochiq sessiya.
    """CREATE UNIQUE INDEX uq_practice_open_session ON practice_sessions (practice_id)
        WHERE ended_at IS NULL""",
    "CREATE INDEX ix_practice_sessions_day ON practice_sessions (practice_id, local_date)",
    # Xom ping'lar — PRACTICE_PING_RETENTION_DAYS dan keyin o'chiriladi.
    """CREATE TABLE practice_pings (
        id BIGSERIAL PRIMARY KEY,
        practice_id UUID NOT NULL REFERENCES student_practices(id) ON DELETE CASCADE,
        session_id UUID REFERENCES practice_sessions(id) ON DELETE SET NULL,
        message_id BIGINT NOT NULL,
        ts TIMESTAMPTZ NOT NULL,
        latitude NUMERIC(9, 6) NOT NULL,
        longitude NUMERIC(9, 6) NOT NULL,
        accuracy_m DOUBLE PRECISION,
        distance_m DOUBLE PRECISION NOT NULL,
        inside BOOLEAN,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (practice_id, message_id, ts)
    )""",
    "CREATE INDEX ix_practice_pings_ts ON practice_pings (ts)",
    # Har ping'da "oldingi ping" so'raladi; jadval 30 kun saqlanadi.
    "CREATE INDEX ix_practice_pings_practice_ts ON practice_pings (practice_id, ts DESC)",
]

DOWNGRADE = [
    "DROP TABLE IF EXISTS practice_pings",
    "DROP TABLE IF EXISTS practice_sessions",
    "DROP TABLE IF EXISTS student_practices",
    "DROP TABLE IF EXISTS practice_requirements",
    "DROP TABLE IF EXISTS practice_lookup_logs",
    "DROP TABLE IF EXISTS practice_companies",
]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
