"""PostgreSQL ENUM turlari — nomlari 0001 migratsiyadagi bilan bir xil.

Har bir a'zoning `.name` == `.value` (SQLAlchemy DB'ga qiymatni yozadi).
"""
from __future__ import annotations

import enum


class UserRole(str, enum.Enum):
    STUDENT = "STUDENT"
    PLACEMENT_OFFICER = "PLACEMENT_OFFICER"
    # Bo'lim rahbari — hisobotlar va xodim vazifalari. SUPER_ADMIN (texnik) ning
    # biznes vakolati ATAYLAB kengaytirilmagan: ruxsatlar app/core/permissions.py
    # da aniq sanab beriladi (reja §5).
    DEPARTMENT_HEAD = "DEPARTMENT_HEAD"
    SUPER_ADMIN = "SUPER_ADMIN"


class UserLanguage(str, enum.Enum):
    """Interfeys va bildirishnoma tili. Default = UZ."""

    UZ = "UZ"
    RU = "RU"
    EN = "EN"


class CEFRLevel(str, enum.Enum):
    """Yagona til darajasi shkalasi. IELTS/TOEFL/Duolingo → CEFR ga konvertatsiya
    qilinadi (parser bosqichida). Saralash formulasidagi w4 shu shkalada."""

    A1 = "A1"
    A2 = "A2"
    B1 = "B1"
    B2 = "B2"
    C1 = "C1"
    C2 = "C2"


# w4 normallashtirish uchun: A1=1 … C2=6  (0..1 ga bo'lish M3 da: rank/6)
CEFR_RANK: dict[CEFRLevel, int] = {lvl: i for i, lvl in enumerate(CEFRLevel, start=1)}


class DepartmentType(str, enum.Enum):
    AUTOMOTIVE_ENGINEERING = "AUTOMOTIVE_ENGINEERING"
    MECHANICAL_ENGINEERING = "MECHANICAL_ENGINEERING"
    CIVIL_ENGINEERING = "CIVIL_ENGINEERING"
    COMPUTER_ENGINEERING = "COMPUTER_ENGINEERING"


class DocType(str, enum.Enum):
    LANGUAGE_CERTIFICATE = "LANGUAGE_CERTIFICATE"
    ENGINEERING_CERTIFICATE = "ENGINEERING_CERTIFICATE"
    RESUME_CV = "RESUME_CV"
    # Ishlayotganini tasdiqlovchi hujjat (ma'lumotnoma, mehnat shartnomasi) —
    # ro'yxatdan o'tishda ixtiyoriy (0022). Korxonaga ULASHILMAYDI.
    EMPLOYMENT_PROOF = "EMPLOYMENT_PROOF"


class Gender(str, enum.Enum):
    MALE = "MALE"
    FEMALE = "FEMALE"


class DocStatus(str, enum.Enum):
    PENDING = "PENDING"
    AI_VERIFIED = "AI_VERIFIED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    REJECTED = "REJECTED"


class JobStatus(str, enum.Enum):
    """Vakansiyaning HAYOT TSIKLI. Ko'rinish (PUBLIC/PRIVATE) alohida maydon —
    `Visibility`. Referensda `closed` "yakunlangan"ni anglatadi, "yopiq"ni emas
    (reja §7)."""

    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    CLOSED = "CLOSED"      # yakunlandi (o'rinlar to'ldi yoki muddat tugadi)
    ARCHIVED = "ARCHIVED"


class Visibility(str, enum.Enum):
    """Kim ko'rishi mumkin. PRIVATE vakansiya ommaviy API, qidiruv, bot kanal
    posti va eksportlarda CHIQMAYDI (reja §7)."""

    PUBLIC = "PUBLIC"
    PRIVATE = "PRIVATE"


class AppStatus(str, enum.Enum):
    """ESKI nomzodlik statusi — 0005 migratsiyada `CandidacyStatus` bilan
    almashtirildi. Faqat downgrade yo'li uchun saqlanadi; yangi kod ishlatmaydi."""

    APPLIED = "APPLIED"
    SHORTLISTED = "SHORTLISTED"
    RECOMMENDED = "RECOMMENDED"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"


class CandidacyStatus(str, enum.Enum):
    """Bitta talabaning bitta vakansiya bo'yicha BIZNES holati (reja §8).

    AI bahosi bu yerga KIRMAYDI — u `match_score` / `ai_reasoning` /
    `ai_shortlisted_at` da turadi. AI xatosi nomzodning holatini o'zgartirmaydi.

    "Suhbat bo'ldi" (INTERVIEW), "ish taklifi berildi" (OFFERED) va "ish boshladi"
    (STARTED) — UCHTA BOSHQA natija (reja §3).
    """

    INTERNAL = "INTERNAL"        # ichki tayyorlash; talabaga hech narsa aytilmagan
    INVITED = "INVITED"          # talabaga taklif yuborildi
    CONSENTED = "CONSENTED"      # talaba rozilik berdi
    DECLINED = "DECLINED"        # talaba rad etdi
    SHARED = "SHARED"            # korxonaga TAQDIM ETILDI — kuzatuv shundan boshlanadi
    INTERVIEW = "INTERVIEW"
    OFFERED = "OFFERED"
    STARTED = "STARTED"          # faqat xodim qo'lda qayd etadi
    # Terminal holatlar — sabab majburiy
    REJECTED = "REJECTED"        # korxona rad etdi
    WITHDRAWN = "WITHDRAWN"      # talaba o'zi chiqdi
    CANCELLED = "CANCELLED"      # xodim/markaz bekor qildi


