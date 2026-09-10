"""initial schema — users, students, skills, documents, jobs, applications (+ pgvector)

Revision ID: 0001
Revises:
Create Date: 2026-09-10

Izoh: sxema to'g'ridan-to'g'ri SQL bilan yaratiladi — kengaytmalar, ENUM turlari
va HNSW vektor indekslari ustidan to'liq nazorat uchun. ORM modellari (app/models)
shu sxemaga MOS bo'lishi shart.
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


UPGRADE_SQL = r"""
-- 1. Kengaytmalar
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";   -- (hozircha ishlatilmaydi, kelajak uchun)
CREATE EXTENSION IF NOT EXISTS "pgcrypto";    -- gen_random_uuid()
CREATE EXTENSION IF NOT EXISTS "vector";      -- pgvector

-- 2. ENUM turlari
CREATE TYPE user_role AS ENUM ('STUDENT', 'PLACEMENT_OFFICER', 'SUPER_ADMIN');
CREATE TYPE user_language AS ENUM ('UZ', 'RU', 'EN');
CREATE TYPE department_type AS ENUM (
    'AUTOMOTIVE_ENGINEERING', 'MECHANICAL_ENGINEERING',
    'CIVIL_ENGINEERING', 'COMPUTER_ENGINEERING'
);
CREATE TYPE cefr_level AS ENUM ('A1', 'A2', 'B1', 'B2', 'C1', 'C2');
CREATE TYPE doc_type_enum AS ENUM ('LANGUAGE_CERTIFICATE', 'ENGINEERING_CERTIFICATE', 'RESUME_CV');
CREATE TYPE doc_status_enum AS ENUM ('PENDING', 'AI_VERIFIED', 'NEEDS_REVIEW', 'REJECTED');
CREATE TYPE job_status_enum AS ENUM ('DRAFT', 'ACTIVE', 'ARCHIVED');
CREATE TYPE app_status_enum AS ENUM ('APPLIED', 'SHORTLISTED', 'RECOMMENDED', 'ACCEPTED', 'REJECTED');

