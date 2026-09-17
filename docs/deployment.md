# TTPU — Deploy va Pilot Eslatmalari

## Ishga tushirish — BITTA KONTEYNER (standart yo'l)

Butun stek bitta image ichida: PostgreSQL 16 + pgvector, Redis, MinIO, FastAPI,
Celery worker, Telegram bot (ixtiyoriy), nginx + ikkala qurilgan SPA.

```bash
cp .env.example .env          # JWT_SECRET_KEY, GEMINI_API_KEY, (kerak bo'lsa) TELEGRAM_BOT_TOKEN
docker compose up -d --build  # repo ILDIZIDAGI docker-compose.yml
docker compose logs -f
```

| Manzil | Nima |
|---|---|
| http://localhost:8080/ | Talaba portali (TWA/Web) |
| http://localhost:8080/admin/ | Mas'ul xodim paneli |
| http://localhost:8080/api/v1/openapi.json | API sxemasi (faqat `ENVIRONMENT=development`) |
| http://localhost:8080/health | Sog'liq tekshiruvi |

Tashqariga **faqat 8080** chiqadi. Postgres/Redis/MinIO `127.0.0.1` da, konteyner
ichida qulflangan. Ma'lumot ikkita named volume'da: `ttpu_pg-data`, `ttpu_minio-data`.

Konteyner ichidagi tuzilma:

| Jarayon | Boshqaruv | Izoh |
|---|---|---|
| entrypoint.sh | bir martalik | initdb (bo'sh volume'da) → baza → `alembic upgrade head` → `scripts.seed` |
| postgres, redis, minio | supervisord, prio 10–12 | faqat loopback |
| api, worker, bot | supervisord, prio 20–22 | `wait-for.sh` bog'liqliklarni kutadi |
| nginx | supervisord, prio 30 | `:80` — SPA'lar + `/api/` + `/student-documents/` |

Foydali buyruqlar:

```bash
docker compose exec ttpu supervisorctl status          # jarayonlar holati
docker compose exec ttpu supervisorctl restart api     # bitta jarayonni qayta ishga tushirish
docker compose exec ttpu psql -U ttpu -d ttpu_placement
docker compose down -v                                 # DIQQAT: volume'larni ham o'chiradi
```

### Kirish (parol autentifikatsiyasi)

OTP **butunlay olib tashlandi**. Xodim qisqa **username** bilan, talaba **@turin.uz pochtasi**
bilan kiradi; ikkalasi ham parol bilan (Argon2id).

| Kim | Login | Parol (seed) |
|---|---|---|
| Mas'ul xodim | `admin` | `SEED_STAFF_PASSWORD` (dev: `ttpu-dev-parol`) |
| Super Admin | `super` | `SEED_STAFF_PASSWORD` |
| Talaba | `alisher.karimov@turin.uz` | `SEED_STUDENT_PASSWORD` |

Talaba o'zi ro'yxatdan o'tadi: `POST /auth/register` → pochtaga tasdiqlash havolasi →
`#/verify-email?token=…` → hisob faollashadi. **Tasdiqlanmagan talaba kira olmaydi (403).**
`SMTP_HOST` bo'sh bo'lsa havola API logiga yoziladi:

```bash
docker compose logs | grep verify-email
```

Telegram bog'lash: talaba web'da kirib `POST /auth/telegram/link` dan `t.me/<bot>?start=<token>`
oladi. **Parol bot orqali hech qachon so'ralmaydi** — u chat tarixida qolib ketardi.

Himoya: bir identifikator uchun `LOGIN_MAX_ATTEMPTS` (10) xato urinishdan keyin
`LOGIN_LOCKOUT_SECONDS` (900 s) qulf; javob xabari hisob mavjudligini oshkor qilmaydi.

