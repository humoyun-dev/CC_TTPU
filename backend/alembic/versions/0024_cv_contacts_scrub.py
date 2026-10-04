"""CV'dan olingan aloqa ma'lumoti bazada qolmasin (to'liq o'qish topilmasi, 2026-10-04)

Revision ID: 0024
Revises: 0023
Create Date: 2026-10-04

MUAMMO: CV tahlilida `emails`/`phones` tozalanardi, lekin modelning xom
javobi (`raw`) ularni `ai_extracted_data` ichida baribir saqlab qolardi.
Siyosat (reja §13): CV'dagi aloqa ma'lumoti SAQLANMAYDI. Kod tuzatildi
(`verification_tasks`); bu migratsiya MAVJUD qatorlarni tozalaydi.

`raw` ni hech kim o'qimaydi — tuzilgan maydonlar uni to'liq takrorlaydi.
Ilgari (emails/phones tozalanmasdan oldin) yozilgan qatorlarning yuqori
darajadagi `emails`/`phones` i ham bo'shatiladi.

DOWNGRADE — hech narsa qilmaydi: o'chirilgan shaxsiy ma'lumot qaytarilmaydi
(va qaytarilmasligi kerak).
"""
from __future__ import annotations

from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE student_documents SET ai_extracted_data = ai_extracted_data - 'raw'"
        " WHERE doc_type = 'RESUME_CV' AND ai_extracted_data -> 'raw' IS NOT NULL"
    )
    op.execute(
        "UPDATE student_documents"
        " SET ai_extracted_data = ai_extracted_data || '{\"emails\": [], \"phones\": []}'::jsonb"
        " WHERE doc_type = 'RESUME_CV'"
        " AND (ai_extracted_data -> 'emails' <> '[]'::jsonb OR ai_extracted_data -> 'phones' <> '[]'::jsonb)"
    )


def downgrade() -> None:
    pass
