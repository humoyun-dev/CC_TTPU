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
    DEBUG: bool = False  # True bo'lganda OTP statik test kodiga tushadi (pastga qarang)
    API_V1_PREFIX: str = "/api/v1"
    # NoDecode: pydantic-settings JSON-dekod qilmasin — vergul bilan ajratilgan
    # qatorni quyidagi validator o'zi bo'ladi.
    BACKEND_CORS_ORIGINS: Annotated[list[str], NoDecode] = Field(default_factory=list)

    # Ma'lumotlar bazasi
    DATABASE_URL: str

    # Redis / Celery
    REDIS_URL: str = "redis://redis:6379/0"

    # JWT
    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    # Telegram
    TELEGRAM_BOT_TOKEN: str
    TELEGRAM_OTP_TTL_SECONDS: int = 300
    # Bot jarayoni backend API'ga shu manzil orqali murojaat qiladi (compose: api xizmati)
    BACKEND_INTERNAL_URL: str = "http://api:8000"

    # OTP — DEBUG=True *va* ENVIRONMENT=development bo'lganda generatsiya o'rniga
    # shu kod ishlatiladi (staging/prod'da hech qachon)
    OTP_DEV_STATIC_CODE: str = "111111"
    OTP_MAX_ATTEMPTS: int = 5          # noto'g'ri kod urinishlari -> kod bekor
    OTP_REQUEST_COOLDOWN_SECONDS: int = 30  # bir identifikator uchun so'rovlar orasidagi minimal vaqt
    # @turin.uz bo'lmagan foydalanuvchi OTP tasdiqlagach avtomatik profil ochiladimi
    ALLOWED_EMAIL_DOMAIN: str = "turin.uz"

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

    # AI qatlami
    AI_PROVIDER: Literal["gemini", "local"] = "gemini"

    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"  # asosiy — barcha vazifalar (multimodal + matn)
    # 503 UNAVAILABLE / 429 RESOURCE_EXHAUSTED / tarmoq uzilishida 1 marta qayta urinish:
    GEMINI_FALLBACK_MODEL: str = "gemini-2.5-flash-lite"  # matnli metodlar zaxirasi
    GEMINI_VISION_FALLBACK_MODEL: str = "gemini-2.5-pro"  # multimodal (hujjat) — boshqa klaster
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-001"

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

    # Nomzodlar Dosyesi (PDF) QR-kodidagi verifikatsiya havolasi asosi
    DOSSIER_VERIFY_BASE_URL: str = "https://ttpu.uz/verify"

    # GPA shkalasi (TTPU uchun tasdiqlanishi kerak)
    GPA_SCALE_MAX: float = 4.0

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
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @property
    def is_dev(self) -> bool:
        return self.ENVIRONMENT == "development"


@lru_cache
def get_settings() -> Settings:
    s = Settings()  # type: ignore[call-arg]
    if s.is_production and s.DEBUG:
        raise RuntimeError("ENVIRONMENT=production bilan DEBUG=true — ruxsat etilmaydi")
    return s


settings = get_settings()