class RequestType(str, enum.Enum):
    """Bandlik arizasining turi (reja §6)."""

    JOB = "JOB"
    INTERNSHIP = "INTERNSHIP"      # amaliyot
    TRAINEESHIP = "TRAINEESHIP"    # stajirovka


class RequestStatus(str, enum.Enum):
    """Bandlik arizasining holati. Nomzodlik statuslaridan MUSTAQIL (reja §6)."""

    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    IN_REVIEW = "IN_REVIEW"
    NEEDS_INFO = "NEEDS_INFO"          # qayta yuborish mumkin
    ELIGIBLE_POOL = "ELIGIBLE_POOL"
    CLOSED = "CLOSED"                  # closure_reason MAJBURIY


class EmploymentStatus(str, enum.Enum):
    """So'rovnomadagi bandlik holati — MUAYYAN SANADAGI holat (reja §3)."""

    EMPLOYED = "EMPLOYED"
    SELF_EMPLOYED = "SELF_EMPLOYED"
    STUDYING = "STUDYING"
    SEEKING = "SEEKING"                # ish izlayapti
    NOT_SEEKING = "NOT_SEEKING"
    OTHER = "OTHER"


class SurveySource(str, enum.Enum):
    """So'rovnoma javobi qaydan keldi.

    `PLACEMENT` — markaz orqali tasdiqlangan joylashish natijasidan avtomatik
    yaratilgan snapshot. Hisobotlarda o'zi bildirgan bandlikdan AJRATILADI
    (reja §12).
    """

    REGISTRATION = "REGISTRATION"      # ro'yxatdan o'tish javoblaridan (qaror K)
    SURVEY = "SURVEY"                  # keyingi so'rovnoma sikli
    PLACEMENT = "PLACEMENT"            # STARTED nomzodlikdan avtomatik


class WorkMode(str, enum.Enum):
    ONSITE = "ONSITE"
    REMOTE = "REMOTE"
    HYBRID = "HYBRID"
    ANY = "ANY"


class DataSource(str, enum.Enum):
    """Profil ma'lumoti qanchalik ishonchli (qaror H/I).

    Profil maydonlari talabaning o'z gapi. Korxonaga faqat `STAFF_VERIFIED`
    ma'lumot ketadi (reja §10).

    Migratsiya 0016 dan keyin dekanat reestri BOR, lekin u SHU enumga
    tegmaydi: reestrda faqat ism, guruh va kurs bor — GPA, telefon, bio yo'q.
    Reestrda topilganni `REGISTRY` deb belgilasak, korxona talabaning o'zi
    yozgan GPA'ni ham tasdiqlangan deb ko'rardi. Moslik alohida ustunda:
    `students.registry_matched_at` (`registry_service`).
    """

    SELF_REPORTED = "SELF_REPORTED"
    STAFF_VERIFIED = "STAFF_VERIFIED"
    REGISTRY = "REGISTRY"              # to'liq HEMIS integratsiyasi bo'lsa


class CatalogItemType(str, enum.Enum):
    """`catalog_items` jadvalidagi yozuv turi.

    Yo'nalish/viloyat/soha ro'yxatlari enum emas — har yangi qiymat uchun
    migratsiya yozmaslik kerak (2026-09-18 qarori).
    """

    PROGRAM = "PROGRAM"        # yo'nalish / fakultet
    REGION = "REGION"          # viloyat
    INDUSTRY = "INDUSTRY"      # korxona sohasi
    SKILL = "SKILL"            # ko'nikma (migratsiya 0019) — `aliases` bilan


class PartnershipStatus(str, enum.Enum):
    """Korxona bilan hamkorlik holati."""

    PROSPECT = "PROSPECT"
    NEGOTIATING = "NEGOTIATING"
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    ENDED = "ENDED"


class SkillSource(str, enum.Enum):
    """Ko'nikma qayerdan kelgan (migratsiya 0019). Dalil darajasi shunga bog'liq."""

    SELF = "SELF"                  # talaba o'zi yozdi
    CV = "CV"                      # CV'dan AI ajratdi — talaba tuzatishi mumkin
    CERTIFICATE = "CERTIFICATE"    # tasdiqlangan sertifikatdan
    STAFF = "STAFF"                # xodim qo'shdi/tasdiqladi


