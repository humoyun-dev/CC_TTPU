"""Lokal DEMO ma'lumot: har admin va talaba ekrani "jonli" ko'rinsin.

Ishga tushirish (backend/ ichida, migratsiya va seed'dan keyin):
    python -m scripts.demo_data           # to'ldirish (idempotent)
    python -m scripts.demo_data --purge   # BARCHA demo ma'lumotni o'chirish

FAQAT `ENVIRONMENT=development` da ishlaydi.

TASHQI TA'SIR YO'Q — bu ataylab:
  - demo foydalanuvchida `telegram_id` ham, pochta ham yo'q;
  - Celery/AI/pochta chaqirilmaydi; servis funksiyalari emas, to'g'ridan-to'g'ri
    ORM qatorlari yoziladi (servislar outbox'ga TELEGRAM/EMAIL qo'yadi);
  - beat tiklari ilib olmasligi uchun: PENDING hujjat yo'q, `embedding_stale_at`
    bo'sh, suhbat va ariza eslatmalari "yuborilgan" (`reminded_at`), kuzatuv
    vazifasi xodimga o'tgan va eskalatsiya qilingan, bildirishnomalar PLATFORM
    kanalida va `SKIPPED` (drenaj ham shunday qiladi).

DEMO BELGISI (purge shunga tayanadi):
  - talaba: `student_id_number` ~ `^DM[0-9]{5}$`, login = ID kichik harfda,
    `registry_entry_id` bo'sh (dekanat reestriga HECH QACHON bog'lanmaydi);
  - korxona: `internal_notes` "[demo]" bilan boshlanadi; vakansiya va ro'yxat —
    demo korxonaniki; soha katalogi — `code` "DEMO_" bilan boshlanadi;
  - qolgan hamma narsa shu ota qatorlar orqali topiladi.

IDEMPOTENTLIK: har qator ID'si `uuid5` (barqaror kalitdan) va
`ON CONFLICT DO NOTHING` bilan yoziladi — ikkinchi ishga tushirish 0 ta yaratadi
va egasining demo ustida qilgan o'zgarishlarini bosib ketmaydi.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import hmac
import io
import uuid
from collections import Counter
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import and_, any_, delete, exists, func, or_, select, true
from sqlalchemy.dialects.postgresql import array
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core import academic
from app.core.config import settings
from app.models import (
    AIScoreCache,
    Application,
    AssessmentOverride,
    AuditLog,
    CandidateList,
    CandidateListMember,
    CatalogItem,
    Company,
    CompanyContact,
    CompanyInteraction,
    ConsentRecord,
    EmployerAccessLink,
    EmployerAccessLog,
    EmployerFeedback,
    EmploymentRequest,
    EmploymentSurvey,
    FollowUpTask,
    Interview,
    Job,
    NotificationOutbox,
    RegistrationDraft,
    StatusEvent,
    Student,
    StudentDocument,
    StudentLanguage,
    StudentProject,
    StudentRegistryEntry,
    StudentSkill,
    User,
)
from app.models.enums import (
    AccessAction,
    CandidacyStatus,
    CatalogItemType,
    CEFRLevel,
    DataSource,
    DocStatus,
    DocType,
    EmploymentStatus,
    FollowUpStage,
    Gender,
    InteractionKind,
    JobStatus,
    ListStatus,
    NotificationChannel,
    OutboxStatus,
    PartnershipStatus,
    RequestStatus,
    RequestType,
    SurveySource,
    UserLanguage,
    UserRole,
    Visibility,
    WorkMode,
)

ID_RE = r"^DM[0-9]{5}$"
NOTE = "[demo]"
INDUSTRY_PREFIX = "DEMO_"
NS = uuid.uuid5(uuid.NAMESPACE_URL, "ttpu-demo-data/v1")
TZ = academic.TZ
NOW = datetime.now(UTC)
TODAY = NOW.astimezone(TZ).date()

CS, AE, ME, CE = (
    "COMPUTER_ENGINEERING", "AUTOMOTIVE_ENGINEERING", "MECHANICAL_ENGINEERING",
    "CIVIL_ENGINEERING",
)


def did(*parts) -> uuid.UUID:
    """Barqaror ID — qayta ishga tushirishda AYNAN shu qator topiladi."""
    return uuid.uuid5(NS, ":".join(map(str, parts)))


def _h(*parts) -> int:
    return int(hashlib.sha256(":".join(map(str, parts)).encode()).hexdigest(), 16)


def at(days_ago: float, hh: int = 10, mm: int = 0) -> datetime:
    """Toshkent vaqti bo'yicha `days_ago` kun oldin, ish soatida."""
    d = TODAY - timedelta(days=days_ago)
    return datetime.combine(d, time(hh, mm), tzinfo=TZ).astimezone(UTC)


def ev_time(key: str, days_ago: int) -> datetime:
    return at(days_ago, 9 + _h(key, days_ago) % 8, _h(key, "m", days_ago) % 60)


# ── Ma'lumot ─────────────────────────────────────────────────────────────────

INDUSTRIES = [
    ("DEMO_AUTOMOTIVE", "Avtomobilsozlik", "Автомобилестроение", "Automotive"),
    ("DEMO_IT", "Axborot texnologiyalari", "Информационные технологии", "Information technology"),
    ("DEMO_MACHINERY", "Mashinasozlik", "Машиностроение", "Machinery"),
    ("DEMO_CONSTRUCTION", "Qurilish va loyihalash", "Строительство и проектирование",
     "Construction and design"),
    ("DEMO_ENERGY", "Energetika", "Энергетика", "Energy"),
]

# key: (nom, yuridik nom, soha, hudud, sayt, manzil, hamkorlik, MOU (kun oldin),
#       tavsif, kontaktlar, aloqalar)
# aloqa: (tur, kun oldin, xulosa, keyingi qadam, muddat (bugundan +kun), bajarilgan)
COMPANIES = {
    "turon": (
        "Turon Avtokomponent", "\"Turon Avtokomponent\" MChJ", "DEMO_AUTOMOTIVE", "TASHKENT",
        "https://turon-avto.example", "Toshkent viloyati, Olmaliq sanoat zonasi, 4-uchastka",
        PartnershipStatus.ACTIVE, 210,
        "Yengil avtomobillar uchun kuzov va plastik detallar ishlab chiqaradi. "
        "420 nafar xodim, o'z konstruktorlik byurosi bor.",
        [("Nodira Xasanova", "HR menejer", "+998990001101", "hr@turon-avto.example"),
         ("Rustam Aliqulov", "Texnik direktor", "+998990001102", "r.aliqulov@turon-avto.example")],
        [(InteractionKind.VISIT, 70, "Ishlab chiqarish sexiga tashrif. Kuzgi amaliyot va "
          "konstruktorlik bo'yicha o'rinlar kelishildi.",
          "Konstruktor-muhandis vakansiyasi matnini olish", -62, True),
         (InteractionKind.MEETING, 20, "Sifat nazorati lavozimiga bitiruvchimiz ishga "
          "qabul qilingani tasdiqlandi, korxona mamnun.", None, None, False),
         (InteractionKind.CALL, 3, "Konstruktor-muhandis lavozimi bo'yicha ish taklifi "
          "shartlari muhokama qilindi.",
          "Rasmiy taklif xatini olib, talabaga yetkazish", 0, False)],
    ),
    "kodsoy": (
        "Kodsoy Dasturiy Yechimlar", "\"Kodsoy Dasturiy Yechimlar\" MChJ", "DEMO_IT",
        "TASHKENT_CITY", "https://kodsoy.example", "Toshkent sh., Yunusobod tumani, 19-kvartal, 7-uy",
        PartnershipStatus.ACTIVE, 150,
        "Bank va logistika kompaniyalari uchun veb va mobil ilovalar ishlab chiqaradi. "
        "85 nafar dasturchi, har yili stajyorlar oqimi.",
        [("Dilshod Ergashev", "Texnik rahbar (CTO)", "+998990001201", "d.ergashev@kodsoy.example"),
         ("Aziza Karimova", "HR mutaxassisi", "+998990001202", "hr@kodsoy.example")],
        [(InteractionKind.MEETING, 58, "Backend va frontend stajyorlari bo'yicha kuzgi "
          "ehtiyoj muhokama qilindi.", "Vakansiyalarni tizimga kiritish", -55, True),
         (InteractionKind.EMAIL, 5, "Korxona nomzodlardan biriga qiziqish bildirdi va "
          "suhbat vaqtlarini taklif qildi.",
          "Suhbat vaqtini talaba bilan kelishib, korxonaga javob berish", -2, False)],
    ),
    "raqam": (
        "Raqam Tahlil Laboratoriyasi", "\"Raqam Tahlil Laboratoriyasi\" MChJ", "DEMO_IT",
        "TASHKENT_CITY", "https://raqam-lab.example", "Toshkent sh., Chilonzor tumani, 9-kvartal, 12-uy",
        PartnershipStatus.NEGOTIATING, None,
        "Chakana savdo va telekom mijozlari uchun ma'lumotlar tahlili va prognoz modellari.",
        [("Bobur Rahmonov", "Ma'lumotlar bo'limi rahbari", "+998990001301",
          "b.rahmonov@raqam-lab.example")],
        [(InteractionKind.CALL, 36, "Junior tahlilchi va ML amaliyotchi o'rinlari bo'yicha "
          "dastlabki suhbat.", "Hamkorlik memorandumi loyihasini yuborish", 6, False)],
    ),
    "zarnigor": (
        "Zarnigor Mashinasozlik", "\"Zarnigor Mashinasozlik\" MChJ", "DEMO_MACHINERY", "NAVOI",
        "https://zarnigor-mash.example", "Navoiy sh., Sanoat ko'chasi, 31-uy",
        PartnershipStatus.ACTIVE, 300,
        "Kon-metallurgiya uskunalari uchun ehtiyot qismlar va metall konstruksiyalar "
        "ishlab chiqaradi. CNC sexi 2025-yilda yangilangan.",
        [("Shuhrat Qosimov", "Bosh texnolog", "+998990001401", "s.qosimov@zarnigor-mash.example"),
         ("Gavhar Tojiyeva", "Kadrlar bo'limi boshlig'i", "+998990001402",
          "kadrlar@zarnigor-mash.example")],
        [(InteractionKind.VISIT, 46, "CNC sexi bilan tanishuv; ikki o'rin bo'yicha so'rov "
          "olindi.", "Mexanik-texnolog vakansiyasini e'lon qilish", -44, True)],
    ),
    "yashil": (
        "Yashil Energiya Tizimlari", "\"Yashil Energiya Tizimlari\" MChJ", "DEMO_ENERGY",
        "TASHKENT", "https://yashil-energiya.example", "Toshkent viloyati, Chirchiq sh., Amir Temur ko'chasi, 5-uy",
        PartnershipStatus.PROSPECT, None,
        "Quyosh elektr stansiyalari uchun avtomatika va monitoring tizimlarini o'rnatadi.",
        [("Elyor Mahmudov", "Loyiha menejeri", "+998990001501", "e.mahmudov@yashil-energiya.example")],
        [(InteractionKind.MEETING, 16, "PLC avtomatlashtirish muhandisi bo'yicha yopiq "
          "vakansiya kelishildi.", "Hamkorlik shartlari bo'yicha taqdimot tayyorlash", 4, False)],
    ),
    "vodiy": (
        "Vodiy Agromash", "\"Vodiy Agromash\" MChJ", "DEMO_MACHINERY", "FERGANA",
        "https://vodiy-agromash.example", "Farg'ona sh., Mustaqillik ko'chasi, 88-uy",
        PartnershipStatus.ACTIVE, 90,
        "Paxta va g'alla yig'ish texnikasi uchun agregatlar ishlab chiqaradi.",
        [("Hamida Yusupova", "HR menejer", "+998990001601", "hr@vodiy-agromash.example")],
        [(InteractionKind.CALL, 31, "Loyihalash bo'limiga bitta muhandis kerakligi "
          "aytildi, talablar olindi.", None, None, False)],
    ),
    "afrosiyob": (
        "Afrosiyob Qurilish Loyiha", "\"Afrosiyob Qurilish Loyiha\" MChJ", "DEMO_CONSTRUCTION",
        "SAMARKAND", "https://afrosiyob-loyiha.example", "Samarqand sh., Universitet xiyoboni, 15-uy",
        PartnershipStatus.NEGOTIATING, None,
        "Turar-joy va jamoat binolarini loyihalash, BIM modellashtirish xizmatlari.",
        [("Sardorbek Ismoilov", "Bosh muhandis", "+998990001701", "s.ismoilov@afrosiyob-loyiha.example"),
         ("Zuhra Nazarova", "Ofis menejeri", "+998990001702", "office@afrosiyob-loyiha.example")],
        [(InteractionKind.MEETING, 39, "Konstruktiv hisob va BIM bo'yicha ikki yo'nalishda "
          "nomzod kerakligi kelishildi.", "Vakansiyalarni tizimga kiritish", -37, True),
         (InteractionKind.EMAIL, 2, "Nomzod bilan suhbat sanasi tasdiqlandi.", None, None, False)],
    ),
    "buxoro": (
        "Buxoro Ko'prik Qurilish", "\"Buxoro Ko'prik Qurilish\" MChJ", "DEMO_CONSTRUCTION",
        "BUKHARA", "https://buxoro-koprik.example", "Buxoro sh., Gijduvon yo'li, 12-km",
        PartnershipStatus.PAUSED, 400,
        "Avtomobil yo'llari va ko'priklar qurilishi; mavsumiy amaliyot o'rinlari beradi.",
        [("Anvar Haydarov", "Ishlab chiqarish bo'limi boshlig'i", "+998990001801",
          "a.haydarov@buxoro-koprik.example")],
        [(InteractionKind.CALL, 26, "Mavsumiy stajyorlar so'raldi; qishda qabul "
          "to'xtatilishi aytildi.", None, None, False)],
    ),
}

