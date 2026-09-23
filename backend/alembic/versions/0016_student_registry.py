"""Talabalar reestri — ro'yxatdan o'tganni universitet ro'yxati bilan solishtirish

Revision ID: 0016
Revises: 0015
Create Date: 2026-09-23

NEGA ENDI: loyiha boshida "talabalar reestri YO'Q" deb qotirilgan edi va
sabab aniq yozilgan — universitetdan talabalar ro'yxati OLINMAGAN edi
(`DataSource` docstringi hamon shuni aytadi). Shu sababli profilning har
maydoni talabaning o'z gapi bo'lib qolgan: spec §2.4 buni kamchilik #6
deb sanaydi ("Profil ma'lumoti `student_id_number`, GPA, kurs
tasdiqlanmaydi").

Endi ro'yxat bor (dekanat Excel'i). Qaror bekor qilinmadi — uning ASOSI
yo'qoldi, ya'ni kamchilik #6 yopiladi.

TO'SIQ EMAS, BELGI: reestrda topilmagan talaba ham ro'yxatdan o'ta oladi.
Sabab — manba fayl to'liq emas: unda ismsiz qatorlar, guruhsiz
(chetlatilgan/tiklanayotgan) talabalar bor, keyingi yil qabuli esa alohida
varaqda. Qattiq to'siq yangi yoki ko'chib kelgan talabani butun tizimdan
chiqarib tashlardi. Buning o'rniga talabaga XABAR ketadi: shaxsan kelib
tasdiqlang.

ID NOYOB EMAS — ATAYLAB. Manba faylda bitta `student_id_number` IKKI XIL
odamda uchradi (`U13045`). `UNIQUE` qo'ysak import ulardan birini jimgina
tashlab ketardi va reestr YOLG'ON gapirardi. Barcha qator saqlanadi,
izlash esa uchta natija beradi: topilmadi / bitta / BIR NECHTA. Oxirgisi
"tasdiqlab bo'lmadi" degani — bu rost javob, chunki qaysi biri ekani
haqiqatan noma'lum.

SNAPSHOT USULI: fayl versiyalanadi ("All Students (12).xlsx"), ya'ni
qayta import bo'ladi. Import eski qatorlarni O'CHIRMAYDI — `is_active`
ni `false` qiladi. Chetlatilgan talabaning izi qoladi va "nega
tasdiqlanmadi?" savoliga javob topiladi.

MAXFIYLIK: faylda pasport va JSHSHIR ham bor — ular IMPORT QILINMAYDI.
"Bu odam talabami?" savoliga ular kerak emas, saqlash esa xavfni keskin
oshiradi (reja §13 ma'lumot minimizatsiyasi).
"""
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


UPGRADE = [
    """CREATE TABLE student_registry (
           id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
           student_id_number VARCHAR(50) NOT NULL,
           full_name TEXT NOT NULL,
           group_name VARCHAR(50),
           course_year SMALLINT,
           program_hint VARCHAR(120),
           source_sheet VARCHAR(64) NOT NULL,
           source_file VARCHAR(255) NOT NULL,
           import_batch UUID NOT NULL,
           is_active BOOLEAN NOT NULL DEFAULT TRUE,
           created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
           updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
       )""",
    # Izlash HAR ro'yxatdan o'tishda bo'ladi va normallashtirilgan
    # (katta harfli) ID bo'yicha ketadi — manba faylda bir xil talaba
    # `ba16008` va `BA16008` ko'rinishida uchraydi.
    """CREATE INDEX idx_registry_lookup
           ON student_registry (student_id_number)
           WHERE is_active""",
    "CREATE INDEX idx_registry_batch ON student_registry (import_batch)",

    # ── Talaba qatoridagi natija ────────────────────────────────────────
    #
    # `data_source` TEGILMAYDI: u "kim aytdi" degan savolga javob beradi
    # va unga tayanib korxonaga nima ko'rsatilishi hal qilinadi (qaror I).
    # Reestr mosligi BOSHQA fakt — "bu odam ro'yxatda bor" — shuning uchun
    # alohida ustun. Aralashtirsak, reestrdan topilgan talabaning GPA'si
    # ham tasdiqlangandek ko'rinardi (GPA reestrda YO'Q).
    "ALTER TABLE students ADD COLUMN registry_matched_at TIMESTAMPTZ",
    """ALTER TABLE students ADD COLUMN registry_entry_id UUID
           REFERENCES student_registry(id) ON DELETE SET NULL""",
    # Tasdiqlanmaganlar navbati: xodim ularni bir so'rovda ko'radi.
    """CREATE INDEX idx_students_unmatched ON students (created_at)
           WHERE registry_matched_at IS NULL AND archived_at IS NULL""",
]

DOWNGRADE = [
    "DROP INDEX IF EXISTS idx_students_unmatched",
    "ALTER TABLE students DROP COLUMN IF EXISTS registry_entry_id",
    "ALTER TABLE students DROP COLUMN IF EXISTS registry_matched_at",
    "DROP TABLE IF EXISTS student_registry",
]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