class InteractionKind(str, enum.Enum):
    """Korxona bilan aloqa turi (reja 2-bosqich, migratsiya 0018)."""

    CALL = "CALL"
    MEETING = "MEETING"
    EMAIL = "EMAIL"
    MESSAGE = "MESSAGE"        # Telegram/SMS
    VISIT = "VISIT"            # korxonaga tashrif yoki ular markazga kelgan
    OTHER = "OTHER"


class ListStatus(str, enum.Enum):
    """Nomzodlar ro'yxatining holati.

    DIQQAT: `SHARED` — ro'yxat korxonaga taqdim etilgani. Shundan OLDIN talabaga
    "ma'lumotlaringiz yuborildi" xabari ketmaydi va kuzatuv boshlanmaydi
    (reja §3, §8 — referens bu yerda boshqacha qilgan).
    """

    DRAFT = "DRAFT"
    READY = "READY"
    SHARED = "SHARED"
    CLOSED = "CLOSED"


class NotificationChannel(str, enum.Enum):
    """Yetkazish kanali.

    `PLATFORM` — TASHQARIGA yuborilmaydigan kanal: uning yetkazilishi
    `GET /notifications` ro'yxatida ko'rinishning O'ZI (0011). Shu sababli
    `outbox_service.SENDABLE` ga kirmaydi va drenajda `SKIPPED` bo'ladi —
    bu XATO EMAS, "yuborish kerak emas" degani.

    Qaror S (spec §4.3) uni doiradan chiqargan edi, chunki o'quvchisi yo'q
    edi; 0011 o'quvchini qo'shdi va ikki talab kelishtirildi (reja §9).

    ZAXIRA KANAL SIFATIDA ISHLATILMASIN. 0011 dan keyin bunday qator
    jimgina tashlanmaydi (ro'yxatda ko'rinadi), lekin ITARISH (push) YO'Q:
    foydalanuvchi ilovani o'zi ochmaguncha xabarni KO'RMAYDI. Muddatli
    xabar (kuzatuv savoli, rozilik so'rovi) uchun TELEGRAM yoki EMAIL
    kerak.

    Telegram bog'lanmagan bo'lsa TELEGRAM kanali `SKIPPED` bo'lib ALOHIDA qayd
    etiladi — bu provayder xatosi emas, kanalning mavjud emasligi (reja §9).
    """

    PLATFORM = "PLATFORM"
    TELEGRAM = "TELEGRAM"
    EMAIL = "EMAIL"


class OutboxStatus(str, enum.Enum):
    PENDING = "PENDING"
    SENT = "SENT"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"        # kanal mavjud emas (masalan Telegram bog'lanmagan)


class FollowUpStage(str, enum.Enum):
    """Kuzatuv savollari ketma-ketligi. `SHARED` hodisasidan boshlanadi (reja §11)."""

    CONTACT = "CONTACT"        # korxona aloqaga chiqdimi?
    INTERVIEW = "INTERVIEW"    # suhbat bo'ldimi?
    OFFER = "OFFER"            # ish taklifi berildimi?
    START = "START"            # ishni boshladingizmi?
    DONE = "DONE"


class AccessAction(str, enum.Enum):
    """Korxona havolasi orqali qilingan amal (reja §10).

    Bu hodisalar havola OCHILGANINI bildiradi — aniq HR shaxsining ko'rganini
    TASDIQLAMAYDI.
    """

    VIEW = "VIEW"
    DOWNLOAD = "DOWNLOAD"
    INTEREST = "INTEREST"


# PG turi nomi -> Python enum (migratsiya va modellar shu jadval bo'yicha mos)
PG_ENUM_NAMES: dict[str, type[enum.Enum]] = {
    "user_role": UserRole,
    "user_language": UserLanguage,
    "department_type": DepartmentType,
    "cefr_level": CEFRLevel,
    "doc_type_enum": DocType,
    "doc_status_enum": DocStatus,
    "job_status_enum": JobStatus,
    "app_status_enum": AppStatus,
    # 0005 — bandlik CRM
    "visibility_enum": Visibility,
    "candidacy_status_enum": CandidacyStatus,
    "request_type_enum": RequestType,
    "request_status_enum": RequestStatus,
    "employment_status_enum": EmploymentStatus,
    "survey_source_enum": SurveySource,
    "work_mode_enum": WorkMode,
    "data_source_enum": DataSource,
    "catalog_item_type": CatalogItemType,
    "partnership_status_enum": PartnershipStatus,
    "list_status_enum": ListStatus,
    "notification_channel_enum": NotificationChannel,
    "outbox_status_enum": OutboxStatus,
    "followup_stage_enum": FollowUpStage,
    "access_action_enum": AccessAction,
}


class ApprovalKind(str, enum.Enum):
    """Rahbar tasdig'ini talab qiladigan amal (migratsiya 0025, VARCHAR + CHECK)."""

    REQUEST_CLOSURE = "REQUEST_CLOSURE"   # bandlik arizasini yopish
    LIST_SHARE = "LIST_SHARE"             # nomzodlar ro'yxatini korxonaga taqdim etish


class ApprovalStatus(str, enum.Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"               # so'rovchi o'zi qaytarib oldi
