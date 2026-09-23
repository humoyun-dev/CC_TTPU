"""muhandislik profili va izohli saralash (reja 3-bosqich)

Revision ID: 0019
Revises: 0018
Create Date: 2026-09-24

Qabul mezoni: "har tavsiyada mos kelgan talab, yetishmayotgan ma'lumot va
dalil ko'rinadi; AI mustaqil yakuniy rad javobi bermaydi".

1. KO'NIKMALAR KATALOGI — `catalog_items` ning yangi turi `SKILL` va
   sinonimlar (`aliases`). Muammo: talaba "python3", vakansiya "Python"
   yozardi va saralash ularni HAR XIL ko'nikma deb hisoblardi. Endi ikki
   tomon ham kanonik nomga keltiriladi. Katalogda yo'q ko'nikma RAD
   ETILMAYDI — u o'z matni bilan qoladi (katalog to'liq bo'la olmaydi).

2. AFZAL TALABLAR — `jobs.preferred_skills`. `required_skills` MAJBURIY
   ma'nosini saqlaydi; afzal ko'nikma yo'qligi nomzodni pasaytirmaydi,
   bori ko'taradi.

3. DALIL — `student_skills.source` (talaba o'zi / CV / sertifikat / xodim)
   va `source_document_id`. Ilgari faqat `is_verified` bor edi: "Python"
   CV'dan kelganmi yoki talaba o'zi yozganmi — bilib bo'lmasdi, ya'ni
   talaba CV noto'g'ri o'qigan ko'nikmani ajrata olmasdi.
   Loyihalar — `student_projects` (sarlavha, tavsif, havola, ko'nikmalar).

4. XODIM TUZATISHI VA QAROR TARIXI — `assessment_overrides`. Xodim talab
   holatini ("suhbatda tekshirdim — Python bor") yoki umumiy xulosani
   o'zgartiradi, sababi MAJBURIY. Qator o'chmaydi — tarix.

5. SERTIFIKATNING TO'RT HOLATI ALOHIDA: "ma'lumot o'qildi", "shubhali
   belgi", "xodim ko'rdi" (`reviewed_at`), "manbadan tasdiqlandi"
   (`source_verified_*`). Ilgari bittasi (`status`) hammasini aralashtirardi:
   AI ishonch bilan o'qigan sertifikat ham, rasmiy portalda tekshirilgani
   ham bir xil `AI_VERIFIED` edi.

BACKFILL:
- `source`: tasdiqlangan ko'nikmani faqat verifikatsiya worker'i yaratadi
  -> `CERTIFICATE`; `proficiency_level = '—'` bilan tasdiqlanmagani CV
  worker'ining izi -> `CV`; qolgani `SELF`.
- `reviewed_at`: `verified_by` bor qatorlarda `updated_at` — aniq vaqt
  saqlanmagan, bu eng yaqin taxmin (keyingi har ko'rib chiqish aniq yozadi).

`SKILL` qiymati ENUM'dan QAYTARILMAYDI (PostgreSQL qiymatni o'chirishni
bilmaydi): downgrade katalog qatorlarini o'chiradi, qiymat esa foydalanilmay
qoladi. Shu sababli upgrade `ADD VALUE IF NOT EXISTS` bilan takrorlanadigan.
"""
from __future__ import annotations

from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None

