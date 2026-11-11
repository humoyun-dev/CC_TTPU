"""Ilova konfiguratsiyasi — barcha sozlamalar .env dan Pydantic Settings orqali."""
from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", case_sensitive=True, extra="ignore"
    )

    # Umumiy
    PROJECT_NAME: str = "TTPU Talabalar Bandligi Tizimi"
    ENVIRONMENT: Literal["development", "staging", "production"] = "development"
    DEBUG: bool = False  # batafsil log + SQL echo. production bilan birga RUXSAT ETILMAYDI
    API_V1_PREFIX: str = "/api/v1"
    # NoDecode: pydantic-settings JSON-dekod qilmasin — vergul bilan ajratilgan
    # qatorni quyidagi validator o'zi bo'ladi.
    BACKEND_CORS_ORIGINS: Annotated[list[str], NoDecode] = Field(default_factory=list)

    # Ma'lumotlar bazasi
    DATABASE_URL: str

    # Redis / Celery
    REDIS_URL: str = "redis://redis:6379/0"
    # Bot FSM holati ALOHIDA Redis DB'da. `REDIS_URL` (DB 0) da Celery brokeri,
    # natija backendi va `tok:`/`code:` bo'shliqlari yashaydi — FSM'ni o'sha
    # yerga qo'shish `FLUSHDB` yoki kalit to'qnashuvi paytida ikkalasini birga
    # yo'q qilardi. Aniq qiymat berilmasa `REDIS_URL` dan DB raqami almashtiriladi.
    BOT_FSM_REDIS_DB: int = 3
    BOT_FSM_REDIS_URL: str | None = None

    # JWT
    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    # Telegram
    TELEGRAM_BOT_TOKEN: str
    # Deep-link quriladigan bot username'i (@ siz). Bo'sh bo'lsa faqat token qaytadi.
    TELEGRAM_BOT_USERNAME: str = ""
    # Ommaviy vakansiyalar joylanadigan kanal: @username yoki -100... ID.
    # BO'SH = publish SOZLANMAGAN — endpoint 503 bilan RAD ETADI, jimgina
    # "muvaffaqiyatli" deb javob bermaydi.
    TELEGRAM_CHANNEL_ID: str = ""
    # Web'da olingan bir martalik bog'lash tokeni shuncha yashaydi
    TELEGRAM_LINK_TTL_SECONDS: int = 600
    # Bot ishga tushganda chat menyu tugmasini Mini App'ga (`PUBLIC_BASE_URL`) o'rnatadi.
    # Standart O'CHIQ: tugma DARHOL barcha foydalanuvchilarga ko'rinadi, shuning uchun
    # uni egasi ongli ravishda yoqadi. O'chiq bo'lsa tugmaga TEGILMAYDI (BotFather'da
    # qo'lda qo'yilgani bosib ketilmaydi). URL https bo'lishi shart — Telegram talabi.
    TELEGRAM_MINI_APP_MENU: bool = False
    # Bot jarayoni backend API'ga shu manzil orqali murojaat qiladi (compose: api xizmati)
    BACKEND_INTERNAL_URL: str = "http://api:8000"

    # Talaba self-registration faqat shu domendagi pochta bilan
    ALLOWED_EMAIL_DOMAIN: str = "turin.uz"

    # Reestrda topilmagan talaba SHU manzilga kelib tasdiqlaydi. Sozlama,
    # chunki xona ko'chadi — xabar matnini uch tilda qayta yozgandan ko'ra
    # bitta `.env` qatorini o'zgartirish arzon.
    REGISTRY_VERIFY_OFFICE: str = "Karyera markazi, 2-bino, 213-xona"

    # ── Parol autentifikatsiyasi ────────────────────────────────────────────
    PASSWORD_MIN_LENGTH: int = 8
    # Parolni brute-force qilishga qarshi. Qulf kaliti (identifikator + IP):
    # faqat identifikator bo'yicha qulflash begona odamga istalgan hisobni
    # cheksiz bloklash imkonini berardi.
    LOGIN_MAX_ATTEMPTS: int = 10
    LOGIN_LOCKOUT_SECONDS: int = 900

    # ── Xodim: ikki bosqichli kirish (2FA, TOTP — migratsiya 0025) ─────────
    # TRUE: xodim (officer/rahbar/texnik) parol + autentifikator kodi bilan
    # kiradi; 2FA yoqilmagan xodim kirgach AVVAL uni sozlaydi. Talabalarga
    # tegishli emas — ularning shaxsini Telegram tasdiqlaydi (0017).
    STAFF_2FA_REQUIRED: bool = True
    # Autentifikator ilovasida ko'rinadigan nom.
    TOTP_ISSUER: str = "TTPU Karyera markazi"
    # Parol bosqichidan keyingi oraliq token (kod kiritish/sozlash uchun).
    MFA_TOKEN_TTL_SECONDS: int = 600
    MFA_MAX_ATTEMPTS: int = 5

    # ── Rahbar tasdig'i (migratsiya 0025) ───────────────────────────────────
    # Vergul bilan: `REQUEST_CLOSURE` (ariza yopish), `LIST_SHARE` (ro'yxatni
    # korxonaga taqdim etish). Bo'sh — tasdiq talab qilinmaydi (amal darhol).
    APPROVALS_REQUIRED: str = "REQUEST_CLOSURE,LIST_SHARE"

    # Email tasdiqlash havolasi amal qilish muddati
    EMAIL_VERIFY_TTL_HOURS: int = 24

    # ── Botdagi 6 xonali pochta kodi (qarorlar B, O, P) ────────────────────
    # ATAYLAB LOGIN'DAN ALOHIDA: `LOGIN_MAX_ATTEMPTS` (10) ni qayta ishlatish
    # biri ikkinchisini jimgina o'zgartirardi — kodni qattiqlashtirsak parol
    # lockout'i ham qattiqlashardi.
    EMAIL_CODE_TTL_SECONDS: int = 600        # kod 10 daqiqa yashaydi
    EMAIL_CODE_MAX_ATTEMPTS: int = 5         # 10^6 makon uchun yetarli
    CODE_RESEND_COOLDOWN_SECONDS: int = 60   # pochtaga spam yuborilmasin
    # Parol o'rnatish/tiklash havolasi (qaror E). Qisqa: havola Telegram
    # chatida qolib ketadi.
    PASSWORD_SET_TTL_SECONDS: int = 900

    # Outbox drenaji qanchalik tez-tez ishlaydi (Celery beat).
    OUTBOX_DRAIN_SECONDS: int = 60

    # ── Korxona havolasi (reja §10) ──
    # Muddat KALTA: havola parolsiz kirish krediti, ya'ni uni ko'rgan har kim
    # nomzodlar ro'yxatini ochadi. Uzoq muddat "bir marta yuborib, abadiy
    # ochiq qoldirish" degani bo'lardi.
    EMPLOYER_LINK_TTL_DAYS: int = 14
    # Bir ro'yxat uchun bir vaqtda FAOL havolalar soni. Cheksiz bo'lsa
    # rotatsiyaning ma'nosi qolmaydi: eski havolalar ham ishlab turardi.
    EMPLOYER_LINK_MAX_ACTIVE: int = 3
    # Bitta havola bo'yicha so'rov cheklovi (qo'lga tushgan havolani
    # skreyp qilishga qarshi). Korxona ro'yxatni ochib, bir nechta
    # nomzodning hujjatini ko'radi — 60 so'rov/daqiqa haqiqiy ishga
    # xalaqit bermaydi, skreypni esa to'xtatadi.
    EMPLOYER_RATE_LIMIT: int = 60
    EMPLOYER_RATE_WINDOW_SECONDS: int = 60

    # ── Kuzatuv (reja §11) ──
    # Intervallar SOZLANADIGAN bo'lishi SHART (reja §11). 2/5/7 — rejaning
    # TAKLIFI, qat'iy talab emas ("repo spetsifikatsiyasiga ko'r-ko'rona
    # bog'lama"): birinchi savol taqdim etilgandan 2 kun keyin, javob
    # bo'lmasa 5 kun, keyin 7 kun. Biznes tasdiqlagach `.env` da o'zgaradi —
    # kod o'zgarmaydi.
    FOLLOWUP_INTERVALS_DAYS: str = "2,5,7"
    # Urinishlar tugagach nomzodlik xodimga vazifa bo'lib o'tadi.
    FOLLOWUP_STAFF_DUE_DAYS: int = 3
    # Beat har qancha vaqtda navbatni tekshiradi.
    FOLLOWUP_TICK_SECONDS: int = 3600
    # Embedding navbatini qanchalik tez-tez bo'shatish (migratsiya 0013).
    # 60 s — yangi profil bir daqiqada saralashga tushadi, AI xizmatiga
    # esa portlash bo'lmaydi (bir tikda 50 qator).
    EMBEDDING_TICK_SECONDS: int = 60

    # ── Majburiy amaliyot (qaror LO) ──
    # Soatni tizim hisoblaydi: talaba live location ulashadi, ofis nuqtasidan
    # radius ichidagi vaqt yoziladi. GRACE/SIGNAL_GAP haqiqiy telefonlarda
    # o'lchangach `.env` da aniqlanadi (live location qanchalik tez yangilanadi).
    PRACTICE_RADIUS_M: int = 150
    PRACTICE_GRACE_MIN: int = 5          # hududdan chiqqach qaytish uchun vaqt
    PRACTICE_SIGNAL_GAP_MIN: int = 15    # shuncha ping kelmasa sessiya yopiladi
    PRACTICE_MAX_ACCURACY_M: int = 100   # undan yomon aniqlikdagi ping hisobga olinmaydi
    PRACTICE_PING_RETENTION_DAYS: int = 30
    PRACTICE_SWEEP_SECONDS: int = 60
    # STIR qidiruvi — pullik KYB servis. "null" = har doim "topilmadi" (talaba
    # o'zi kiritadi); aks holda provayder klassining dotted path'i.
    PRACTICE_COMPANY_LOOKUP_PROVIDER: str = "null"
    PRACTICE_COMPANY_LOOKUP_API_KEY: str = ""
    PRACTICE_COMPANY_LOOKUP_TIMEOUT_S: int = 10
    PRACTICE_LOOKUP_DAILY_LIMIT: int = 5     # talaba boshiga pullik so'rov
    PRACTICE_LOOKUP_CACHE_DAYS: int = 90
    # Yuridik manzil geokodi — faqat "ofis uzoqda" belgisi uchun. "null" | "yandex".
    PRACTICE_GEOCODER_PROVIDER: str = "null"
    PRACTICE_GEOCODER_API_KEY: str = ""
    PRACTICE_FAR_FROM_LEGAL_KM: float = 3.0

    # ── Sig'im: ulanishlar havzasi ──────────────────────────────────────
    # SQLAlchemy standarti 5 + 10 overflow. Bu bitta jarayon uchun ham kam:
    # 15 ta bir vaqtdagi so'rovdan keyin qolganlari HAVZADA navbatga turadi
    # va foydalanuvchi buni "sayt sekin" deb ko'radi, garchi DB bo'sh bo'lsa
    # ham.
    #
    # UMUMIY ulanish = DB_POOL_SIZE + DB_MAX_OVERFLOW, har uvicorn ishchisiga.
    # PostgreSQL `max_connections` (standart 100) dan OSHMASLIGI kerak:
    #   ishchilar × (pool + overflow) + celery + beat + zaxira < max_connections
    # Standart qiymatlar 4 ishchi uchun hisoblangan: 4 × 15 = 60.
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 5
    # Havza bo'sh bo'lmasa qancha kutiladi. Cheksiz kutish YOMON: so'rov
    # osilib qoladi va mijoz uzilgandan keyin ham ish davom etadi.
    DB_POOL_TIMEOUT: int = 10
    # Ulanishni qayta ishlatish muddati. Oradagi proksi/NAT jim uzilgan
    # ulanishni bersa so'rov "server javob bermadi" bilan yiqilardi.
    DB_POOL_RECYCLE: int = 1800

    # Bloklovchi (sinxron) ishlar uchun THREAD havzasi. Starlette standarti —
    # 40 ta. Bu yerda uchta narsa shu havzani bo'lishadi:
    #   - hujjat yuklash (MinIO'ga yozish),
    #   - parol xeshlash (CPU),
    #   - SMTP xat yuborish (tarmoq, sekin bo'lishi mumkin).
    # Sekin SMTP server 40 ta slotni band qilsa, hujjat yuklash ham to'xtaydi
    # — ular bir-biriga aloqasiz bo'lsa ham. Shuning uchun zaxira kengroq.
    #
    # Cheksiz oshirish YARAMAYDI: parol xeshlash CPU ishi va ortiqcha thread
    # faqat kontekst almashtirishni ko'paytiradi.
    THREADPOOL_SIZE: int = 64

    # TASHLAB KETILGAN tranzaksiya qancha vaqt ushlab turishi mumkin (ms).
    #
    # SINOVDA SODIR BO'LDI: celery taski `SoftTimeLimitExceeded` bilan
    # o'ldirildi va uning tranzaksiyasi OCHIQ qoldi. `SELECT ... FOR
    # UPDATE` qulflari saqlanib qolgani uchun 42 DAQIQA davomida butun
    # tizim shu bitta qatorni kutdi — API, worker va migratsiya ham.
    #
    # PostgreSQL bunday sessiyani O'ZI uzadi. 60 s: eng uzun oddiy
    # tranzaksiyadan ancha katta, lekin "hamma kutib qoldi" holatidan
    # ancha kichik.
    DB_IDLE_TX_TIMEOUT_MS: int = 60_000

    @property
    def followup_intervals(self) -> list[int]:
        """`"2,5,7"` -> `[2, 5, 7]`. Buzuq qiymatda standartga QAYTADI.

        Jimgina bo'sh ro'yxatga tushib qolish xavfli: kuzatuv umuman
        yurmaydi va buni hech kim sezmaydi.
        """
        try:
            days = [int(x.strip()) for x in self.FOLLOWUP_INTERVALS_DAYS.split(",") if x.strip()]
        except ValueError:
            days = []
        return days or [2, 5, 7]

    @property
    def gemini_models(self) -> list[str]:
        return [m.strip() for m in self.GEMINI_MODELS.split(",") if m.strip()]

    @property
    def gemini_light_models(self) -> list[str]:
        return [m.strip() for m in self.GEMINI_LIGHT_MODELS.split(",") if m.strip()]

    @property
    def anthropic_sonnet_tasks(self) -> frozenset[str]:
        return frozenset(t.strip() for t in self.ANTHROPIC_SONNET_TASKS.split(",") if t.strip())
    # Tasdiqlash/bog'lash havolalari shu manzil asosida quriladi (frontend origin'i)
    PUBLIC_BASE_URL: str = "http://localhost:8080"

    # ── SMTP (tasdiqlash xatlari) ───────────────────────────────────────────
    # SMTP_HOST bo'sh bo'lsa xat YUBORILMAYDI. development'da havola logga yoziladi;
    # production'da esa ilova umuman ko'tarilmaydi (get_settings tekshiradi).
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = "TTPU Karyera markazi <no-reply@turin.uz>"
    SMTP_STARTTLS: bool = True

    # Fayl yuklash — Telegram bot yuklab olish limiti bilan bir xil (kanaldan qat'i nazar)
    MAX_UPLOAD_MB: int = 20

    # MinIO
    MINIO_ENDPOINT: str = "minio:9000"
    # Presigned URL'lar uchun tashqi (brauzerdan ko'rinadigan) manzil.
    # Bo'sh bo'lsa MINIO_ENDPOINT ishlatiladi. Dev: "localhost:9000".
    MINIO_PUBLIC_ENDPOINT: str = ""
    MINIO_ACCESS_KEY: str = "ttpu_minio"
    MINIO_SECRET_KEY: str = "ttpu_minio_secret"
    MINIO_BUCKET: str = "student-documents"
    MINIO_SECURE: bool = False
    # Brauzerga beriladigan (presigned) havola sxemasi. Bo'sh bo'lsa MINIO_SECURE.
    # Prod: ichki MinIO http (127.0.0.1), tashqi domen esa https — TLS universitet
    # shlyuzida tugaydi; bitta bayroq bilan havola `http://` bo'lib qolardi.
    MINIO_PUBLIC_SECURE: bool | None = None

    # AI qatlami
    AI_PROVIDER: Literal["gemini", "local"] = "gemini"

    GEMINI_API_KEY: str = ""
    # Model ZANJIRLARI (qaror LD). Vazifa o'z zanjirining birinchi modelidan
    # boshlaydi; 429 / 5xx / tarmoq xatosida keyingisiga o'tadi. Kvota har
    # model uchun ALOHIDA, ya'ni zanjir kunlik sig'imni ham ko'paytiradi.
    # Og'ir — hujjat tekshiruvi va saralash bahosi; lite'ga TUSHMAYDI:
    # hujjatda avto-tasdiq (DOC_VERIFY_AUTO_THRESHOLD) soxtalikni topishga bog'liq;
    # saralashda 3.5-flash-lite baholash to'plamida 2/6 (2.5-flash 4/6) — nomzodni
    # muntazam ortiqcha baholadi (2026-10-08, `scripts.ai_eval`).
    GEMINI_MODELS: str = "gemini-2.5-flash,gemini-3.5-flash,gemini-3.8-flash"
    # Yengil — chat, CV tahlili, CV o'qish: talaba xatoni o'zi tuzatadi, kichik model arzon.
    # Oxirgisi oddiy flash — ikkala lite kvotasi tugasa ham xizmat to'xtamasin.
    # (`gemini-2.5-flash-lite` 404 — yopilgan, qaror KP; 2026-10-08 da tekshirildi.)
    GEMINI_LIGHT_MODELS: str = "gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-3.7-flash"
    # Embedding'da zanjir YO'Q: boshqa model boshqa vektor fazosi — aralashtirib
    # bo'lmaydi (almashtirish = migratsiya + scripts/reembed.py).
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-001"

    # ── Claude (Anthropic) — Gemini'ning ZAXIRASI (qaror LI) ────────────────
    # Kalit bo'sh — zaxira o'chiq, hammasi hozirgidek faqat Gemini'da. Tartib:
    # Gemini zanjiri -> arzon model (Haiku) -> kuchli model (Sonnet, oxirgi chora).
    # Embedding'da zaxira yo'q: Anthropic'da embedding yo'q, vektor fazosi aralashmaydi.
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_CHEAP_MODEL: str = "claude-haiku-5-5"
    ANTHROPIC_STRONG_MODEL: str = "claude-sonnet-5-5"   # bo'sh — Sonnet ishlatilmaydi
    # Sonnet Haiku'dan 20 barobar qimmat: kunlik urinishlar chegarasi (0 — urinilmaydi).
    ANTHROPIC_SONNET_DAILY_LIMIT: int = 50
    # Haiku'ni chetlab to'g'ri Sonnet'ga boradigan vazifalar (vergul bilan). Faqat
    # `scripts.ai_eval --model` Haiku'ni sifatsiz ko'rsatgan vazifa yoziladi.
    ANTHROPIC_SONNET_TASKS: str = ""

    # Vazifaga qarab harorat (temperature)
    AI_VERIFY_TEMPERATURE: float = 0.0      # hujjat verifikatsiyasi — qat'iy faktlar
    AI_PARSE_TEMPERATURE: float = 0.2       # CV parsing
    AI_SHORTLIST_TEMPERATURE: float = 0.1   # aniq skoring
    AI_CHAT_TEMPERATURE: float = 0.6        # jonli muloqot
    AI_INTERVIEW_TEMPERATURE: float = 0.4   # mock interview
    AI_SKILLGAP_TEMPERATURE: float = 0.2    # bo'shliqlar tahlili

    # Chat kontekst oynasi — oxirgi N ta dialog jufti (user+model) yuboriladi
    CHAT_HISTORY_LIMIT: int = 8

    LOCAL_AI_BASE_URL: str = "http://localhost:8001/v1"
    LOCAL_AI_MODEL: str = "qwen2.5:14b-instruct"
    LOCAL_EMBEDDING_MODEL: str = "nomic-embed-text"

    # vector(N) ustun o'lchami bilan sinxron bo'lishi SHART
    EMBEDDING_DIM: int = 768

    # Hujjat verifikatsiyasi chegaralari
    DOC_VERIFY_AUTO_THRESHOLD: float = 90.0
    DOC_VERIFY_REVIEW_THRESHOLD: float = 70.0

    # Gibrid saralash og'irliklari (yig'indisi = 1.0)
    MATCH_W_GPA: float = 0.30
    MATCH_W_SKILLS: float = 0.30
    MATCH_W_SEMANTIC: float = 0.25
    MATCH_W_LANGUAGE: float = 0.15

    # pgvector prefiltr: LLM ball beriladigan nomzodlar = top_n * shu koeffitsient
    SHORTLIST_PREFILTER_MULTIPLIER: int = 3
    # Bir vaqtda ochiladigan score_candidate LLM chaqiruvlari
    SHORTLIST_LLM_CONCURRENCY: int = 5

    # ── AI byudjeti ─────────────────────────────────────────────────────
    # Kunlik chaqiruvlar chegarasi. AI uchun alohida server yo'q, ya'ni
    # bulutli xizmat va har chaqiruv pul. Kod xatosi yoki qaytarilib
    # turgan worker bir kechada oylik byudjetni yoqib yuborishi mumkin.
    #
    # Chegaradan oshganda tizim TO'XTAMAYDI, sifat pasayadi: embedding
    # navbatda qoladi, saralash qoidalar bo'yicha ishlaydi. Byudjet
    # tugaganda ishlamay qolgandan ko'ra sekinroq ishlagan yaxshi.
    #
    # 0 = cheksiz (development). Pilot uchun baho: 200 talaba + 20
    # vakansiya + haftasiga 2 marta saralash ~ kuniga 300-400 chaqiruv.
    AI_DAILY_CALL_LIMIT: int = 2000

    # ── Bilim bazasi (RAG, qaror LE) ────────────────────────────────────
    # Kosinus o'xshashligi shundan past bo'lak manba hisoblanmaydi.
    # Kalibrlash (2026-10-08, gemini-embedding-001, 768, qo'llanmaning 9 hujjati):
    # mos savollar 0.588–0.812 (eng pasti ruscha — tillararo), mos emaslari
    # 0.543–0.583 -> o'rtasi. Oraliq TOR: haqiqiy hujjatlar yuklangach qayta o'lchang.
    KNOWLEDGE_MIN_SIMILARITY: float = 0.585
    # Bitta hujjat bo'laklari chegarasi: bitta ulkan fayl kunlik embedding
    # kvotasini yemasin ("hujjat juda katta — bo'lib yuklang").
    KNOWLEDGE_MAX_CHUNKS: int = 400

    # Nomzodlar Dosyesi (PDF) QR-kodidagi verifikatsiya havolasi asosi
    DOSSIER_VERIFY_BASE_URL: str = "https://ttpu.uz/verify"

    # GPA shkalasi (TTPU uchun tasdiqlanishi kerak)
    GPA_SCALE_MAX: float = 4.0

    @field_validator("GEMINI_MODELS", "GEMINI_LIGHT_MODELS")
    @classmethod
    def _non_empty_chain(cls, v: str) -> str:
        # Bo'sh zanjir — har AI chaqiruvi jimgina yiqiladi; ishga tushishda to'xtatamiz.
        if not any(m.strip() for m in v.split(",")):
            raise ValueError("Gemini model zanjiri bo'sh bo'la olmaydi")
        return v

    @field_validator("ANTHROPIC_SONNET_TASKS")
    @classmethod
    def _known_tasks(cls, v: str) -> str:
        # Imlo xatosi jimgina e'tiborsiz qolsa, Haiku'ni chetlash umuman ishlamasdi.
        known = {"verify_document", "parse_resume", "score_candidate", "review_cv", "chat"}
        bad = {t.strip() for t in v.split(",") if t.strip()} - known
        if bad:
            raise ValueError(f"ANTHROPIC_SONNET_TASKS: noma'lum vazifa {sorted(bad)}; mumkin: {sorted(known)}")
        return v

    @field_validator("BACKEND_CORS_ORIGINS", mode="before")
    @classmethod
    def _split_cors(cls, v: str | list[str]) -> list[str]:
        items = [o.strip() for o in v.split(",")] if isinstance(v, str) else list(v)
        items = [o for o in items if o]
        # #24: allow_credentials=True bilan '*' — jiddiy xato (har Origin echo)
        if "*" in items:
            raise ValueError("BACKEND_CORS_ORIGINS '*' bo'la olmaydi — aniq domenlar ro'yxati")
        return items

    @property
    def bot_fsm_redis_url(self) -> str:
        """FSM uchun Redis URL — `REDIS_URL` bilan bir xil host, boshqa DB."""
        if self.BOT_FSM_REDIS_URL:
            return self.BOT_FSM_REDIS_URL
        from urllib.parse import urlsplit, urlunsplit

        parts = urlsplit(self.REDIS_URL)
        return urlunsplit(parts._replace(path=f"/{self.BOT_FSM_REDIS_DB}"))

    @property
    def approval_kinds(self) -> frozenset[str]:
        return frozenset(k.strip() for k in self.APPROVALS_REQUIRED.split(",") if k.strip())

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @property
    def is_dev(self) -> bool:
        return self.ENVIRONMENT == "development"