_DESC = (
    "{intro}\n\nVazifalar:\n{duties}\n\nTalablar:\n{reqs}\n\n"
    "Biz taklif qilamiz: rasmiy ishga joylashish, tajribali murabbiy, "
    "o'qish bilan moslashuvchan jadval."
)

# key: (korxona, nom, yo'nalish, holat, ko'rinish, min_gpa, min til, majburiy,
#       afzal, ish rejimi, hudud, o'rin, muddat (+kun), yaratilgan (kun oldin),
#       kirish, vazifalar)
JOBS = {
    "J1": ("kodsoy", "Junior Python dasturchi (backend)", CS, JobStatus.ACTIVE, Visibility.PUBLIC,
           3.0, "B1", ["Python", "SQL", "Git"], ["FastAPI", "Docker", "PostgreSQL"],
           WorkMode.HYBRID, "TASHKENT_CITY", 3, 25, 55,
           "Logistika platformamizning backend jamoasiga junior dasturchi izlaymiz.",
           "- REST API xizmatlarini ishlab chiqish\n- SQL so'rovlarni optimallashtirish\n"
           "- kod sharhida qatnashish"),
    "J2": ("kodsoy", "Frontend dasturchi-stajyor (React)", CS, JobStatus.ACTIVE, Visibility.PUBLIC,
           2.8, "B1", ["JavaScript", "React"], ["TypeScript", "Git"],
           WorkMode.REMOTE, "TASHKENT_CITY", 2, 30, 40,
           "Mijozlar kabineti uchun React interfeyslarini yaratuvchi stajyor kerak.",
           "- dizayn maketlarini komponentlarga aylantirish\n- API bilan integratsiya"),
    "J3": ("raqam", "Ma'lumotlar tahlilchisi (junior)", CS, JobStatus.ACTIVE, Visibility.PUBLIC,
           3.2, "B2", ["SQL", "Python", "Ma'lumotlar tahlili"], ["Power BI", "Microsoft Excel"],
           WorkMode.ONSITE, "TASHKENT_CITY", 2, 18, 35,
           "Chakana savdo mijozlari uchun hisobot va tahlil jamoasiga qo'shiling.",
           "- savdo ma'lumotlarini tozalash va tahlil qilish\n- Power BI hisobotlari"),
    "J4": ("raqam", "Mashinaviy o'qitish bo'yicha amaliyotchi", CS, JobStatus.ACTIVE,
           Visibility.PRIVATE, 3.5, "B2", ["Python", "Mashinaviy o'qitish"], ["SQL", "Docker"],
           WorkMode.HYBRID, "TASHKENT_CITY", 1, 21, 20,
           "Talab prognozi modellari ustida ishlaydigan yopiq amaliyot o'rni.",
           "- modellarni o'qitish va baholash\n- tajribalar natijasini hujjatlashtirish"),
    "J5": ("turon", "Konstruktor-muhandis (kuzov detallari)", AE, JobStatus.ACTIVE,
           Visibility.PUBLIC, 3.0, "B1", ["CATIA", "GD&T"], ["ANSYS", "SolidWorks"],
           WorkMode.ONSITE, "TASHKENT", 3, 20, 58,
           "Kuzov va plastik detallar konstruktorlik byurosiga muhandis kerak.",
           "- 3D modellar va chizmalar tayyorlash\n- tolerantlik tahlili"),
    "J6": ("turon", "Sifat nazorati muhandisi", AE, JobStatus.CLOSED, Visibility.PUBLIC,
           2.8, "B1", ["GD&T", "Microsoft Excel"], ["AutoCAD"],
           WorkMode.ONSITE, "TASHKENT", 1, -10, 60,
           "Kirish nazorati bo'limiga sifat muhandisi (o'rin to'ldirildi).",
           "- o'lchov protokollarini yuritish\n- nomuvofiqliklarni tahlil qilish"),
    "J7": ("turon", "Avtomobil elektronikasi bo'yicha stajyor", AE, JobStatus.ACTIVE,
           Visibility.PUBLIC, 2.7, "B1", ["MATLAB", "Simulink"], ["PLC dasturlash", "Arduino"],
           WorkMode.HYBRID, "TASHKENT", 2, 35, 12,
           "Elektron boshqaruv bloklarini sinash laboratoriyasiga stajyor.",
           "- stend sinovlarini o'tkazish\n- Simulink modellarini yangilash"),
    "J8": ("zarnigor", "Mexanik-texnolog (CNC)", ME, JobStatus.ACTIVE, Visibility.PUBLIC,
           2.8, "A2", ["CNC dasturlash", "SolidWorks"], ["Autodesk Inventor", "GD&T"],
           WorkMode.ONSITE, "NAVOI", 2, 28, 45,
           "Yangilangan CNC sexiga texnolog izlaymiz.",
           "- boshqaruv dasturlarini tayyorlash\n- texnologik kartalarni yuritish"),
    "J9": ("vodiy", "Loyihalash muhandisi (qishloq xo'jaligi texnikasi)", ME, JobStatus.ACTIVE,
           Visibility.PUBLIC, 3.0, "B1", ["SolidWorks", "Chekli elementlar tahlili"],
           ["ANSYS", "Fusion 360"], WorkMode.ONSITE, "FERGANA", 1, 14, 30,
           "Yig'im texnikasi agregatlarini loyihalash bo'limiga muhandis.",
           "- detallarni modellashtirish\n- mustahkamlik hisoblari"),
    "J10": ("yashil", "Avtomatlashtirish muhandisi (PLC)", ME, JobStatus.ACTIVE,
            Visibility.PRIVATE, 3.2, "B2", ["PLC dasturlash", "TIA Portal"], ["MATLAB", "LabVIEW"],
            WorkMode.HYBRID, "TASHKENT", 1, 24, 15,
            "Quyosh stansiyalari avtomatikasi bo'yicha yopiq o'rin.",
            "- PLC dasturlarini yozish va sozlash\n- obyektda ishga tushirish"),
    "J11": ("afrosiyob", "Konstruktiv hisob-kitob muhandisi", CE, JobStatus.ACTIVE,
            Visibility.PUBLIC, 3.0, "B1", ["SAP2000", "AutoCAD"], ["ETABS", "LIRA-SAPR"],
            WorkMode.ONSITE, "SAMARKAND", 2, 22, 38,
            "Turar-joy majmualarini loyihalash guruhiga hisobchi-muhandis.",
            "- karkas hisoblari\n- chizmalarni rasmiylashtirish"),
    "J12": ("afrosiyob", "BIM modellashtiruvchi (Revit)", CE, JobStatus.ACTIVE, Visibility.PUBLIC,
            2.7, "B1", ["Revit", "AutoCAD"], ["ArchiCAD"],
            WorkMode.HYBRID, "SAMARKAND", 2, 40, 10,
            "Jamoat binolari BIM modellarini yurituvchi mutaxassis.",
            "- Revit modellarini yaratish\n- hajmlar vedomostini chiqarish"),
    "J13": ("buxoro", "Yo'l qurilishi bo'yicha muhandis-stajyor", CE, JobStatus.ACTIVE,
            Visibility.PUBLIC, 2.5, "A2", ["AutoCAD", "Microsoft Excel"], ["Loyiha boshqaruvi"],
            WorkMode.ONSITE, "BUKHARA", 3, 16, 25,
            "Mavsumiy yo'l qurilishi obyektlarida stajirovka.",
            "- ish hajmlarini hisoblash\n- obyekt hujjatlarini yuritish"),
    "J14": ("zarnigor", "Texnik hujjatlar muhandisi", ME, JobStatus.ACTIVE, Visibility.PUBLIC,
            2.6, "B1", ["AutoCAD", "Autodesk Inventor"], ["GD&T"],
            WorkMode.ONSITE, "NAVOI", 1, 45, 5,
            "Konstruktorlik hujjatlari arxivini raqamlashtirish loyihasi.",
            "- chizmalarni Inventor'da qayta chizish\n- hujjatlar reestrini yuritish"),
}