# (code, uz, ru, en, sinonimlar). Kanonik nom — `name_en`: ko'nikma nomlari
# asosan xalqaro atamalar, va solishtirish tildan qat'i nazar bir xil
# bo'lishi kerak.
SKILLS = [
    ("PYTHON", "Python", "Python", "Python", ["python3", "py"]),
    ("CPP", "C++", "C++", "C++", ["cpp", "c plus plus"]),
    ("C", "C", "C", "C", ["c language", "ansi c"]),
    ("JAVA", "Java", "Java", "Java", []),
    ("JAVASCRIPT", "JavaScript", "JavaScript", "JavaScript", ["js", "ecmascript"]),
    ("TYPESCRIPT", "TypeScript", "TypeScript", "TypeScript", ["ts"]),
    ("SQL", "SQL", "SQL", "SQL", []),
    ("POSTGRESQL", "PostgreSQL", "PostgreSQL", "PostgreSQL", ["postgres", "psql"]),
    ("GIT", "Git", "Git", "Git", []),
    ("LINUX", "Linux", "Linux", "Linux", ["ubuntu"]),
    ("DOCKER", "Docker", "Docker", "Docker", []),
    ("REACT", "React", "React", "React", ["react.js", "reactjs"]),
    ("DJANGO", "Django", "Django", "Django", []),
    ("FASTAPI", "FastAPI", "FastAPI", "FastAPI", []),
    ("MACHINE_LEARNING", "Mashinaviy o'qitish", "Машинное обучение", "Machine learning",
     ["ml", "mashinali o'qitish"]),
    ("DATA_ANALYSIS", "Ma'lumotlar tahlili", "Анализ данных", "Data analysis", []),
    ("NETWORKING", "Kompyuter tarmoqlari", "Компьютерные сети", "Computer networking",
     ["networking", "ccna"]),
    ("MATLAB", "MATLAB", "MATLAB", "MATLAB", []),
    ("SIMULINK", "Simulink", "Simulink", "Simulink", []),
    ("AUTOCAD", "AutoCAD", "AutoCAD", "AutoCAD", ["acad", "auto cad"]),
    ("SOLIDWORKS", "SolidWorks", "SolidWorks", "SolidWorks", ["solid works"]),
    ("CATIA", "CATIA", "CATIA", "CATIA", ["catia v5"]),
    ("ANSYS", "ANSYS", "ANSYS", "ANSYS", []),
    ("FUSION360", "Fusion 360", "Fusion 360", "Fusion 360", ["autodesk fusion"]),
    ("INVENTOR", "Autodesk Inventor", "Autodesk Inventor", "Autodesk Inventor", ["inventor"]),
    ("REVIT", "Revit", "Revit", "Revit", ["autodesk revit"]),
    ("ARCHICAD", "ArchiCAD", "ArchiCAD", "ArchiCAD", []),
    ("SAP2000", "SAP2000", "SAP2000", "SAP2000", []),
    ("ETABS", "ETABS", "ETABS", "ETABS", []),
    ("LIRA", "LIRA-SAPR", "ЛИРА-САПР", "LIRA-SAPR", ["lira", "лира"]),
    ("PLC", "PLC dasturlash", "Программирование ПЛК", "PLC programming", ["plc"]),
    ("TIA_PORTAL", "TIA Portal", "TIA Portal", "TIA Portal", ["step 7", "step7"]),
    ("LABVIEW", "LabVIEW", "LabVIEW", "LabVIEW", []),
    ("ARDUINO", "Arduino", "Arduino", "Arduino", []),
    ("CNC", "CNC dasturlash", "Программирование ЧПУ", "CNC programming",
     ["cnc", "g-code", "чпу"]),
    ("GDT", "GD&T", "GD&T", "GD&T", ["geometric dimensioning and tolerancing"]),
    ("FEA", "Chekli elementlar tahlili", "Анализ методом конечных элементов",
     "Finite element analysis", ["fea", "fem", "мкэ"]),
    ("CFD", "CFD", "CFD", "CFD", ["computational fluid dynamics"]),
    ("EXCEL", "Microsoft Excel", "Microsoft Excel", "Microsoft Excel", ["excel", "ms excel"]),
    ("POWER_BI", "Power BI", "Power BI", "Power BI", ["powerbi"]),
    ("PROJECT_MANAGEMENT", "Loyiha boshqaruvi", "Управление проектами", "Project management",
     []),
]