def _production_guard(s: Settings) -> None:
    """Prod'da xavfli sozlama bilan ishga TUSHMASLIK (jim ishlashdan ko'ra tez yiqilish)."""
    if not s.is_production:
        return
    if s.DEBUG:
        raise RuntimeError("ENVIRONMENT=production bilan DEBUG=true — ruxsat etilmaydi")
    if not s.SMTP_HOST:
        # SMTP'siz tasdiqlash havolasi hech kimga yetmaydi -> talaba ro'yxatdan
        # o'ta olmaydi. Jim ishlagandan ko'ra tez yiqilgan yaxshi.
        raise RuntimeError("ENVIRONMENT=production da SMTP_HOST majburiy")
    # `.env.example` dagi namunalar. Bot tokeni — MASTER kalit (u + istalgan
    # `X-Telegram-Id` = o'sha foydalanuvchi); namunadagi JWT kaliti bilan
    # istalgan token soxtalanadi; MinIO kalitlari bilan (nginx
    # `/student-documents/` ni ochadi) hujjatlar o'qiladi. Qiymat xabarga
    # YOZILMAYDI — faqat maydon nomi.
    weak = []
    if s.JWT_SECRET_KEY.startswith("change-me") or len(s.JWT_SECRET_KEY) < 32:
        weak.append("JWT_SECRET_KEY")
    if s.TELEGRAM_BOT_TOKEN.startswith("0000000000:"):
        weak.append("TELEGRAM_BOT_TOKEN")
    if s.MINIO_ACCESS_KEY == "ttpu_minio":
        weak.append("MINIO_ACCESS_KEY")
    if s.MINIO_SECRET_KEY == "ttpu_minio_secret":
        weak.append("MINIO_SECRET_KEY")
    if weak:
        raise RuntimeError(
            "ENVIRONMENT=production da namunadagi (.env.example) sir: "
            + ", ".join(weak) + " — haqiqiy qiymat bering"
        )


@lru_cache
def get_settings() -> Settings:
    s = Settings()  # type: ignore[call-arg]
    _production_guard(s)
    return s


settings = get_settings()
