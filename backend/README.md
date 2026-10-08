# TTPU Talabalar Bandligi Tizimi — Backend

Toshkent shahridagi Turin Politexnika Universiteti (TTPU) Talabalar Bandligi va
Karyera Boshqaruvi Avtonom Tizimi. **Placement Officer-Centric**, on-premise,
gibrid AI (Gemini + PII Masking).

## Texnologik stek

| Qatlam | Texnologiya |
|---|---|
| API | FastAPI (Python 3.11+), async |
| DB | PostgreSQL 16 + `pgvector` (gibrid: SQL filtr + HNSW kosinus qidiruv) |
| Navbat | Celery + Redis |
| Obyekt ombori | MinIO (on-premise S3, SSE-S3 / AES-256) |
| Telegram | Aiogram 3.x |
| AI | Google Gemini (`google-genai` SDK) — `AIProvider` adapter orqali |

## Loyiha tuzilishi

```
app/
├── core/         config, database (SQLAlchemy 2.0 async), security (JWT/RBAC/Telegram initData), storage (MinIO)
├── models/       ORM modellari (0001 migratsiya bilan MOS bo'lishi shart)
├── schemas/      Pydantic DTO
├── api/v1/       REST endpointlar
├── services/     biznes mantiq (TODO)
├── ai_pipeline/  AIProvider ABC + providers/{gemini,local} + pii_masker + prompts
├── workers/      Celery: verification_tasks (Path A), shortlisting_tasks (Path B)
└── bot/          Aiogram 3.x (TODO)
```

## Ishga tushirish

**Standart yo'l — bitta konteyner** (repo ildizidan; butun stek: PG+pgvector,
Redis, MinIO, API, worker, bot, nginx + ikkala SPA):

```bash
cd ..
cp .env.example .env
docker compose up -d --build
# Talaba:  http://localhost:8080/        Admin: http://localhost:8080/admin/
```

Tafsilot: [`docs/deployment.md`](../docs/deployment.md).

**Ko'p konteynerli DEV varianti** (jonli qayta yuklash kerak bo'lganda):

```bash
cp .env.example .env          # qiymatlarni to'ldiring (GEMINI_API_KEY, ...)
docker compose up -d db redis minio
docker compose run --rm api alembic upgrade head
docker compose up api worker bot
# API:            http://localhost:8000/api/v1/openapi.json
# MinIO console:   http://localhost:9001
```

> `minio/minio` Docker Hub'dan o'chirilgan va `dl.min.io` 410 qaytaradi — bu
> compose toza mashinada `minio` xizmatida yiqiladi. Bitta konteynerli variant
> `quay.io/minio/minio` dan pin qilingan relizni ishlatadi.

Migratsiya (lokal):

```bash
alembic upgrade head
alembic revision -m "..."     # yangi migratsiya (autogenerate uchun modellarni import qiling)
```

## Muhim arxitektura qarorlari

1. **AI — Gemini + Adapter Pattern.** Barcha AI chaqiruvlari `app.ai_pipeline.AIProvider`
   orqali. Standart: `GeminiProvider`. `AI_PROVIDER=local` → `LocalProvider`
   (vLLM/Ollama, OpenAI-mos) — biznes mantiq o'zgarmaydi.
2. **PII Masking.** Talabaning F.I.Sh./telefon/passport PostgreSQL'da qoladi.
   Semantik saralashda modelga faqat anonim token (`TTPU_CANDIDATE_#...`) +
   muhandislik konteksti uzatiladi (`ai_pipeline/pii_masker.py`). Sertifikat
   tasviridagi ism model tomonidan **o'qiladi**, lekin ism mosligi backend'da
   bazadagi qiymat bilan solishtiriladi — modelga "bu talaba X" deyilmaydi.
3. **Model zanjirlari (qaror LD).** `GEMINI_MODELS` (og'ir: hujjat tekshiruvi,
   saralash bahosi) va `GEMINI_LIGHT_MODELS` (yengil va arzon: chat, CV) —
   vergul bilan ro'yxat; xato yoki kvota tugasa keyingi modelga o'tiladi.
   Saralash modelini almashtirishdan oldin `python -m scripts.ai_eval`.
   Google modelni yopsa (404) zanjir o'zi o'tadi, lekin ro'yxatni yangilang.
4. **Embedding o'lchami.** `EMBEDDING_DIM=768` — `vector(768)` ustun bilan qat'iy
   sinxron. Gemini `gemini-embedding-001` + `output_dimensionality=768`
   (< 3072 bo'lgani uchun L2-normalizatsiya qilinadi). Provayder almashsa,
   embeddinglar shu o'lchamga keltirilishi yoki migratsiya + qayta embedding kerak.
5. **GPA shkalasi** — TTPU uchun **tasdiqlanishi kerak**. Hozircha ustun
   `NUMERIC(4,2)`, faqat `>= 0` cheklovi bilan; yuqori chegara ilova qatlamida
   (`GPA_SCALE_MAX`, standart 4.0).
6. **Employer Portal** 1–2 fazada YO'Q. Guest Access Token — 4-fazada, faqat
   strategik hamkorlar (UzAuto) talab qilsa.

## Keyingi ishlar

- **Path A** — `workers/verification_tasks.py`: MinIO → PII mask → Gemini →
  confidence → DB → Telegram bildirishnoma.
- **Path B** — `workers/shortlisting_tasks.py`: SQL filtr → pgvector → LLM ball →
  `applications`.
- «Parolni unutdim» oqimi (tokenlar infratuzilmasi `core/tokens.py` da tayyor).
