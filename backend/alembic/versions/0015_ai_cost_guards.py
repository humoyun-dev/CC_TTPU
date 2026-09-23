"""AI xarajatini kamaytirish — hisoblangan natijalarni QAYTA ISHLATISH

Revision ID: 0015
Revises: 0014
Create Date: 2026-09-21

KONTEKST: AI uchun alohida server YO'Q, ya'ni bulutli xizmat ishlatiladi
va HAR CHAQIRUV pul turadi. Shuning uchun asosiy optimizatsiya —
chaqiruvlar SONINI kamaytirish, tezlikni emas.

Ikki joyda pul behuda ketardi:

1. EMBEDDING har yozishda qayta hisoblanardi. Talaba telefon raqamini
   o'zgartirsa ham vektor qayta so'ralardi — garchi vektor quriladigan
   MATN (yo'nalish, GPA, ko'nikmalar, bio) o'zgarmagan bo'lsa ham.

   `embedding_hash` — o'sha matnning barmoq izi. Worker matnni quradi,
   izni solishtiradi va MOS kelsa AI'ga UMUMAN chiqmaydi.

2. SARALASH har ishga tushirilganda hamma nomzodni QAYTA baholardi.
   `top_n=10` va prefiltr ko'paytuvchisi 3 bo'lsa — 30 ta LLM chaqiruvi.
   Xodim vakansiya matnini bir oz tahrirlab qayta ishga tushirsa yana 30
   ta. Pilotda bu mingdan oshadi.

   `ai_score_cache` — (vakansiya, talaba) juftligi uchun olingan baho va
   u olingan paytdagi KONTEKST IZI. Iz mos kelsa LLM'ga chiqilmaydi.

NEGA ALOHIDA JADVAL (dastlab `applications` ga ustun qo'shgan edim):
o'lchov buni RAD ETDI. Baho `applications` da saqlansa, u FAQAT
saralangan top-N uchun yoziladi — qolgan nomzodlar (prefiltrdan o'tgan,
lekin ro'yxatga tushmagan) har safar QAYTA baholanardi. O'lchov: 30
chaqiruvdan faqat 10 tasi tejalardi (34%).

Ularni ham `applications` ga yozish MUMKIN EMAS: `applications` qatori —
NOMZODLIK, ya'ni biznes hodisasi. Saralanmagan talabaga nomzodlik
yaratish hisobotlarni buzardi va talabaning "nomzodligim bor" degan
holatini yolg'on ko'rsatardi.

Kesh esa BIZNES MA'NOSIGA EGA EMAS: uni istalgan paytda o'chirish
mumkin, natija faqat qayta hisoblanadi. Shuning uchun `ON DELETE
CASCADE` va `scripts/prune.py` da tozalanadi.

BACKFILL YO'Q: mavjud qatorlarda iz `NULL` va bu TO'G'RI boshlang'ich
holat — ular qaysi kontekstda baholangani NOMA'LUM, shuning uchun
birinchi saralashda qayta hisoblanadi.
"""
from __future__ import annotations

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


UPGRADE = [
    "ALTER TABLE students ADD COLUMN embedding_hash VARCHAR(64)",
    "ALTER TABLE jobs ADD COLUMN embedding_hash VARCHAR(64)",
    """CREATE TABLE ai_score_cache (
           id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
           job_id UUID NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
           student_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
           context_hash VARCHAR(64) NOT NULL,
           semantic_score DOUBLE PRECISION,
           reasoning TEXT,
           created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
           updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
       )""",
    # Bir juftlikda BITTA qator: yangi baho eskisini almashtiradi.
    """CREATE UNIQUE INDEX uq_ai_score_cache_pair
           ON ai_score_cache (job_id, student_id)""",
    # Tozalash uchun (eski keshni o'chirish `prune.py` da).
    "CREATE INDEX idx_ai_score_cache_time ON ai_score_cache (updated_at)",
]

DOWNGRADE = [
    "DROP TABLE IF EXISTS ai_score_cache",
    "ALTER TABLE jobs DROP COLUMN IF EXISTS embedding_hash",
    "ALTER TABLE students DROP COLUMN IF EXISTS embedding_hash",
]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