def _q(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def _skills_insert() -> str:
    rows = []
    for i, (code, uz, ru, en, aliases) in enumerate(SKILLS, start=1):
        arr = "ARRAY[" + ", ".join(_q(a) for a in aliases) + "]::text[]" if aliases else "'{}'"
        rows.append(f"('SKILL', {_q(code)}, {_q(uz)}, {_q(ru)}, {_q(en)}, {arr}, {i})")
    return (
        "INSERT INTO catalog_items (type, code, name_uz, name_ru, name_en, aliases, sort_order)"
        " VALUES " + ", ".join(rows) + " ON CONFLICT (type, code) DO NOTHING"
    )


UPGRADE = [
    "ALTER TABLE catalog_items ADD COLUMN aliases TEXT[] NOT NULL DEFAULT '{}'",
    _skills_insert(),
    "ALTER TABLE jobs ADD COLUMN preferred_skills TEXT[] NOT NULL DEFAULT '{}'",
    """ALTER TABLE student_skills
        ADD COLUMN source VARCHAR(16) NOT NULL DEFAULT 'SELF'
            CONSTRAINT ck_student_skills_source
            CHECK (source IN ('SELF', 'CV', 'CERTIFICATE', 'STAFF')),
        ADD COLUMN source_document_id UUID
            REFERENCES student_documents(id) ON DELETE SET NULL""",
    "UPDATE student_skills SET source = 'CERTIFICATE' WHERE is_verified",
    "UPDATE student_skills SET source = 'CV' WHERE NOT is_verified AND proficiency_level = '—'",
    """CREATE TABLE student_projects (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        student_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
        title VARCHAR(255) NOT NULL CHECK (length(btrim(title)) > 0),
        description TEXT,
        url VARCHAR(500),
        skills TEXT[] NOT NULL DEFAULT '{}',
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )""",
    "CREATE INDEX idx_student_projects_student ON student_projects (student_id)",
    "CREATE TRIGGER trg_student_projects_updated BEFORE UPDATE ON student_projects "
    "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    """CREATE TABLE assessment_overrides (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        application_id UUID NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
        key VARCHAR(120) NOT NULL,
        status VARCHAR(16) NOT NULL,
        note TEXT NOT NULL CHECK (length(btrim(note)) > 0),
        created_by UUID REFERENCES users(id) ON DELETE SET NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )""",
    "CREATE INDEX idx_assessment_overrides_app ON assessment_overrides "
    "(application_id, created_at)",
    """ALTER TABLE student_documents
        ADD COLUMN reviewed_at TIMESTAMPTZ,
        ADD COLUMN source_verified_at TIMESTAMPTZ,
        ADD COLUMN source_verified_by UUID REFERENCES users(id) ON DELETE SET NULL,
        ADD COLUMN source_reference TEXT,
        ADD CONSTRAINT ck_documents_source_ref
            CHECK (source_verified_at IS NULL OR source_reference IS NOT NULL)""",
    "UPDATE student_documents SET reviewed_at = updated_at WHERE verified_by IS NOT NULL",
]

DOWNGRADE = [
    """ALTER TABLE student_documents
        DROP CONSTRAINT IF EXISTS ck_documents_source_ref,
        DROP COLUMN IF EXISTS source_reference,
        DROP COLUMN IF EXISTS source_verified_by,
        DROP COLUMN IF EXISTS source_verified_at,
        DROP COLUMN IF EXISTS reviewed_at""",
    "DROP TABLE IF EXISTS assessment_overrides",
    "DROP TABLE IF EXISTS student_projects",
    """ALTER TABLE student_skills
        DROP COLUMN IF EXISTS source_document_id,
        DROP COLUMN IF EXISTS source""",
    "ALTER TABLE jobs DROP COLUMN IF EXISTS preferred_skills",
    "DELETE FROM catalog_items WHERE type = 'SKILL'",
    "ALTER TABLE catalog_items DROP COLUMN IF EXISTS aliases",
]


def upgrade() -> None:
    # `ADD VALUE` o'z tranzaksiyasida bo'lishi SHART: yangi qiymat shu
    # tranzaksiyada ishlatilsa PostgreSQL "unsafe use of new value" beradi,
    # quyidagi INSERT esa aynan shuni qiladi.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE catalog_item_type ADD VALUE IF NOT EXISTS 'SKILL'")
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
