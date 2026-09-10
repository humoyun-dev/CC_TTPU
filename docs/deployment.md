# TTPU — Deploy va Pilot Eslatmalari

## Komponentlar
| Xizmat | Dev (docker-compose) | Prod |
|---|---|---|
| API | `api` (uvicorn --reload) | uvicorn/gunicorn, `ENVIRONMENT=production`, `DEBUG=false` |
| Worker | `worker` (celery) | alohida host/pod, autoscale |
| Bot | `bot` (aiogram polling) | webhook rejimiga o'tkazish tavsiya |
| DB | `db` pgvector/pg16 | boshqariladigan PostgreSQL 16 + pgvector, kunlik dump |
| Redis | `redis` | boshqariladigan Redis (persistent) |
| MinIO | `minio` (ichki KMS kalit) | MinIO klaster + tashqi KES/Vault KMS |
| Shlyuz | `gateway` (nginx :8080, HTTP) | nginx/Traefik, TLS 1.3, 443, HSTS |
| Frontend | `student` :5173, `admin` :5174 (vite dev) | `npm run build` → statik hosting yoki nginx `root` |

## Ishga tushirish (dev)
```bash
cd backend
cp .env.example .env                 # kamida DATABASE_URL/JWT/TELEGRAM to'ldiring
docker compose up -d db redis minio
docker compose run --rm api alembic upgrade head
docker compose run --rm api python -m scripts.seed   # admin@ + super@ + 3 talaba
docker compose up -d api worker gateway
# frontendlar:
cd ../student && npm install && npm run dev
cd ../admin  && npm install && npm run dev
```
Shlyuz orqali: `http://localhost:8080/api/v1/...` (rate-limited), `http://localhost:8080/health`.

## Prod'ga o'tishdан oldin (majburiy)
1. **Sirlar**: `JWT_SECRET_KEY`, `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, MinIO/DB parollari — secret manager'dan (env fayl commit qilinmaydi; `.env` allaqachon `.gitignore`da).
2. **`DEBUG=false`**, `ENVIRONMENT=production` — statik OTP va SQL echo o'chadi, xato javoblari qisqaradi.
3. **OTP yetkazish**: hozir dev'da `logger.info`. Prod uchun @turin.uz SMTP yoki SMS gateway ulanadi (`auth.request_otp` ichida).
4. **AI rejimi** (qaror 7): `AI_PROVIDER=local` + `LOCAL_AI_*` (vLLM Qwen2-VL + embedding) YOKI Google Vertex AI Enterprise SLA. Ommaviy AI Studio kaliti pilot uchun emas.
5. **MinIO KMS**: `MINIO_KMS_SECRET_KEY` dev-kaliti tashlanadi; tashqi KES/Vault ulanadi. `MINIO_PUBLIC_ENDPOINT` = haqiqiy tashqi host.
6. **TLS**: `gateway/nginx.conf` 443 blokini yoqing, sertifikatlarni `gateway/certs/` ga ulang (compose volume izohini oching), 80→443 redirect qo'shing.
7. **Tarmoq**: `db`/`redis`/`minio` uchun `ports:` bloklarini olib tashlang — faqat ichki tarmoq.
8. **CORS**: `BACKEND_CORS_ORIGINS` = frontend prod domenlari.
9. **Rate limit**: yuklamaga qarab `gateway` `rate=` / `burst=` sozlang; OTP yo'llariga alohida (qattiqroq) zona.
10. **Migratsiyalar**: `alembic upgrade head` (0001 + 0002). Kelajakdagi raw-SQL migratsiyalar gaplarni bittalab yuborishi shart (asyncpg cheklovi — `0001`/`0002` namunasi).
11. **Backup/DR**: PostgreSQL PITR, MinIO versioning (yoqilgan), `audit_log` retention siyosati.

## Pilot (Faza 4) rejasi — qisqacha
- **Qamrov**: 1 yo'nalish (avtomobilsozlik yoki IT) bitiruvchilari + 1–2 hamkor (UzAuto, IT-Park rezidenti).
- **Muvaffaqiyat mezonlari**: officer bitta vakansiya bo'yicha Top-5 dosyeni ≤ 10 daqiqada tayyorlaydi; hujjat verifikatsiyasi ≥ 90% aniqlik (qo'lda tekshiruv bilan solishtirib); 0 ta PII sizishi (tarmoq audit).
- **Bosqichlar**: (1) ichki xavfsizlik auditi (yuqoridagi checklist) → (2) 2 hafta cheklangan pilot → (3) fikr-mulohaza + tuzatish → (4) barcha fakultetlarga ochish.
