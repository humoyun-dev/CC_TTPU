"""embedding navbati — so'rov yo'lidan AI chaqiruvini olib tashlash

Revision ID: 0013
Revises: 0012
Create Date: 2026-09-20

MUAMMO: `profile_embedding` va `job_embedding` HTTP SO'ROVI ICHIDA
hisoblanardi (`student_service._refresh_embedding`, `job_service`).
Ya'ni har anketa saqlash, ko'nikma qo'shish va vakansiya tahriri TASHQI
AI xizmatiga tarmoq chaqiruvi qilar va foydalanuvchi o'sha javobni
KUTIB turardi.

Nimasi yomon:

  1. TEZLIK: eng tez yozish ham AI xizmati qancha javob bersa, shuncha
     davom etadi (odatda 200-800 ms, tepa holatda sekundlar).
  2. SIG'IM: har kutayotgan so'rov worker'ni va DB ulanishini BAND
     qilib turadi. Ommaviy kunda (qabul, bitiruv) minglab talaba bir
     vaqtda saqlaganda navbat shu yerda to'planadi.
  3. ISHONCHLILIK: AI xizmati sekinlashsa yoki rate-limit bersa
     FOYDALANUVCHI ko'radi, garchi embedding uning ishiga umuman
     aloqador bo'lmasa ham (u faqat saralash uchun).

YECHIM: yozish TRANZAKSIYASIDA faqat BELGI qo'yiladi
(`embedding_stale_at`), vektorni esa worker keyinroq hisoblaydi. Belgi
ma'lumot bilan BIR tranzaksiyada yozilgani uchun yo'qolmaydi — navbat
(redis) o'chsa ham vazifa DB'da turaveradi.

INDEKS QISMLI (`WHERE embedding_stale_at IS NOT NULL`): navbat jadvalning
KICHIK qismi, to'liq indeks esa har yozishda keraksiz ishlatardi.

BACKFILL: vektori YO'Q qatorlar eskirgan deb belgilanadi — ular ilgari
AI xatosi paytida yozilgan va abadiy vektorsiz qolgan bo'lishi mumkin.
Vektori BOR qatorlarga tegilmaydi: ular to'g'ri va qayta hisoblash
bekorchi AI sarfi bo'lardi.
"""
from __future__ import annotations

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


UPGRADE = [
    "ALTER TABLE students ADD COLUMN embedding_stale_at TIMESTAMPTZ",
    "ALTER TABLE jobs ADD COLUMN embedding_stale_at TIMESTAMPTZ",
    """CREATE INDEX idx_students_embedding_stale ON students (embedding_stale_at)
       WHERE embedding_stale_at IS NOT NULL""",
    """CREATE INDEX idx_jobs_embedding_stale ON jobs (embedding_stale_at)
       WHERE embedding_stale_at IS NOT NULL""",
    "UPDATE students SET embedding_stale_at = now() WHERE profile_embedding IS NULL",
    "UPDATE jobs SET embedding_stale_at = now() WHERE job_embedding IS NULL",
]

DOWNGRADE = [
    "DROP INDEX IF EXISTS idx_jobs_embedding_stale",
    "DROP INDEX IF EXISTS idx_students_embedding_stale",
    "ALTER TABLE jobs DROP COLUMN IF EXISTS embedding_stale_at",
    "ALTER TABLE students DROP COLUMN IF EXISTS embedding_stale_at",
]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
