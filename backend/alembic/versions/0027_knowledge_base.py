"""bilim bazasi — knowledge_documents, knowledge_chunks (qaror LE)

Revision ID: 0027
Revises: 0026
Create Date: 2026-10-08

Talaba yordamchisi universitet va platforma tartiblari haqida faqat shu
bazadan, manba bilan javob beradi. Bo'lakda IKKI indeks: `tsv` (to'liq matnli
qidiruv, 'simple' — o'zbekcha lug'at PostgreSQL'da yo'q, uch til bir xil) va
`embedding` (semantik qidiruv, HNSW). Vektor ustunlari talaba/vakansiya bilan
bir xil naqshda (0013, 0015): worker `embedding_stale_at` belgisini oladi.
"""
from __future__ import annotations

from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


UPGRADE = [
    """CREATE TABLE knowledge_documents (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        title VARCHAR(200) NOT NULL CHECK (length(btrim(title)) > 0),
        audience VARCHAR(8) NOT NULL CHECK (audience IN ('STUDENT', 'STAFF')),
        source VARCHAR(8) NOT NULL CHECK (source IN ('UPLOAD', 'GUIDE')),
        guide_path VARCHAR(200) UNIQUE,
        file_key VARCHAR(300),
        mime_type VARCHAR(100),
        content_hash VARCHAR(64),
        version INTEGER NOT NULL DEFAULT 1,
        status VARCHAR(8) NOT NULL DEFAULT 'PENDING'
            CHECK (status IN ('PENDING', 'READY', 'FAILED')),
        error VARCHAR(40),
        chunk_count INTEGER NOT NULL DEFAULT 0,
        created_by UUID REFERENCES users(id) ON DELETE SET NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        indexed_at TIMESTAMPTZ,
        CONSTRAINT ck_knowledge_source_fields CHECK (
            (source = 'GUIDE' AND guide_path IS NOT NULL)
            OR (source = 'UPLOAD' AND file_key IS NOT NULL)
        )
    )""",
    "CREATE INDEX idx_knowledge_documents_pending ON knowledge_documents (updated_at)"
    " WHERE status = 'PENDING'",
    # vector(768) — settings.EMBEDDING_DIM bilan sinxron (0001 bilan bir xil).
    """CREATE TABLE knowledge_chunks (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        document_id UUID NOT NULL REFERENCES knowledge_documents(id) ON DELETE CASCADE,
        ord INTEGER NOT NULL,
        text TEXT NOT NULL,
        text_hash VARCHAR(64) NOT NULL,
        tsv tsvector GENERATED ALWAYS AS (to_tsvector('simple', text)) STORED,
        embedding vector(768),
        embedding_hash VARCHAR(64),
        embedding_stale_at TIMESTAMPTZ,
        UNIQUE (document_id, ord)
    )""",
    "CREATE INDEX idx_knowledge_chunks_tsv ON knowledge_chunks USING gin (tsv)",
    "CREATE INDEX idx_knowledge_chunks_embedding ON knowledge_chunks"
    " USING hnsw (embedding vector_cosine_ops)",
    "CREATE INDEX idx_knowledge_chunks_stale ON knowledge_chunks (embedding_stale_at)"
    " WHERE embedding_stale_at IS NOT NULL",
]

DOWNGRADE = [
    "DROP TABLE IF EXISTS knowledge_chunks",
    "DROP TABLE IF EXISTS knowledge_documents",
]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