-- updated_at ni avtomatik yangilovchi trigger funksiyasi
CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- 3. users
CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    corporate_email VARCHAR(255) UNIQUE NOT NULL,
    telegram_id BIGINT UNIQUE,
    role user_role NOT NULL DEFAULT 'STUDENT',
    language user_language NOT NULL DEFAULT 'UZ',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TRIGGER trg_users_updated BEFORE UPDATE ON users
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- 4. students
CREATE TABLE students (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID UNIQUE NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    student_id_number VARCHAR(50) UNIQUE NOT NULL,
    first_name VARCHAR(100) NOT NULL,
    last_name VARCHAR(100) NOT NULL,
    phone_number VARCHAR(20),
    department department_type NOT NULL,
    -- GPA shkalasi TTPU uchun tasdiqlanishi kerak; NUMERIC(4,2) 4.0 ham, 5.0 ham,
    -- 100-ballik ham sig'adigan qilib olindi. Yuqori chegara ilova qatlamida.
    current_gpa NUMERIC(4, 2) NOT NULL CHECK (current_gpa >= 0.00),
    graduation_year INT NOT NULL,
    -- Yagona til darajasi (sertifikat tekshiruvidan keyin to'ldiriladi)
    language_level cefr_level,
    bio TEXT,
    profile_embedding vector(768),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TRIGGER trg_students_updated BEFORE UPDATE ON students
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- 5. student_skills
CREATE TABLE student_skills (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    skill_name VARCHAR(100) NOT NULL,
    proficiency_level VARCHAR(50) NOT NULL,
    is_verified BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_student_skill UNIQUE (student_id, skill_name)
);

-- 6. student_documents
CREATE TABLE student_documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    doc_type doc_type_enum NOT NULL,
    file_path VARCHAR(500) NOT NULL,
    file_hash VARCHAR(64) NOT NULL,
    ai_confidence_score NUMERIC(5, 2)
        CHECK (ai_confidence_score IS NULL OR (ai_confidence_score >= 0 AND ai_confidence_score <= 100)),
    ai_extracted_data JSONB NOT NULL DEFAULT '{}'::jsonb,
    ai_anomaly_detected BOOLEAN NOT NULL DEFAULT FALSE,
    status doc_status_enum NOT NULL DEFAULT 'PENDING',
    review_notes TEXT,
    verified_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TRIGGER trg_student_documents_updated BEFORE UPDATE ON student_documents
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- 7. jobs
CREATE TABLE jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    created_by UUID NOT NULL REFERENCES users(id),
    company_name VARCHAR(255) NOT NULL,
    title VARCHAR(255) NOT NULL,
    target_department department_type NOT NULL,
    min_gpa NUMERIC(4, 2) NOT NULL DEFAULT 0.00,
    min_language_level cefr_level,
    required_skills TEXT[] NOT NULL DEFAULT '{}',
    description TEXT NOT NULL,
    job_embedding vector(768),
    status job_status_enum NOT NULL DEFAULT 'ACTIVE',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TRIGGER trg_jobs_updated BEFORE UPDATE ON jobs
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- 8. applications
CREATE TABLE applications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    student_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    match_score NUMERIC(5, 2),
    ai_reasoning TEXT,
    status app_status_enum NOT NULL DEFAULT 'APPLIED',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_application_job_student UNIQUE (job_id, student_id)
);
CREATE TRIGGER trg_applications_updated BEFORE UPDATE ON applications
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- 9. Indekslar
CREATE INDEX idx_students_department_gpa ON students (department, current_gpa);
CREATE INDEX idx_student_skills_student ON student_skills (student_id);
CREATE INDEX idx_student_docs_status ON student_documents (status);
CREATE INDEX idx_student_docs_student ON student_documents (student_id);
CREATE INDEX idx_student_docs_file_hash ON student_documents (file_hash);
CREATE INDEX idx_jobs_status_dept ON jobs (status, target_department);
CREATE INDEX idx_applications_job_score ON applications (job_id, match_score DESC);
CREATE INDEX idx_applications_student ON applications (student_id);

-- Semantik qidiruv uchun HNSW kosinus indekslari (pgvector)
CREATE INDEX idx_students_profile_embedding ON students
    USING hnsw (profile_embedding vector_cosine_ops);
CREATE INDEX idx_jobs_embedding ON jobs
    USING hnsw (job_embedding vector_cosine_ops);
"""

DOWNGRADE_SQL = r"""
DROP TABLE IF EXISTS applications CASCADE;
DROP TABLE IF EXISTS jobs CASCADE;
DROP TABLE IF EXISTS student_documents CASCADE;
DROP TABLE IF EXISTS student_skills CASCADE;
DROP TABLE IF EXISTS students CASCADE;
DROP TABLE IF EXISTS users CASCADE;

DROP FUNCTION IF EXISTS set_updated_at();

DROP TYPE IF EXISTS app_status_enum;
DROP TYPE IF EXISTS job_status_enum;
DROP TYPE IF EXISTS doc_status_enum;
DROP TYPE IF EXISTS doc_type_enum;
DROP TYPE IF EXISTS cefr_level;
DROP TYPE IF EXISTS department_type;
DROP TYPE IF EXISTS user_language;
DROP TYPE IF EXISTS user_role;
-- kengaytmalar (vector, pgcrypto, uuid-ossp) ataylab qoldiriladi
"""


def _split_sql(sql: str) -> list[str]:
    """DDL blokini alohida gaplarga bo'ladi — asyncpg drayveri bitta prepared
    statement ichida bir nechta buyruqni bajara olmaydi.

    Kichik skaner: `--` qator izohlari, `'...'` satrlari va `$$...$$` dollar-quote
    ichidagi `;` gap chegarasi sifatida qabul qilinmaydi. Izohlar bajariladigan
    SQL'dan olib tashlanadi (funksional emas).
    """
    stmts: list[str] = []
    buf: list[str] = []

    def flush() -> None:
        s = "".join(buf).strip()
        if s:
            stmts.append(s)
        buf.clear()

    i, n, mode = 0, len(sql), None
    while i < n:
        ch, two = sql[i], sql[i : i + 2]
        if mode is None:
            if two == "--":
                mode = "line"; i += 2
            elif two == "$$":
                mode = "dollar"; buf.append(two); i += 2
            elif ch == "'":
                mode = "squote"; buf.append(ch); i += 1
            elif ch == ";":
                flush(); i += 1
            else:
                buf.append(ch); i += 1
        elif mode == "line":
            if ch == "\n":
                mode = None; buf.append(ch)
            i += 1
        elif mode == "squote":
            buf.append(ch)
            if ch == "'":
                mode = None
            i += 1
        else:  # dollar
            if two == "$$":
                buf.append(two); mode = None; i += 2
            else:
                buf.append(ch); i += 1
    flush()
    return stmts


def _run(sql: str) -> None:
    bind = op.get_bind()
    for stmt in _split_sql(sql):
        bind.exec_driver_sql(stmt)


def upgrade() -> None:
    _run(UPGRADE_SQL)


def downgrade() -> None:
    _run(DOWNGRADE_SQL)