_Y, _M, _B = "Yuqori", "O'rta", "Boshlang'ich"

# key: (ism, familiya, jins, yo'nalish, cohort, GPA, interfeys tili, en, ru, hudud,
#       ish rejimi, ko'nikmalar [(nom, daraja, tasdiqlangan)], bio, loyihalar)
STUDENTS = {
    "s1": ("Jasur", "Toshmatov", "M", CS, 2023, 3.62, "UZ", "B2", "B1", "TASHKENT_CITY",
           WorkMode.HYBRID,
           [("Python", _Y, True), ("SQL", _M, True), ("Git", _M, False), ("FastAPI", _M, False),
            ("Docker", _B, False), ("PostgreSQL", _M, False)],
           "Backend dasturlashga qiziqaman. Ikki yildan beri Python va FastAPI bilan kichik "
           "loyihalar qilaman, universitet hakatonida 2-o'rinni olganman.",
           [("Talabalar davomati API", "FastAPI va PostgreSQL asosidagi davomat xizmati.",
             ["Python", "FastAPI", "PostgreSQL"])]),
    "s2": ("Malika", "Rahimova", "F", CS, 2023, 3.85, "EN", "C1", "B2", "TASHKENT_CITY",
           WorkMode.ONSITE,
           [("Python", _Y, True), ("SQL", _Y, True), ("Mashinaviy o'qitish", _M, False),
            ("Ma'lumotlar tahlili", _Y, True), ("Power BI", _M, False)],
           "Ma'lumotlar tahlili va mashinaviy o'qitish yo'nalishida ishlashni xohlayman. "
           "Kaggle musobaqalarida qatnashaman.",
           [("Havo sifati prognozi", "Toshkent havosi sifati uchun regressiya modeli.",
             ["Python", "Mashinaviy o'qitish"]),
            ("Savdo hisobotlari paneli", "Power BI'da do'kon savdosi tahlili.",
             ["Power BI", "SQL"])]),
    "s3": ("Bekzod", "Nurmatov", "M", CS, 2024, 3.18, "UZ", "B1", "B2", "TASHKENT",
           WorkMode.ANY,
           [("Python", _M, False), ("SQL", _M, False), ("Ma'lumotlar tahlili", _B, False),
            ("Microsoft Excel", _Y, False)],
           "Uchinchi kurs talabasiman, ma'lumotlar bilan ishlash bo'yicha stajirovka izlayapman.",
           []),
    "s4": ("Nilufar", "Saidova", "F", CS, 2022, 3.71, "UZ", "B2", "C1", "TASHKENT_CITY",
           WorkMode.ONSITE,
           [("Python", _Y, True), ("Django", _M, False), ("FastAPI", _M, True),
            ("PostgreSQL", _M, False), ("Docker", _M, False), ("Git", _Y, False)],
           "2026-yil bitiruvchisi. Bitiruv ishim — mikroservislar asosida kutubxona tizimi.",
           [("Kutubxona mikroservislari", "Bitiruv ishi: FastAPI, Docker, PostgreSQL.",
             ["FastAPI", "Docker", "PostgreSQL"])]),
    "s5": ("Otabek", "Xolmatov", "M", CS, 2025, 3.02, "UZ", "B1", None, "FERGANA",
           WorkMode.REMOTE,
           [("JavaScript", _M, False), ("React", _B, False), ("TypeScript", _B, False),
            ("Git", _M, False)],
           "Frontend dasturlashni o'rganyapman, birinchi amaliyotimni izlayapman.",
           [("Ob-havo ilovasi", "React va ochiq API asosidagi kichik ilova.",
             ["React", "JavaScript"])]),
    "s6": ("Shahzoda", "Ergasheva", "F", CS, 2024, 3.47, "RU", "B2", "C1", "TASHKENT_CITY",
           WorkMode.HYBRID,
           [("Python", _M, True), ("JavaScript", _M, False), ("React", _M, False),
            ("SQL", _M, False)],
           "Full-stack dasturlashga qiziqaman, jamoada ishlashni yaxshi ko'raman.",
           [("Kampus tadbirlari sayti", "Talabalar kengashi uchun tadbirlar ro'yxati.",
             ["React", "Python"])]),
    "s7": ("Sanjar", "Abdullayev", "M", CS, 2023, 2.91, "UZ", "B1", None, "NAMANGAN",
           WorkMode.REMOTE,
           [("JavaScript", _Y, False), ("React", _M, False), ("Linux", _M, False),
            ("Python", _B, False)],
           "Kichik bizneslar uchun frilans veb-saytlar qilaman.",
           [("Do'kon uchun veb-sayt", "Mahalliy do'kon uchun katalog sayti.", ["JavaScript"])]),
    "s8": ("Zarina", "Qodirova", "F", CS, 2026, None, "UZ", "B2", None, "TASHKENT_CITY",
           WorkMode.ANY,
           [("Python", _B, False), ("C++", _B, False)],
           "Birinchi kurs talabasiman, dasturlash olimpiadalarida qatnashaman.", []),
    "s9": ("Azizbek", "Yo'ldoshev", "M", AE, 2023, 3.41, "UZ", "B2", "B1", "TASHKENT",
           WorkMode.ONSITE,
           [("CATIA", _Y, True), ("GD&T", _M, True), ("ANSYS", _M, False), ("SolidWorks", _M, False)],
           "Kuzov konstruksiyasi va yengil materiallar mavzusiga qiziqaman.",
           [("Formula Student shassi", "Universitet jamoasi uchun shassi tahlili.",
             ["CATIA", "ANSYS"])]),
    "s10": ("Kamola", "Mirzayeva", "F", AE, 2024, 3.76, "EN", "B2", "B2", "TASHKENT_CITY",
            WorkMode.HYBRID,
            [("CATIA", _M, True), ("SolidWorks", _Y, False), ("MATLAB", _M, False),
             ("GD&T", _B, False)],
            "Avtomobil dizayni va konstruksiyasi bo'yicha tajriba orttirmoqchiman.",
            [("Eshik tutqichi redizayni", "Plastik detalning yengillashtirilgan varianti.",
              ["SolidWorks"])]),
    "s11": ("Doston", "Usmonov", "M", AE, 2022, 3.12, "UZ", "B1", "B2", "TASHKENT",
            WorkMode.ONSITE,
            [("GD&T", _Y, True), ("Microsoft Excel", _Y, False), ("AutoCAD", _M, False)],
            "2026-yil bitiruvchisi, sifat nazorati yo'nalishida ishlayman.", []),
    "s12": ("Farrux", "Hamroyev", "M", AE, 2023, 2.95, "UZ", "A2", "B2", "KASHKADARYA",
            WorkMode.ONSITE,
            [("AutoCAD", _M, False), ("MATLAB", _B, False)],
            "Avtoservis markazida yarim stavkada diagnostika ustasi bo'lib ishlayman.", []),
    "s13": ("Madina", "Tursunova", "F", AE, 2025, 3.55, "UZ", "B2", None, "TASHKENT_CITY",
            WorkMode.HYBRID,
            [("MATLAB", _M, False), ("Simulink", _B, False), ("Arduino", _M, False)],
            "Avtomobil elektronikasi va diagnostika tizimlariga qiziqaman.",
            [("Arduino asosidagi OBD o'quvchi", "Avtomobil xatolik kodlarini o'qish qurilmasi.",
              ["Arduino"])]),
    "s14": ("Ulug'bek", "Sobirov", "M", AE, 2024, 3.0, "RU", "B1", "C1", "TASHKENT_CITY",
            WorkMode.ANY,
            [("MATLAB", _M, False), ("PLC dasturlash", _B, False), ("Arduino", _M, False)],
            "Hozircha o'qishga e'tibor qaratyapman, keyingi yil amaliyot rejalashtiryapman.", []),
    "s15": ("Sherzod", "Karimberdiyev", "M", ME, 2023, 3.28, "UZ", "B1", None, "NAVOI",
            WorkMode.ONSITE,
            [("SolidWorks", _M, False), ("CNC dasturlash", _M, False),
             ("Autodesk Inventor", _B, False)],
            "Navoiydanman, ishlab chiqarish texnologiyalari bo'yicha ishlamoqchiman.", []),
    "s16": ("Dilfuza", "Ismoilova", "F", ME, 2024, 3.66, "UZ", "B2", "B1", "FERGANA",
            WorkMode.ONSITE,
            [("SolidWorks", _Y, False), ("Chekli elementlar tahlili", _M, False),
             ("ANSYS", _M, False), ("PLC dasturlash", _B, False)],
            "Mustahkamlik hisoblari va qishloq xo'jaligi texnikasiga qiziqaman.",
            [("Kultivator panjasi hisobi", "ANSYS'da kuchlanish tahlili.",
              ["ANSYS", "Chekli elementlar tahlili"])]),
    "s17": ("Javohir", "Normurodov", "M", ME, 2022, 3.05, "UZ", "B1", "B1", "NAVOI",
            WorkMode.ONSITE,
            [("CNC dasturlash", _Y, True), ("SolidWorks", _M, True), ("GD&T", _M, False)],
            "2026-yil bitiruvchisi, CNC texnologiyalari bo'yicha mutaxassis.", []),
    "s18": ("Gulnoza", "Aliyeva", "F", ME, 2025, 3.4, "UZ", "B2", None, "TASHKENT_CITY",
            WorkMode.ANY,
            [("Fusion 360", _M, False), ("AutoCAD", _M, False), ("PLC dasturlash", _B, False)],
            "Ikkinchi kurs talabasiman, hozircha o'qishga e'tibor beryapman.", []),
    "s19": ("Akmal", "Jo'rayev", "M", ME, 2023, 2.76, "UZ", "A2", "B1", "SAMARKAND",
            WorkMode.ONSITE,
            [("AutoCAD", _M, False), ("CNC dasturlash", _B, False), ("SolidWorks", _B, False)],
            "Samarqandda ishlab chiqarish korxonasida ishlashni istayman.", []),
    "s20": ("Sevara", "Botirova", "F", CE, 2023, 3.81, "EN", "B2", "B2", "SAMARKAND",
            WorkMode.HYBRID,
            [("Revit", _Y, True), ("AutoCAD", _Y, True), ("ArchiCAD", _M, False)],
            "BIM texnologiyalari va barqaror arxitektura bo'yicha ishlamoqchiman.",
            [("Maktab binosi BIM modeli", "Revit'da to'liq BIM model va vedomostlar.",
              ["Revit"])]),
    "s21": ("Islom", "Qurbonov", "M", CE, 2024, 3.1, "UZ", "B1", None, "BUKHARA",
            WorkMode.ONSITE,
            [("AutoCAD", _M, False), ("Microsoft Excel", _M, False), ("SAP2000", _B, False)],
            "Yo'l va ko'prik qurilishiga qiziqaman, Buxorodan.", []),
    "s22": ("Mohinur", "Hasanova", "F", CE, 2022, 3.52, "UZ", "B2", "B2", "SAMARKAND",
            WorkMode.ONSITE,
            [("SAP2000", _Y, True), ("ETABS", _M, True), ("AutoCAD", _Y, False),
             ("LIRA-SAPR", _M, False)],
            "2026-yil bitiruvchisi, konstruktiv hisoblar bo'yicha ishlayman.",
            [("9 qavatli uy karkasi", "SAP2000'da seysmik hisob.", ["SAP2000", "ETABS"])]),
    "s23": ("Behruz", "Fayziyev", "M", CE, 2025, 2.84, "UZ", "A2", None, "BUKHARA",
            WorkMode.ONSITE,
            [("AutoCAD", _B, False), ("Microsoft Excel", _M, False)],
            "Yo'l qurilishi bo'yicha birinchi ish tajribamni izlayapman.", []),
    "s24": ("Lola", "Nazarova", "F", CE, 2026, None, "RU", "B1", "C2", "TASHKENT_CITY",
            WorkMode.ANY,
            [("AutoCAD", _B, False)],
            "Birinchi kurs talabasiman.", []),
}