> **Hali yo'q:** «parolni unutdim» oqimi. Foydalanuvchi parolini yo'qotsa, uni faqat
> administrator tiklaydi (`scripts/seed.py` yoki to'g'ridan-to'g'ri bazada `password_hash = NULL`
> qilib, keyin `/auth/register` orqali qayta o'rnatish).

Sozlamalar (`.env`):
- `RUN_BOT=true` — Telegram botni yoqadi (haqiqiy `TELEGRAM_BOT_TOKEN` shart; aks
  holda aiogram cheksiz restart bo'ronini boshlaydi, shuning uchun standart `false`).
- `SEED_ON_START=false` — boshlang'ich foydalanuvchilarni yaratmaydi.
- `MINIO_PUBLIC_ENDPOINT` — presigned havolalar shu host:port uchun **imzolanadi**.
  `localhost:8080` dan boshqa manzildan ochsangiz (masalan `ttpu.example.uz`), shu
  qiymatni ham o'zgartiring, aks holda hujjat ko'rish `403 SignatureDoesNotMatch` beradi.

Frontend `VITE_API_URL` ni **build paytida** singdiradi (`/api/v1`, nisbiy). Shuning
uchun API bir xil origin'da bo'ladi va `BACKEND_CORS_ORIGINS` bo'sh qoladi.

---

## Ishga tushirish — ko'p konteynerli DEV varianti

Jonli qayta yuklash (`uvicorn --reload`, `vite dev`) kerak bo'lganda —
`backend/docker-compose.yml` va frontendlarni alohida `npm run dev` bilan.
Tafsilot pastdagi «Ishga tushirish (dev)» bo'limida.

> **Ogohlantirish.** `backend/docker-compose.yml` dagi `minio/minio:latest` image'i
> Docker Hub'dan **o'chirilgan** (`repository does not exist`), `dl.min.io` esa
> `410 Gone` qaytaradi — MinIO community loyihasi arxivlangan. Bu compose faqat
> lokal kesh tufayli ishlayapti va toza mashinada yiqiladi. Bitta konteynerli
> variant `quay.io/minio/minio` dan pin qilingan relizni oladi.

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
2. **`DEBUG=false`**, `ENVIRONMENT=production` — SQL echo o'chadi, xato javoblari qisqaradi.
3. **SMTP MAJBURIY**: `SMTP_HOST` bo'sh bo'lsa tasdiqlash havolasi faqat API logiga yoziladi va
   talaba ro'yxatdan o'ta olmaydi. `SMTP_*` to'ldiring va `PUBLIC_BASE_URL` ni haqiqiy tashqi
   manzilga qo'ying (havola shu asosda quriladi).
4. **Seed parollari**: `SEED_STAFF_PASSWORD` / `SEED_STUDENT_PASSWORD` — development'dan
   tashqarida MAJBURIY (`scripts/seed.py` qiymatsiz ishga tushmaydi). Seed umuman kerak
   bo'lmasa `SEED_ON_START=false`.
5. **AI rejimi** (qaror 7): `AI_PROVIDER=local` + `LOCAL_AI_*` (vLLM Qwen2-VL + embedding) YOKI Google Vertex AI Enterprise SLA. Ommaviy AI Studio kaliti pilot uchun emas.
6. **MinIO KMS**: `MINIO_KMS_SECRET_KEY` dev-kaliti tashlanadi; tashqi KES/Vault ulanadi. `MINIO_PUBLIC_ENDPOINT` = haqiqiy tashqi host.
7. **TLS**: `gateway/nginx.conf` 443 blokini yoqing, sertifikatlarni `gateway/certs/` ga ulang (compose volume izohini oching), 80→443 redirect qo'shing.
8. **Tarmoq**: `db`/`redis`/`minio` uchun `ports:` bloklarini olib tashlang — faqat ichki tarmoq.
9. **CORS**: `BACKEND_CORS_ORIGINS` = frontend prod domenlari.
10. **Rate limit**: yuklamaga qarab `gateway` `rate=` / `burst=` sozlang; `/auth/login` va
   `/auth/register` uchun alohida (qattiqroq) zona tavsiya etiladi.
11. **Migratsiyalar**: `alembic upgrade head` (0001–0004). Kelajakdagi raw-SQL migratsiyalar gaplarni bittalab yuborishi shart (asyncpg cheklovi — `0001`/`0002` namunasi).
12. **Backup/DR**: PostgreSQL PITR, MinIO versioning (yoqilgan), `audit_log` retention siyosati.

## Pilot (Faza 4) rejasi — qisqacha
- **Qamrov**: 1 yo'nalish (avtomobilsozlik yoki IT) bitiruvchilari + 1–2 hamkor (UzAuto, IT-Park rezidenti).
- **Muvaffaqiyat mezonlari**: officer bitta vakansiya bo'yicha Top-5 dosyeni ≤ 10 daqiqada tayyorlaydi; hujjat verifikatsiyasi ≥ 90% aniqlik (qo'lda tekshiruv bilan solishtirib); 0 ta PII sizishi (tarmoq audit).
- **Bosqichlar**: (1) ichki xavfsizlik auditi (yuqoridagi checklist) → (2) 2 hafta cheklangan pilot → (3) fikr-mulohaza + tuzatish → (4) barcha fakultetlarga ochish.