# Bandlik so'rovnomasi (ro'yxatdan o'tishdagi javob).
SURVEY = {
    "s7": (EmploymentStatus.SELF_EMPLOYED, "Frilanser (veb-saytlar)", "Veb-dasturchi", None),
    "s12": (EmploymentStatus.EMPLOYED, "Avtoservis markazi", "Diagnostika ustasi (yarim stavka)", None),
    "s8": (EmploymentStatus.STUDYING, None, None, "Yozgi amaliyot"),
    "s18": (EmploymentStatus.STUDYING, None, None, None),
    "s14": (EmploymentStatus.NOT_SEEKING, None, None, None),
    "s24": (EmploymentStatus.NOT_SEEKING, None, None, None),
}

# Nomzodliklar: key: (vakansiya, talaba, saralangan (kun oldin), [(bosqich, kun oldin)], qo'shimcha)
INV, CON, DEC, SHA, ITV, OFF, STA, REJ = (
    "INVITED", "CONSENTED", "DECLINED", "SHARED", "INTERVIEW", "OFFERED", "STARTED", "REJECTED",
)
CANDIDACIES = {
    "a": ("J6", "s11", 58, [(INV, 56), (CON, 55), (SHA, 53), (ITV, 47), (OFF, 42), (STA, 35)],
          {"list": "L4", "source": "STAFF"}),
    "b": ("J1", "s4", 52, [(INV, 50), (CON, 49), (SHA, 47), (ITV, 40), (OFF, 33), (STA, 21)],
          {"source": "EMPLOYER", "list": "L2"}),
    "c": ("J8", "s17", 43, [(INV, 41), (CON, 40), (SHA, 38), (ITV, 30), (OFF, 24), (STA, 12)],
          {"list": "L5", "source": "STUDENT"}),
    "d": ("J5", "s9", 55, [(INV, 50), (CON, 48), (SHA, 45), (ITV, 30), (OFF, 6)],
          {"list": "L1", "offer": ("Konstruktor-muhandis", "8 500 000 so'm", 16)}),
    "e": ("J11", "s22", 36, [(INV, 34), (CON, 33), (SHA, 30), (ITV, 20), (OFF, 4)],
          {"list": "L6", "offer": ("Konstruktiv hisob-kitob muhandisi", "7 000 000 so'm", 28)}),
    "f": ("J1", "s1", 52, [(INV, 50), (CON, 48), (SHA, 47), (ITV, 9)], {"list": "L2"}),
    "g": ("J3", "s2", 33, [(INV, 31), (CON, 30), (SHA, 28), (ITV, 5)], {"list": "L7"}),
    "h": ("J12", "s20", 9, [(INV, 8), (CON, 7), (SHA, 6), (ITV, 2)], {"list": "L8"}),
    "i": ("J5", "s10", 55, [(INV, 50), (CON, 49), (SHA, 45)], {"list": "L1"}),
    "j": ("J1", "s6", 52, [(INV, 50), (CON, 48), (SHA, 47)], {"list": "L2"}),
    "k": ("J3", "s3", 33, [(INV, 31), (CON, 29), (SHA, 28)], {"list": "L7"}),
    "l": ("J9", "s16", 29, [(INV, 6), (CON, 5), (SHA, 3)], {"list": "L9"}),
    "m": ("J2", "s5", 38, [(INV, 36), (CON, 34)], {}),
    "n": ("J8", "s15", 43, [(INV, 41), (CON, 39)], {}),
    "o": ("J13", "s21", 23, [(INV, 20), (CON, 18)], {}),
    "p": ("J7", "s13", 11, [(INV, 10)], {}),
    "q": ("J2", "s7", 38, [(INV, 12)], {}),
    "r": ("J13", "s23", 23, [(INV, 5)], {}),
    "s": ("J5", "s12", 55, [(INV, 50), (DEC, 48)],
          {"list": "L1", "reason": "Hozir boshqa joyda yarim stavkada ishlayapman, vaqtim yetmaydi"}),
    "t": ("J9", "s19", 29, [(INV, 28), (DEC, 26)],
          {"reason": "Farg'onaga ko'chib o'tish imkoniyatim yo'q"}),
    "u": ("J1", "s7", 52, [(INV, 50), (CON, 49), (SHA, 47), (REJ, 38)],
          {"list": "L2", "code": "SKILLS_GAP", "source": "EMPLOYER",
           "reason": "Korxona texnik topshiriq natijasini yetarli deb topmadi"}),
    "v": ("J8", "s19", 43, [(INV, 41), (CON, 40), (SHA, 38), (ITV, 31), (REJ, 25)],
          {"list": "L5", "code": "EXPERIENCE",
           "reason": "Korxona CNC dastgohlarida kamida olti oylik amaliy tajriba talab qildi"}),
    # Faqat AI saralagan — talabaga hali hech narsa aytilmagan (INTERNAL).
    "w1": ("J4", "s2", 3, [], {"list": "L3"}),
    "w2": ("J4", "s1", 3, [], {"list": "L3"}),
    "w3": ("J4", "s3", 3, [], {"list": "L3"}),
    "w4": ("J10", "s16", 14, [], {}),
    "w5": ("J10", "s18", 14, [], {}),
    "w6": ("J14", "s18", 4, [], {}),
    "w7": ("J14", "s15", 4, [], {}),
    "w8": ("J12", "s21", 9, [], {}),
    "w9": ("J12", "s23", 9, [], {}),
    "w10": ("J7", "s14", 11, [], {}),
}

# key: (korxona, vakansiya, nom, holat, yaratilgan, taqdim etilgan, izoh)
LISTS = {
    "L1": ("turon", "J5", "Konstruktor-muhandislar — sentabr", ListStatus.SHARED, 52, 45,
           "Uch nomzod; bittasi rad etdi."),
    "L2": ("kodsoy", "J1", "Backend stajyorlar — kuzgi oqim", ListStatus.SHARED, 51, 47,
           "Korxona havola orqali ko'rib chiqmoqda."),
    "L3": ("raqam", "J4", "ML amaliyot — ichki saralash", ListStatus.DRAFT, 3, None,
           "AI saralagan nomzodlar; rozilik hali so'ralmagan."),
    # Korxonaga yuborilgan HAR nomzodlik ro'yxat orqali ketadi (haqiqiy oqim
    # shunday) — ilgari 8 tasi ro'yxatsiz edi va yon ustun soni sahifadagi
    # belgilardan farq qilardi.
    "L4": ("turon", "J6", "Sifat nazorati — avgust", ListStatus.SHARED, 54, 53, "Bitta nomzod; ishga qabul qilindi."),
    "L5": ("zarnigor", "J8", "CNC texnologlar — avgust", ListStatus.SHARED, 39, 38, "Ikki nomzod: biri ishga kirdi, biri rad etildi."),
    "L6": ("afrosiyob", "J11", "Hisob-kitob muhandisi", ListStatus.SHARED, 31, 30, "Ish taklifi javobi kutilmoqda."),
    "L7": ("raqam", "J3", "Ma'lumotlar tahlilchilari", ListStatus.SHARED, 29, 28, "Korxona bitta nomzod bilan suhbat o'tkazdi."),
    "L8": ("afrosiyob", "J12", "BIM modellashtiruvchilar", ListStatus.SHARED, 7, 6, "Suhbat natijasi yozilishi kerak."),
    "L9": ("vodiy", "J9", "Loyihalash muhandislari", ListStatus.SHARED, 4, 3, "Yangi yuborildi."),
}

# Hujjatlar: (talaba, tur, holat, xodim tasdig'i, ishonch, til darajasi, izoh)
DOCS = {
    "cv1": ("s1", DocType.RESUME_CV, DocStatus.AI_VERIFIED, True, 86, None, None),
    "cv2": ("s2", DocType.RESUME_CV, DocStatus.AI_VERIFIED, True, 93, None, None),
    "cv4": ("s4", DocType.RESUME_CV, DocStatus.AI_VERIFIED, True, 90, None, None),
    "cv6": ("s6", DocType.RESUME_CV, DocStatus.AI_VERIFIED, True, 84, None, None),
    "cv9": ("s9", DocType.RESUME_CV, DocStatus.AI_VERIFIED, True, 88, None, None),
    "cv10": ("s10", DocType.RESUME_CV, DocStatus.AI_VERIFIED, True, 91, None, None),
    "cv11": ("s11", DocType.RESUME_CV, DocStatus.AI_VERIFIED, True, 82, None, None),
    "cv17": ("s17", DocType.RESUME_CV, DocStatus.AI_VERIFIED, True, 80, None, None),
    "cv20": ("s20", DocType.RESUME_CV, DocStatus.AI_VERIFIED, True, 94, None, None),
    "cv22": ("s22", DocType.RESUME_CV, DocStatus.AI_VERIFIED, True, 89, None, None),
    "lc2": ("s2", DocType.LANGUAGE_CERTIFICATE, DocStatus.AI_VERIFIED, True, 95, "C1", None),
    "lc9": ("s9", DocType.LANGUAGE_CERTIFICATE, DocStatus.AI_VERIFIED, True, 90, "B2", None),
    "lc20": ("s20", DocType.LANGUAGE_CERTIFICATE, DocStatus.AI_VERIFIED, True, 92, "B2", None),
    # Ko'rib chiqish navbati
    "cv3": ("s3", DocType.RESUME_CV, DocStatus.NEEDS_REVIEW, False, 58, None,
            "AI ishonchi past: CV'da tajriba bo'limi tushunarsiz tuzilgan."),
    "ec15": ("s15", DocType.ENGINEERING_CERTIFICATE, DocStatus.NEEDS_REVIEW, False, 81, None,
             "Sertifikatdagi ism profildagi ism bilan mos kelmadi (translit farqi bo'lishi mumkin)."),
    "cv5": ("s5", DocType.RESUME_CV, DocStatus.AI_VERIFIED, False, 88, None, None),
    "lc16": ("s16", DocType.LANGUAGE_CERTIFICATE, DocStatus.AI_VERIFIED, False, 92, "B2", None),
    "ec21": ("s21", DocType.ENGINEERING_CERTIFICATE, DocStatus.AI_VERIFIED, False, 86, None, None),
    "lc7": ("s7", DocType.LANGUAGE_CERTIFICATE, DocStatus.REJECTED, False, 22, "B2",
            "Hujjatda tahrirlash izlari aniqlandi: ball maydoni ustidan yozilgan."),
}

# Arizalar: key: (talaba, tur, holat, mas'ul (admin?), yuborilgan (kun oldin),
#                 muddat (+kun yoki None), qiziqish, javob/yopish sababi)
REQUESTS = {
    "R1": ("s13", RequestType.INTERNSHIP, RequestStatus.SUBMITTED, False, 2, None,
           "Avtomobil elektronikasi, ECU diagnostikasi", None),
    "R2": ("s23", RequestType.JOB, RequestStatus.SUBMITTED, False, 1, None,
           "Yo'l qurilishi, smeta hisob-kitoblari", None),
    "R3": ("s8", RequestType.INTERNSHIP, RequestStatus.SUBMITTED, False, 4, None,
           "Dasturlash bo'yicha birinchi yozgi amaliyot", None),
    "R4": ("s5", RequestType.INTERNSHIP, RequestStatus.IN_REVIEW, True, 6, 3,
           "Frontend (React) amaliyoti, masofaviy", None),
    "R5": ("s21", RequestType.JOB, RequestStatus.IN_REVIEW, True, 12, -2,
           "Yo'l va ko'prik qurilishi, Buxoro viloyati", None),
    "R6": ("s3", RequestType.TRAINEESHIP, RequestStatus.NEEDS_INFO, True, 9, 5,
           "Ma'lumotlar tahlili bo'yicha stajirovka",
           "Iltimos, yangilangan CV faylingizni yuklang va qaysi oylarda stajirovka o'tay "
           "olishingizni yozib qoldiring. Rahmat!"),
    "R7": ("s4", RequestType.JOB, RequestStatus.CLOSED, True, 58, None,
           "Backend dasturchi, Toshkent", "Talaba Kodsoy Dasturiy Yechimlar korxonasida ishga joylashdi"),
    "R8": ("s19", RequestType.JOB, RequestStatus.IN_REVIEW, True, 15, 1,
           "Mashinasozlik korxonasi, Samarqand", None),
    "R9": ("s20", RequestType.JOB, RequestStatus.ELIGIBLE_POOL, True, 20, None,
           "BIM modellashtirish, Samarqand", None),
}


# ── Yordamchilar ─────────────────────────────────────────────────────────────

created: Counter = Counter()


async def put(db, model, **values) -> bool:
    """Qator YO'Q bo'lsa yozadi. Har qanday noyoblik to'qnashuvi — o'tkazib yuborish."""
    stmt = (
        pg_insert(model).values(**values).on_conflict_do_nothing()
        .returning(model.__table__.c.id)
    )
    ok = (await db.execute(stmt)).first() is not None
    created[model.__tablename__] += ok
    return ok


def demo_token() -> str:
    """Demo havola tokeni — sirdan HOSIL qilinadi, ya'ni qayta ishga tushirishda
    xuddi shu URL chiqadi (bazada baribir faqat xeshi turadi)."""
    digest = hmac.new(
        settings.JWT_SECRET_KEY.encode(), b"ttpu-demo-employer-link:v1", hashlib.sha256
    ).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _pdf(lines: list[str], title: str) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, invariant=1)
    c.setTitle(title)
    w, h = A4
    c.setFont("Helvetica-Bold", 18)
    c.drawString(60, h - 80, title)
    c.setFont("Helvetica", 11)
    y = h - 115
    for line in lines:
        if line.startswith("#"):
            c.setFont("Helvetica-Bold", 12)
            y -= 8
            c.drawString(60, y, line[1:].strip())
            c.setFont("Helvetica", 11)
        else:
            c.drawString(60, y, line)
        y -= 17
    c.setFont("Helvetica-Oblique", 8)
    c.drawString(60, 40, "DEMO hujjat - lokal sinov uchun yaratilgan, haqiqiy emas.")
    c.showPage()
    c.save()
    return buf.getvalue()


def _sid(key: str) -> str:
    cohort = STUDENTS[key][4]
    return f"DM{cohort % 100:02d}{int(key[1:]):03d}"


def _score(job: tuple, st: tuple) -> tuple[float, str]:
    """AI saralash natijasiga o'xshash ball va izoh — profil va talablardan."""
    skills = {s[0] for s in st[11]}
    req, pref = job[7], job[8]
    got = [s for s in req if s in skills]
    missing = [s for s in req if s not in skills]
    plus = [s for s in pref if s in skills]
    gpa, min_gpa = st[5], job[5]
    score = 48 + 30 * len(got) / len(req) + 8 * len(plus) / max(len(pref), 1)
    score += ((gpa or 3.0) - 2.5) * 7 + (_h(job[1], st[0]) % 7 - 3)
    parts = [f"Majburiy ko'nikmalar: {len(got)}/{len(req)} mos ({', '.join(got) or '—'})."]
    if missing:
        parts.append(f"Yetishmaydi: {', '.join(missing)}.")
    if plus:
        parts.append(f"Afzal ko'nikmalardan bor: {', '.join(plus)}.")
    if gpa is None:
        parts.append("GPA ma'lumoti yo'q.")
    elif gpa >= min_gpa:
        parts.append(f"GPA {gpa:.2f} — talab ({min_gpa:.2f}) bajarilgan.")
    else:
        parts.append(f"GPA {gpa:.2f} talabdan ({min_gpa:.2f}) past.")
    parts.append(f"Ingliz tili {st[7]} (talab {job[6] or '—'}); yo'nalish vakansiyaga mos.")
    return round(max(40.0, min(97.0, score)), 2), " ".join(parts)


# ── To'ldirish ───────────────────────────────────────────────────────────────

async def fill(db) -> str:
    from app.core import storage
    from app.core.security import hash_password
    from app.services.consent_service import DEFAULT_ALLOWED_FIELDS, TEXT_VERSION
    from scripts.seed import _DEV_DEFAULT

    admin = (await db.execute(select(User).where(User.username == "admin"))).scalar_one_or_none()
    if admin is None:
        raise SystemExit("demo: 'admin' xodimi yo'q — avval `python -m scripts.seed`.")
    catalog = {
        (t, c): i for t, c, i in (
            await db.execute(select(CatalogItem.type, CatalogItem.code, CatalogItem.id))
        ).all()
    }
    prog = {k[1]: v for k, v in catalog.items() if k[0] is CatalogItemType.PROGRAM}
    region = {k[1]: v for k, v in catalog.items() if k[0] is CatalogItemType.REGION}
    if missing := {CS, AE, ME, CE} - prog.keys():
        raise SystemExit(f"demo: katalogda yo'nalish yo'q: {sorted(missing)}")
    prog_names = dict((await db.execute(
        select(CatalogItem.code, CatalogItem.name_uz)
        .where(CatalogItem.type == CatalogItemType.PROGRAM)
    )).all())

    # ── To'qnashuv tekshiruvi: demo ID haqiqiy reestr/talaba bilan USTMA-UST TUSHMASIN ──
    norm = func.upper(func.regexp_replace(StudentRegistryEntry.student_id_number, "[^A-Za-z0-9]+", "", "g"))
    if (await db.execute(select(func.count()).where(norm.op("~")("^DM[0-9]"))
                         .select_from(StudentRegistryEntry))).scalar_one():
        raise SystemExit("demo: reestrda DM bilan boshlanuvchi ID bor — prefiks to'qnashadi.")
    ours = {did("student", k) for k in STUDENTS}
    clash = (await db.execute(select(Student.id, Student.student_id_number).where(
        Student.student_id_number.in_([_sid(k) for k in STUDENTS])))).all()
    if [r for r in clash if r[0] not in ours]:
        raise SystemExit(f"demo: demo bo'lmagan talaba DM ID'ni egallagan: {clash}")
    names = [c[0].lower() for c in COMPANIES.values()]
    foreign_co = (await db.execute(select(Company.name).where(
        func.lower(Company.name).in_(names), Company.archived_at.is_(None),
        or_(Company.internal_notes.is_(None),
            ~Company.internal_notes.startswith(NOTE, autoescape=True))))).scalars().all()
    if foreign_co:
        raise SystemExit(f"demo: shu nomli haqiqiy korxona bor: {foreign_co}")

    pw_hash = hash_password(_DEV_DEFAULT)

    # ── Soha katalogi ──
    for i, (code, uz, ru, en) in enumerate(INDUSTRIES):
        await put(db, CatalogItem, id=did("industry", code), type=CatalogItemType.INDUSTRY,
                  code=code, name_uz=uz, name_ru=ru, name_en=en, sort_order=100 + i)
    industry = {code: did("industry", code) for code, *_ in INDUSTRIES}

    # ── Korxonalar ──
    for key, (name, legal, ind, reg, web, addr, pstat, mou, desc, contacts, inter) in COMPANIES.items():
        cid = did("company", key)
        t0 = at(80 + _h(key) % 40)
        await put(db, Company, id=cid, name=name, legal_name=legal, industry_id=industry[ind],
                  region_id=region[reg], website=web, address=addr, description=desc,
                  partnership_status=pstat,
                  mou_signed_on=(TODAY - timedelta(days=mou)) if mou else None,
                  internal_notes=f"{NOTE} Lokal demo korxona (scripts/demo_data.py).",
                  owner_id=admin.id, created_by=admin.id, created_at=t0, updated_at=t0)
        for n, (full, pos, phone, email) in enumerate(contacts):
            await put(db, CompanyContact, id=did("contact", key, n), company_id=cid, full_name=full,
                      position=pos, phone=phone, email=email, is_primary=n == 0,
                      created_at=t0, updated_at=t0)
        for n, (kind, days, summary, step, due, done) in enumerate(inter):
            when = ev_time(f"int{key}{n}", days)
            await put(db, CompanyInteraction, id=did("interaction", key, n), company_id=cid,
                      contact_id=did("contact", key, 0), kind=kind, occurred_at=when,
                      summary=summary, next_step=step,
                      next_step_due=(TODAY + timedelta(days=due)) if due is not None else None,
                      next_step_done_at=(when + timedelta(days=3)) if done else None,
                      created_by=admin.id, created_at=when, updated_at=when)

    # ── Vakansiyalar ──
    for key, j in JOBS.items():
        (co, title, pg, status, vis, min_gpa, min_lang, req, pref, mode, reg, head,
         deadline, made, intro, duties) = j
        t0 = ev_time(f"job{key}", made)
        reqs = "\n".join(f"- {s}" for s in req) + f"\n- GPA kamida {min_gpa:.1f}"
        await put(db, Job, id=did("job", key), created_by=admin.id, owner_id=admin.id,
                  company_name=COMPANIES[co][0], company_id=did("company", co), title=title,
                  target_program_id=prog[pg], min_gpa=min_gpa,
                  min_language_level=CEFRLevel(min_lang) if min_lang else None,
                  required_skills=req, preferred_skills=pref,
                  description=_DESC.format(intro=intro, duties=duties, reqs=reqs),
                  status=status, visibility=vis, headcount=head,
                  deadline=TODAY + timedelta(days=deadline), region_id=region[reg],
                  work_mode=mode, created_at=t0, updated_at=t0)

    # ── Talabalar ──
    reg_time: dict[str, datetime] = {}
    for idx, (key, st) in enumerate(STUDENTS.items(), start=1):
        (first, last, sex, pg, cohort, gpa, lang, en, ru, reg, mode, skills, bio, projects) = st
        uid, sid = did("user", key), did("student", key)
        reg_days = 26 + idx % 4 if cohort == academic.academic_year() else 62 + idx
        t0 = reg_time[key] = ev_time(f"reg{key}", reg_days)
        await put(db, User, id=uid, corporate_email=None, username=_sid(key).lower(),
                  password_hash=pw_hash, email_verified=True, telegram_id=None,
                  role=UserRole.STUDENT, language=UserLanguage(lang), is_active=True,
                  created_at=t0, updated_at=t0)
        staff_cv = f"cv{key[1:]}" in DOCS and DOCS[f"cv{key[1:]}"][3]
        employed = key in ("s4", "s11", "s12", "s17", "s7")
        await put(db, Student, id=sid, user_id=uid, student_id_number=_sid(key),
                  first_name=first, last_name=last, phone_number=f"+99899{idx:07d}",
                  birth_date=date(cohort - 18, 1 + idx % 12, 1 + (idx * 7) % 28),
                  gender=Gender.MALE if sex == "M" else Gender.FEMALE,
                  program_id=prog[pg], current_gpa=gpa,
                  graduation_year=academic.graduation_year(cohort), cohort_year=cohort,
                  language_level=CEFRLevel(en), bio=bio, region_id=region[reg], work_mode=mode,
                  available_from=None if employed else TODAY + timedelta(days=7 + idx % 30),
                  data_source=DataSource.STAFF_VERIFIED if staff_cv else DataSource.SELF_REPORTED,
                  verified_by=admin.id if staff_cv else None,
                  verified_at=t0 + timedelta(days=2) if staff_cv else None,
                  registry_matched_at=t0 + timedelta(minutes=40),
                  registry_entry_id=None, registry_verified_by=admin.id,
                  share_with_employers=key not in ("s14", "s24"),
                  created_at=t0, updated_at=t0)
        for name, level, ok in skills:
            await put(db, StudentSkill, id=did("skill", key, name), student_id=sid,
                      skill_name=name, proficiency_level=level, is_verified=ok,
                      source="STAFF" if ok else "SELF", created_at=t0)
        for n, (title, desc, sk) in enumerate(projects):
            await put(db, StudentProject, id=did("project", key, n), student_id=sid, title=title,
                      description=desc, skills=sk, created_at=t0, updated_at=t0)
        status, company, position, goal = SURVEY.get(
            key, (EmploymentStatus.SEEKING, None, None, "Mutaxassisligim bo'yicha ish yoki amaliyot")
        )
        await put(db, EmploymentSurvey, id=did("survey", key), student_id=sid, status=status,
                  company_name=company, position=position, seeking_goal=goal,
                  source=SurveySource.REGISTRATION, answers={},
                  idempotency_key=f"{sid}:reg", created_at=t0)

    # ── Hujjatlar (MinIO + qator) ──
    doc_time: dict[str, datetime] = {}
    for key, (skey, dtype, status, staff, conf, level, notes) in DOCS.items():
        doc_id, sid = did("doc", key), did("student", skey)
        st = STUDENTS[skey]
        name = f"{st[0]} {st[1]}"
        recent = not staff and status is not DocStatus.REJECTED
        t0 = ev_time(f"doc{key}", (1 + _h(key) % 5) if recent else (57 + _h(key) % 5))
        doc_time[key] = t0
        if (await db.get(StudentDocument, doc_id)) is not None:
            continue
        if dtype is DocType.RESUME_CV:
            fname, data = "cv.pdf", _pdf([
                f"Talaba ID: {_sid(skey)}", f"Yo'nalish: {prog_names[st[3]]}",
                f"Kurs: {academic.course_of(st[4])}" + (f"   GPA: {st[5]:.2f}" if st[5] else ""),
                f"Telefon: +99899{int(skey[1:]):07d}",
                "#Ko'nikmalar", ", ".join(s[0] for s in st[11]),
                "#Tillar", f"Ingliz tili: {st[7]}" + (f";  Rus tili: {st[8]}" if st[8] else ""),
                "#Loyihalar", *([p[0] for p in st[13]] or ["-"]),
                "#Men haqimda", st[12][:95],
            ], name)
            extracted = {"summary": st[12], "skills": [s[0] for s in st[11]],
                         "_criteria": {"ats_score": conf, "person_match": None,
                                       "authenticity": {"tampered": False, "reason": None},
                                       "confidence": conf}}
        else:
            lang_cert = dtype is DocType.LANGUAGE_CERTIFICATE
            title = "Ingliz tili sertifikati" if lang_cert else "AutoCAD kursi sertifikati"
            issued = (TODAY - timedelta(days=120 + _h(key) % 200)).isoformat()
            holder = f"{st[0][:1]}. Karimberdiev" if key == "ec15" else name
            fname, data = "sertifikat.pdf", _pdf([
                f"Egasi: {holder}",
                f"Daraja: {level} (CEFR)" if lang_cert else "Kurs hajmi: 72 soat",
                f"Berilgan sana: {issued}",
                "Beruvchi: Demo Tillar Markazi" if lang_cert else "Beruvchi: Demo Muhandislik Markazi",
            ], title)
            extracted = {"certificate_type": title, "extracted_name": holder, "issue_date": issued,
                         "organization": "Demo Tillar Markazi" if lang_cert else "Demo Muhandislik Markazi",
                         **({"language_code": "en", "cefr_level": level, "score_or_grade": level}
                            if lang_cert else {}),
                         "_criteria": {"ats_score": None, "person_match": key != "ec15",
                                       "authenticity": {"tampered": key == "lc7",
                                                        "reason": notes if key == "lc7" else None},
                                       "confidence": conf}}
        digest = hashlib.sha256(data).hexdigest()
        path = storage.put_document(f"{sid}/{dtype.value}/{digest[:16]}_{fname}", data,
                                    "application/pdf")
        reviewed = t0 + timedelta(days=1) if staff else None
        await put(db, StudentDocument, id=doc_id, student_id=sid, doc_type=dtype, file_path=path,
                  file_hash=digest, content_type="application/pdf", ai_confidence_score=conf,
                  ai_extracted_data=extracted, ai_anomaly_detected=key == "lc7", status=status,
                  review_notes=notes, verified_by=admin.id if staff else None,
                  reviewed_at=reviewed,
                  source_verified_at=reviewed if key == "lc2" else None,
                  source_verified_by=admin.id if key == "lc2" else None,
                  source_reference="Beruvchi markaz reyestrida tekshirildi (demo)" if key == "lc2" else None,
                  created_at=t0, updated_at=reviewed or t0)
    # Tasdiqlangan til darajasi — sertifikatdan (xodim tasdiqlagan bo'lsa).
    for key, st in STUDENTS.items():
        cert = next((k for k, d in DOCS.items()
                     if d[0] == key and d[1] is DocType.LANGUAGE_CERTIFICATE and d[3]), None)
        for code, level in (("en", st[7]), ("ru", st[8])):
            if level:
                await put(db, StudentLanguage, id=did("lang", key, code), student_id=did("student", key),
                          language_code=code, level=CEFRLevel(level),
                          is_verified=bool(cert and code == "en"),
                          source_document_id=did("doc", cert) if cert and code == "en" else None,
                          created_at=reg_time[key], updated_at=reg_time[key])
    shareable = {
        skey: [str(did("doc", k)) for k, d in DOCS.items() if d[0] == skey and d[3]]
        for skey in STUDENTS
    }

    # ── Ro'yxatlar ──
    for key, (co, job, title, status, made, shared, note) in LISTS.items():
        t0 = ev_time(f"list{key}", made)
        await put(db, CandidateList, id=did("list", key), company_id=did("company", co),
                  job_id=did("job", job), title=title, status=status, owner_id=admin.id,
                  created_by=admin.id,
                  shared_at=ev_time(f"list{key}s", shared) if shared else None,
                  internal_notes=f"{NOTE} {note}", created_at=t0, updated_at=t0)
        if shared:
            await put(db, StatusEvent, id=did("ev", "list", key), entity_type="candidate_list",
                      entity_id=did("list", key), old_status=ListStatus.READY.value,
                      new_status=ListStatus.SHARED.value, source="web", actor_id=admin.id,
                      actor_email=admin.corporate_email,
                      meta={"shared": sum(1 for c in CANDIDACIES.values()
                                          if c[4].get("list") == key and any(p[0] == SHA for p in c[3])),
                            "blocked": 0},
                      created_at=ev_time(f"list{key}s", shared))

    # ── Nomzodliklar + holat hodisalari ──
    for key, (jkey, skey, sl, path, extra) in CANDIDACIES.items():
        job, st = JOBS[jkey], STUDENTS[skey]
        app_id, sid, uid = did("app", key), did("student", skey), did("user", skey)
        score, reasoning = _score(job, st)
        t_sl = ev_time(f"sl{jkey}", sl)
        times = {stage: ev_time(f"{key}{stage}", d) for stage, d in path}
        if SHA in times and extra.get("list"):
            times[SHA] = ev_time(f"list{extra['list']}s", LISTS[extra["list"]][5])
        final = path[-1][0] if path else "INTERNAL"
        last = times.get(final, t_sl)
        outcome = {}
        if final in (ITV, OFF, STA, REJ):
            outcome = {"outcome_source": extra.get("source", "STAFF"),
                       "outcome_recorded_by": admin.id, "outcome_recorded_at": last}
        offer = extra.get("offer")
        await put(db, Application, id=app_id, job_id=did("job", jkey), student_id=sid,
                  match_score=score, ai_reasoning=reasoning, ai_shortlisted_at=t_sl,
                  candidacy_status=CandidacyStatus(final),
                  status_reason=extra.get("reason") if final in (DEC, REJ) else None,
                  invited_at=times.get(INV), shared_at=times.get(SHA),
                  started_on=times[STA].astimezone(TZ).date() if STA in times else None,
                  started_company_id=did("company", job[0]) if STA in times else None,
                  started_position=job[1] if STA in times else None,
                  outcome_reason_code=extra.get("code"),
                  offer_details={"position": offer[0], "salary": offer[1],
                                 "start_date": (TODAY + timedelta(days=offer[2])).isoformat()}
                  if offer else None,
                  created_at=t_sl, updated_at=last, **outcome)
        prev = "INTERNAL"
        for stage, _d in path:
            student_act = stage in (CON, DEC)
            meta = {}
            if stage == INV and extra.get("list"):
                meta = {"candidate_list_id": str(did("list", extra["list"]))}
            elif stage == SHA:
                meta = {"consent_id": str(did("consent", key)),
                        **({"candidate_list_id": str(did("list", extra["list"]))}
                           if extra.get("list") else {})}
            elif stage in (ITV, OFF, STA, REJ):
                meta = {"outcome_source": extra.get("source", "STAFF") if stage in (STA, REJ) else "STAFF",
                        "skipped_stage": False,
                        **({"reason_code": extra["code"]} if stage == REJ else {}),
                        **({"offer": {"position": offer[0], "salary": offer[1]}}
                           if stage == OFF and offer else {})}
            await put(db, StatusEvent, id=did("ev", key, stage), entity_type="application",
                      entity_id=app_id, old_status=prev, new_status=stage,
                      reason=extra.get("reason") if stage in (DEC, REJ) else None,
                      source=("bot" if _h(key) % 2 else "web") if student_act else "web",
                      actor_id=None if student_act else admin.id,
                      actor_email=None if student_act else admin.corporate_email,
                      meta=meta, created_at=times[stage])
            prev = stage
        if CON in times:
            await put(db, ConsentRecord, id=did("consent", key), student_id=sid,
                      company_id=did("company", job[0]), job_id=did("job", jkey),
                      allowed_fields=list(DEFAULT_ALLOWED_FIELDS),
                      allowed_document_ids=shareable[skey], text_version=TEXT_VERSION,
                      granted_at=times[CON], channel="bot" if _h(key) % 2 else "web",
                      created_at=times[CON], updated_at=times[CON])
        if extra.get("list"):
            lkey = extra["list"]
            added = ev_time(f"list{lkey}", LISTS[lkey][4]) + timedelta(minutes=5)
            await put(db, CandidateListMember, id=did("member", key),
                      candidate_list_id=did("list", lkey), student_id=sid, candidacy_id=app_id,
                      added_by=admin.id, created_at=added, updated_at=added)
        if STA in times:
            await put(db, EmploymentSurvey, id=did("placement", key), student_id=sid,
                      status=EmploymentStatus.EMPLOYED, company_name=COMPANIES[job[0]][0],
                      position=job[1], answers={},
                      # Qaror JZ: faqat xodim qaydi "markaz tasdiqlagan" (PLACEMENT).
                      source=(SurveySource.PLACEMENT if extra.get("source", "STAFF") == "STAFF"
                              else SurveySource.SURVEY),
                      idempotency_key=f"placement:{app_id}", recorded_by=admin.id,
                      created_at=times[STA])
        # O'tgan suhbatlar — natijasi bilan.
        if ITV in times and final != ITV:
            iv_at = times[ITV] + timedelta(days=2)
            await put(db, Interview, id=did("iv", key), application_id=app_id,
                      scheduled_at=iv_at, format="ONSITE", location=COMPANIES[job[0]][5],
                      status="DONE",
                      result_note="Amaliy topshiriqda qiynaldi." if final == REJ
                      else "Texnik suhbat muvaffaqiyatli o'tdi, keyingi bosqichga tavsiya etildi.",
                      reminded_at=iv_at - timedelta(hours=20), created_by=admin.id,
                      created_at=times[ITV], updated_at=iv_at)

    # ── Rejalashtirilgan suhbatlar (ish joyi bloki) ──
    upcoming = {
        "f": (NOW.astimezone(TZ).replace(hour=11, minute=0, second=0, microsecond=0)
              + timedelta(days=2), "ONLINE", "Onlayn — havolani korxona yuboradi"),
        # O'tib ketgan, natijasi yozilmagan — "RECORD_INTERVIEW" qadami.
        "g": (NOW - timedelta(hours=3), "ONSITE", COMPANIES["raqam"][5]),
        "h": (NOW.astimezone(TZ).replace(hour=10, minute=0, second=0, microsecond=0)
              + timedelta(days=4), "ONSITE", COMPANIES["afrosiyob"][5]),
    }
    for key, (when, fmt, loc) in upcoming.items():
        made = ev_time(f"{key}{ITV}", CANDIDACIES[key][3][-1][1]) + timedelta(hours=1)
        # `reminded_at` — eslatma beat tikida chiqmasin (talaba + xodim pochtasi).
        await put(db, Interview, id=did("iv", key), application_id=did("app", key),
                  scheduled_at=when.astimezone(UTC), format=fmt, location=loc,
                  notes="Talaba portfolio va CV'ni olib kelsin.", status="SCHEDULED",
                  reminded_at=NOW, created_by=admin.id, created_at=made, updated_at=made)

    # ── Korxona havolasi (L2) + jurnal ──
    raw = demo_token()
    link_id = did("link", "L2")
    t_link = ev_time("link", 2)
    await put(db, EmployerAccessLink, id=link_id, candidate_list_id=did("list", "L2"),
              token_hash=hashlib.sha256(raw.encode()).hexdigest(), token_prefix=raw[:12],
              expires_at=t_link + timedelta(days=30), created_by=admin.id,
              created_at=t_link, updated_at=t_link)
    ua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/128.0 Safari/537.36")
    logs = [
        (AccessAction.VIEW, "candidate_list", did("list", "L2"), t_link + timedelta(hours=1)),
        (AccessAction.VIEW, "candidate_list", did("list", "L2"), t_link + timedelta(hours=1, minutes=20)),
        (AccessAction.DOWNLOAD, "document", did("doc", "cv1"), t_link + timedelta(hours=1, minutes=22)),
        (AccessAction.INTEREST, "student", did("student", "s1"), t_link + timedelta(hours=1, minutes=25)),
        (AccessAction.VIEW, "candidate_list", did("list", "L2"), t_link + timedelta(days=1, hours=5)),
    ]
    for n, (action, ttype, tid, when) in enumerate(logs):
        await put(db, EmployerAccessLog, id=did("alog", n), access_link_id=link_id, action=action,
                  target_type=ttype, target_id=str(tid), ip="203.0.113.24", user_agent=ua,
                  outcome="ok", created_at=when)

    # ── Korxona fikri ──
    d1, d2 = TODAY + timedelta(days=4), TODAY + timedelta(days=5)
    await put(db, EmployerFeedback, id=did("fb", "j"), application_id=did("app", "j"),
              access_link_id=link_id, decision="INTERESTED",
              comment="Nomzod bizga ma'qul. Texnik suhbat o'tkazmoqchimiz.",
              proposed_times=f"{d1:%d.%m} 14:00 yoki {d2:%d.%m} 10:00",
              created_at=ev_time("fbj", 1))
    t_fb = ev_time(f"u{REJ}", 38) - timedelta(hours=3)
    await put(db, EmployerFeedback, id=did("fb", "u"), application_id=did("app", "u"),
              access_link_id=None, decision="REJECTED", reason_code="SKILLS_GAP",
              comment="Texnik topshiriqda asinxron dasturlash bo'yicha bilim yetarli emas.",
              handled_at=t_fb + timedelta(hours=2), handled_by=admin.id, created_at=t_fb)

    # ── Kuzatuv: javob bermagan talaba xodimga o'tgan ──
    # `escalated_at` to'la — beat eskalatsiya xatini YUBORMAYDI; `flagged` — savol ham.
    await put(db, FollowUpTask, id=did("followup", "k"), candidacy_id=did("app", "k"),
              stage=FollowUpStage.CONTACT, attempt=3, next_send_at=None,
              question_sent_at=ev_time("fuk", 20), flagged_for_staff=True,
              assigned_to=admin.id, due_at=NOW + timedelta(days=1),
              flag_reason="CONTACT: 3 marta so'raldi, javob kelmadi", escalated_at=NOW,
              created_at=ev_time(f"k{SHA}", 28), updated_at=ev_time("fuk", 20))

    # ── Bandlik arizalari ──
    for key, (skey, rtype, status, assigned, sub, due, interests, text) in REQUESTS.items():
        rid, st = did("req", key), STUDENTS[skey]
        t_sub = ev_time(f"req{key}", sub)
        due_at = NOW + timedelta(days=due) if due is not None else None
        closed = status is RequestStatus.CLOSED
        t_close = ev_time(f"req{key}c", 21) if closed else None
        await put(db, EmploymentRequest, id=rid, student_id=did("student", skey), type=rtype,
                  status=status, interests=interests, preferred_region_id=region[st[9]],
                  work_mode=st[10], available_from=TODAY + timedelta(days=14),
                  note="Iltimos, imkon bo'lsa o'qish jadvalimga mos variant taklif qiling.",
                  draft_data={"source": "registration"},
                  assigned_to=admin.id if assigned else None, created_by=did("user", skey),
                  submitted_at=t_sub, due_at=due_at, closed_at=t_close,
                  # Muddati o'tgan ariza: eslatma "yuborilgan" — beat xodimga xat yozmasin.
                  reminded_at=due_at + timedelta(minutes=10) if due_at and due_at < NOW else None,
                  closure_reason=text if closed else None,
                  staff_reply=text if status is RequestStatus.NEEDS_INFO else None,
                  internal_notes="Talaba bilan telefon orqali gaplashildi." if assigned else None,
                  created_at=t_sub, updated_at=t_close or t_sub)
        chain = [("DRAFT", RequestStatus.SUBMITTED.value, t_sub, "bot", None)]
        if status is not RequestStatus.SUBMITTED:
            t_rev = t_sub + timedelta(days=1)
            chain.append((RequestStatus.SUBMITTED.value, RequestStatus.IN_REVIEW.value, t_rev, "web", None))
            if status is not RequestStatus.IN_REVIEW:
                chain.append((RequestStatus.IN_REVIEW.value, status.value,
                              t_close or t_rev + timedelta(days=1), "web", text if closed else None))
        for n, (old, new, when, src, reason) in enumerate(chain):
            staff = src == "web"
            await put(db, StatusEvent, id=did("ev", "req", key, n), entity_type="employment_request",
                      entity_id=rid, old_status=old, new_status=new, reason=reason, source=src,
                      actor_id=admin.id if staff else did("user", skey),
                      actor_email=admin.corporate_email if staff else None, meta={},
                      created_at=when)

    # ── Ilova ichidagi bildirishnomalar (PLATFORM — tashqariga chiqmaydi) ──
    iv_f = upcoming["f"]
    inbox = [
        ("doc", "notify.doc_verified", {"doc_type": "@doctype.RESUME_CV"},
         doc_time["cv1"] + timedelta(days=1), True),
        ("consent", "notify.consent_requested",
         {"company": COMPANIES["kodsoy"][0], "job": JOBS["J1"][1], "scope": "job"},
         ev_time(f"f{INV}", 50), True),
        ("shared", "notify.shared_with_employer", {"company": COMPANIES["kodsoy"][0]},
         ev_time(f"f{SHA}", 47), True),
        ("interview", "notify.interview_scheduled",
         {"company": COMPANIES["kodsoy"][0], "when": iv_f[0].strftime("%d.%m.%Y %H:%M"),
          "where": iv_f[2]}, ev_time(f"f{ITV}", 9) + timedelta(hours=1), False),
        ("staff", "notify.staff_message",
         {"text": "Assalomu alaykum! Suhbatdan oldin karyera markaziga kelib, qisqa "
                  "tayyorgarlik mashg'ulotida qatnashishingiz mumkin. Hurmat bilan, "
                  "Karyera markazi."}, ev_time("staffmsg", 1), False),
    ]
    for key, tpl, payload, when, read in inbox:
        await put(db, NotificationOutbox, id=did("notif", key), channel=NotificationChannel.PLATFORM,
                  recipient_user_id=did("user", "s1"), template_key=tpl, payload=payload,
                  language=UserLanguage.UZ, buttons=[], dedup_key=f"demo:s1:{key}",
                  status=OutboxStatus.SKIPPED, attempts=0,
                  last_error="kanal yuborilmaydi (ilovada ko'rinadi): PLATFORM",
                  read_at=when + timedelta(hours=2) if read else None,
                  created_at=when, updated_at=when)

    return f"{settings.PUBLIC_BASE_URL.rstrip('/')}{settings.API_V1_PREFIX}/employer/{raw}"


# ── Tozalash ─────────────────────────────────────────────────────────────────

async def purge(db) -> Counter:
    from app.core import storage

    removed: Counter = Counter()

    async def ids(stmt) -> list:
        return list((await db.execute(stmt)).scalars())

    rows = (await db.execute(
        select(Student.id, Student.user_id)
        .join(User, User.id == Student.user_id)
        .where(Student.student_id_number.op("~")(ID_RE),
               User.username == func.lower(Student.student_id_number),
               User.role == UserRole.STUDENT,
               Student.registry_entry_id.is_(None))
    )).all()
    student_ids, user_ids = [r[0] for r in rows], [r[1] for r in rows]
    company_ids = await ids(select(Company.id).where(
        Company.internal_notes.startswith(NOTE, autoescape=True)))
    job_ids = await ids(select(Job.id).where(Job.company_id.in_(company_ids)))
    list_ids = await ids(select(CandidateList.id).where(CandidateList.company_id.in_(company_ids)))

    # Demo bo'lmagan talaba demo vakansiya/ro'yxat/korxonaga bog'langan bo'lsa —
    # bu qatorlar HAQIQIY: o'chirmaymiz, to'xtaymiz.
    not_demo = Student.id.not_in(student_ids) if student_ids else true()
    foreign = 0
    for model, cond in (
        (Application, or_(Application.job_id.in_(job_ids),
                          Application.started_company_id.in_(company_ids))),
        (CandidateListMember, CandidateListMember.candidate_list_id.in_(list_ids)),
        (ConsentRecord, or_(ConsentRecord.company_id.in_(company_ids),
                            ConsentRecord.job_id.in_(job_ids))),
    ):
        foreign += (await db.execute(
            select(func.count()).select_from(model)
            .join(Student, Student.id == model.student_id).where(cond, not_demo)
        )).scalar_one()
    if foreign:
        raise SystemExit(
            f"purge: {foreign} ta demo BO'LMAGAN talaba qatori demo korxona/vakansiyaga "
            "bog'langan — hech narsa o'chirilmadi. Ularni avval qo'lda ajrating."
        )

    app_ids = await ids(select(Application.id).where(
        or_(Application.student_id.in_(student_ids), Application.job_id.in_(job_ids))))
    link_ids = await ids(select(EmployerAccessLink.id).where(
        EmployerAccessLink.candidate_list_id.in_(list_ids)))
    req_ids = await ids(select(EmploymentRequest.id).where(
        EmploymentRequest.student_id.in_(student_ids)))
    docs = (await db.execute(select(StudentDocument.id, StudentDocument.file_path).where(
        StudentDocument.student_id.in_(student_ids)))).all()
    iv_ids = await ids(select(Interview.id).where(Interview.application_id.in_(app_ids)))
    fb_ids = await ids(select(EmployerFeedback.id).where(
        or_(EmployerFeedback.application_id.in_(app_ids),
            EmployerFeedback.access_link_id.in_(link_ids))))
    fu_ids = await ids(select(FollowUpTask.id).where(FollowUpTask.candidacy_id.in_(app_ids)))
    all_ids = [*student_ids, *user_ids, *company_ids, *job_ids, *list_ids, *app_ids, *link_ids,
               *req_ids, *[d[0] for d in docs], *iv_ids, *fb_ids, *fu_ids]

    async def rm(model, *conds) -> None:
        res = await db.execute(
            delete(model).where(or_(*conds)).execution_options(synchronize_session=False)
        )
        removed[model.__tablename__] += res.rowcount or 0

    await rm(EmployerAccessLog, EmployerAccessLog.access_link_id.in_(link_ids))
    await rm(EmployerFeedback, EmployerFeedback.id.in_(fb_ids))
    await rm(Interview, Interview.id.in_(iv_ids))
    await rm(AssessmentOverride, AssessmentOverride.application_id.in_(app_ids))
    await rm(FollowUpTask, FollowUpTask.id.in_(fu_ids))
    await rm(CandidateListMember, CandidateListMember.candidate_list_id.in_(list_ids),
             CandidateListMember.student_id.in_(student_ids))
    await rm(EmployerAccessLink, EmployerAccessLink.id.in_(link_ids))
    await rm(StatusEvent, StatusEvent.entity_id.in_(all_ids), StatusEvent.actor_id.in_(user_ids))
    await rm(AuditLog, AuditLog.target_id.in_([str(x) for x in all_ids]),
             AuditLog.actor_id.in_(user_ids))
    out_conds = [NotificationOutbox.recipient_user_id.in_(user_ids)]
    if all_ids:
        # Xodimga ketgan demo xabarlari (masalan suhbat eslatmasi) — kalitda obyekt ID'si.
        out_conds.append(NotificationOutbox.dedup_key.like(any_(array([f"%{x}%" for x in all_ids]))))
    await rm(NotificationOutbox, *out_conds)
    await rm(ConsentRecord, ConsentRecord.student_id.in_(student_ids),
             ConsentRecord.company_id.in_(company_ids), ConsentRecord.job_id.in_(job_ids))
    await rm(AIScoreCache, AIScoreCache.job_id.in_(job_ids), AIScoreCache.student_id.in_(student_ids))
    await rm(Application, Application.id.in_(app_ids))
    await rm(CandidateList, CandidateList.id.in_(list_ids))
    await rm(EmploymentSurvey, EmploymentSurvey.student_id.in_(student_ids))
    await rm(EmploymentRequest, EmploymentRequest.id.in_(req_ids))

    # MinIO: demo talabalar papkasidagi BARCHA obyektlar (UI orqali yuklanganlari ham).
    prefixes = tuple(f"{s}/" for s in student_ids)
    keys = {storage.object_key(d[1]) for d in docs}
    if prefixes:
        keys |= {k for k in storage.iter_object_keys() if k.startswith(prefixes)}
    for k in keys:
        storage.remove_document(k)
    removed["minio_objects"] += len(keys)

    await rm(StudentDocument, StudentDocument.student_id.in_(student_ids))
    await rm(StudentSkill, StudentSkill.student_id.in_(student_ids))
    await rm(StudentLanguage, StudentLanguage.student_id.in_(student_ids))
    await rm(StudentProject, StudentProject.student_id.in_(student_ids))
    await rm(Job, Job.id.in_(job_ids))
    await rm(CompanyInteraction, CompanyInteraction.company_id.in_(company_ids))
    await rm(CompanyContact, CompanyContact.company_id.in_(company_ids))
    await rm(Company, Company.id.in_(company_ids))
    await rm(Student, Student.id.in_(student_ids))
    await rm(RegistrationDraft, RegistrationDraft.user_id.in_(user_ids))
    await rm(User, User.id.in_(user_ids))
    await rm(CatalogItem, and_(
        CatalogItem.type == CatalogItemType.INDUSTRY,
        CatalogItem.code.startswith(INDUSTRY_PREFIX, autoescape=True),
        ~exists().where(Company.industry_id == CatalogItem.id),
    ))
    return removed


async def main() -> None:
    parser = argparse.ArgumentParser(description="Lokal demo ma'lumot")
    parser.add_argument("--purge", action="store_true", help="barcha demo ma'lumotni o'chirish")
    args = parser.parse_args()
    if not settings.is_dev:
        raise SystemExit(f"demo_data faqat development'da (ENVIRONMENT={settings.ENVIRONMENT}).")

    from app.core.database import AsyncSessionLocal, engine

    engine.sync_engine.echo = False  # dev'da SQL echo yoqilgan — skript chiqishini ko'mib yuboradi

    async with AsyncSessionLocal() as db:
        if args.purge:
            removed = await purge(db)
            await db.commit()
            print(f"demo purge: {sum(removed.values())} ta o'chirildi")
            for table, n in sorted(removed.items()):
                if n:
                    print(f"  {table}: {n}")
            return
        url = await fill(db)
        await db.commit()

    print(f"demo: {sum(created.values())} ta yaratildi")
    for table, n in sorted(created.items()):
        if n:
            print(f"  {table}: {n}")
    print("  talaba login: DM23001, DM23002, DM22004 ... (parol = seed dev standarti)")
    print(f"  korxona havolasi (L2): {url}")


if __name__ == "__main__":
    asyncio.run(main())
