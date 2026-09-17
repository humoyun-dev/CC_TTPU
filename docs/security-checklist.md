# TTPU — Xavfsizlik va Pilotdan Oldingi Tekshiruv Ro'yxati

Faza 4 (7–8 oy) doirasidagi penetration-test va hardening checklisti.
Har bir band pilot (UzAuto / IT-Park) boshlanishidan oldin **PASS** bo'lishi kerak.

## 1. Autentifikatsiya va sessiya
- [x] Parol xeshlash: Argon2id (`argon2-cffi`, `core/security.py`). Oddiy matn parol saqlanmaydi.
- [x] Login lockout: bir identifikator uchun `LOGIN_MAX_ATTEMPTS` (10) xatodan keyin
      `LOGIN_LOCKOUT_SECONDS` (900 s) qulf (`core/tokens.py`).
- [x] Foydalanuvchi sanashdan himoya: noto'g'ri parol va mavjud bo'lmagan hisob BIR XIL 401
      xabar beradi; foydalanuvchi topilmasa ham soxta xesh bilan tekshiriladi (timing).
- [ ] `PASSWORD_MIN_LENGTH` (8) qayta ko'rib chiqilsin; keng tarqalgan parollar ro'yxati (deny-list) yo'q.
- [ ] «Parolni unutdim» oqimi YO'Q — parolini yo'qotgan foydalanuvchini faqat administrator tiklaydi.
- [ ] Parol almashtirilganda mavjud JWT'lar BEKOR BO'LMAYDI (server-side denylist yo'q) —
      o'g'irlangan token `ACCESS_TOKEN_EXPIRE_MINUTES` davomida amal qiladi.
- [ ] `SMTP_HOST` prod'da to'ldirilgan bo'lsin: bo'sh bo'lsa tasdiqlash havolasi API LOGIGA
      yoziladi (dev qulayligi, prodda token sizishi).
- [ ] JWT `JWT_SECRET_KEY` ≥ 32 tasodifiy bayt, secret manager'dan (env fayl emas).
- [ ] `ACCESS_TOKEN_EXPIRE_MINUTES` qayta ko'rib chiqilsin (hozir 1440 = 24s).
- [ ] Telegram `initData` HMAC `max_age_seconds` — 86400 emas, kamroq (masalan 3600).
- [ ] `TELEGRAM_BOT_TOKEN` bot-service auth uchun ishlatiladi — sirlar rotatsiyasi rejasi.
- [ ] Chiqish (logout) faqat klient tomonда token o'chiradi — kerak bo'lsa server-side denylist.

### 1.1 Parol davridagi qoldiq xavflar (ma'lum, hal qilinmagan)

- **Oldindan egallash oynasi.** Hali hisobi YO'Q pochta manzilini begona odam ro'yxatdan
  o'tkazib qo'yishi mumkin. Qurbon o'zi so'ramagan tasdiqlash havolasini bossa, bosqinchining
  paroli faollashadi. Oyna `EMAIL_VERIFY_TTL_HOURS` (24 s) bilan chegaralangan — undan keyin
  qator qayta da'vo qilinadi. To'liq yechim: parol xeshini tokenning o'ziga solib, faqat
  `verify-email` da yozish.
- **Eski/import qilingan hisoblar** (`password_hash IS NULL`) o'zini o'zi faollashtira olmaydi —
  parolni administrator qo'yadi (`scripts/seed.py`). Bu ataylab: self-service faollashtirish
  aynan yuqoridagi egallash yo'li edi.
- **Parol almashtirilganda mavjud JWT bekor bo'lmaydi** — o'g'irlangan token
  `ACCESS_TOKEN_EXPIRE_MINUTES` (24 s) davomida amal qiladi. Server-side denylist kerak.
- **Foydalanuvchi sanash (timing).** `/auth/register` va `/auth/resend-verification` har doim 202
  qaytaradi, lekin mavjud bo'lmagan pochta uchun argon2 xeshlash bajariladi, mavjudi uchun yo'q —
  javob vaqti farq qiladi. Login yo'lida bu yopilgan (soxta xesh), ro'yxatdan o'tishda yo'q.
- **`/auth/resend-verification` cheklanmagan** — pochta bombasi va bir vaqtda ko'p amaldagi
  havola. Identifikator bo'yicha cooldown kerak.
- **argon2 parallelligi cheklanmagan** — har bir kirish so'rovi 64 MiB oladi; bitta konteynerda
  Postgres/Redis/MinIO bilan yonma-yon ishlaydi. Semaphore yoki nginx zonasi kerak.
- **«Parolni unutdim» oqimi yo'q.**

## 2. Avtorizatsiya (RBAC)
- [ ] Har bir `/admin/*` yo'li `require_roles` bilan qoplangan (router-level + `/audit` = SUPER_ADMIN).
- [ ] Talaba boshqa talabaning hujjati/arizasini ko'ra olmaydi (`get_for_student` 404 — test bor).
- [ ] `get_acting_user` (bot kanal): `X-Telegram-Id` faqat bot-token bilan qabul qilinadi.
- [ ] Super Admin shaxsiy ma'lumotni O'ZGARTIRA olmaydi (faqat audit/loglar o'qish).

## 3. PII va ma'lumotlar maxfiyligi
- [ ] `pii_masker.mask_student_profile` chiqishida ism/telefon/passport/student_id YO'Q (test: `test_m6`).
- [ ] `score_candidate` konteksti PII'siz (test bor); `verify_document` chaqiruvchi kutilgan ismni uzatmaydi.
- [ ] `scrub_text` CV matnidan email/telefon/passport/uzun raqamlarni redaktsiya qiladi.
- [ ] Gemini'ga faqat anonim token + akademik kontekst + sertifikat tasviri ketadi (tarmoq loglari bilan tasdiqlansin).
- [ ] Prod: `AI_PROVIDER=local` (qaror 7) yoki Vertex AI Enterprise SLA — ommaviy AI Studio kaliti emas.
- [ ] Audit jurnalida PII saqlanmaydi (`meta` faqat texnik maydonlar; `actor_email` — korporativ pochta, ruxsat etiladi).

## 4. Fayllar va obyektlar ombori
- [ ] MinIO SSE-S3 (AES-256 at rest) yoqilgan — prod'da tashqi KMS (Vault/KES), dev-kalit EMAS.
- [ ] `MAX_UPLOAD_MB` server-side (413) + Nginx `client_max_body_size` mos.
- [ ] Yuklangan fayl turi tekshiruvi (magic bytes) — hozir faqat `mimetypes` taxmin; qo'shilsin.
- [ ] Presigned URL muddati qisqa (15 daqiqa) va faqat officer/audit oqimida beriladi.
- [ ] MinIO bucket public EMAS; faqat backend service credential bilan kiradi.

## 5. Tarmoq va shlyuz
- [ ] TLS 1.3 (`gateway/nginx.conf` 443 blok yoqilgan, HSTS, 80→443 redirect).
- [ ] Rate limiting (`limit_req` 10r/s, burst 20) va `limit_conn` faol.
- [ ] `X-Forwarded-For` faqat ishonchli proksidan qabul qilinadi (`get_client_ip`).
- [ ] Xavfsizlik sarlavhalari: `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`.
- [ ] `server_tokens off`; nginx/uvicorn versiyalari oshkor qilinmaydi.
- [ ] PostgreSQL / Redis / MinIO portlari faqat ichki tarmoqda (compose'da `ports:` olib tashlansin prod'da).
- [ ] CORS: `BACKEND_CORS_ORIGINS` — aniq domenlar, `*` emas.

## 6. Ilova darajasi
- [ ] SQL injection: hamma so'rovlar SQLAlchemy parametrli (raw SQL faqat migratsiyalarda).
- [ ] Pydantic validatsiya barcha kirish nuqtalarida (body + query).
- [ ] Xatolik javoblarida stack trace yo'q (prod: `ENVIRONMENT=production`).
- [ ] Celery `task_time_limit` (300s) DoS'ga qarshi; navbat uzunligi monitoring.
- [ ] `assistant/chat` — xabar uzunligi (4000) va soni (30) cheklangan (schema).
- [ ] Bog'liqliklar: `pip-audit` / `npm audit` toza; versiyalar pin qilingan.

## 7. Kuzatuv va javob
- [ ] `audit_log` — login, job.create/update, document.review, shortlist.run, dossier.export yoziladi.
- [ ] Loglar markazlashtirilgan (nginx `access_log` + uvicorn + celery).
- [ ] Zaxira: PostgreSQL kunlik dump + MinIO versioning yoqilgan (bor).
- [ ] Incident-response reja: kalit sizib chiqsa rotatsiya, foydalanuvchi `is_active=false`.

## 8. Penetration-test ssenariylari
- [ ] Parol brute-force — identifikator bo'yicha lockout + nginx rate limit bilan bloklanadi.
- [x] Hisobni egallash: `/auth/register` MAVJUD qatorga hech qachon yozmaydi (yagona istisno —
      muddati o'tgan tasdiqlanmagan qator). 0004 migratsiyasi barcha eski hisoblarni
      `password_hash IS NULL` holatiga keltirgani uchun bu SHART edi; aks holda begona odam
      `admin@turin.uz` ni ro'yxatdan o'tkazib SUPER_ADMIN ni egallardi. Regressiya testi:
      `smoke-auth.sh` 7b-bo'limi.
- [ ] Bir martalik tokenlar (email tasdiqlash / Telegram bog'lash) qayta ishlatilmaydi (GETDEL).
- [ ] JWT tampering / `alg=none` — `PyJWT` `algorithms=[HS256]` bilan rad etiladi.
- [ ] IDOR: `/documents/{id}`, `/admin/jobs/{id}/candidates` boshqa egaga.
- [ ] Fayl yuklash: polyglot / juda katta / noto'g'ri MIME.
- [ ] SSRF: `LOCAL_AI_BASE_URL` / MinIO endpoint konfiguratsiyasi tashqi kirishга ochiq emas.
- [ ] Prompt injection: yuklangan hujjat/CV ichidagi "ignore previous instructions" — model javobi backend qaroriga ta'sir qilmaydi (confidence + ism mosligi backend'da).

## 9. Ma'lum arxitektura qarzi (pilotdan oldin hal qilinsin)

### 9.1 Bot xizmati krediti — bitta uzoq-yashovchi tokenni impersonatsiya
`TELEGRAM_BOT_TOKEN` bir vaqtning o'zida: (a) `get_acting_user` da bot-service
auth siri, (b) `verify_telegram_init_data` da HMAC kaliti, (c) bot jarayonида,
(d) har ichki HTTP chaqiruvида. Kim uni bilса + ixtiyoriy `X-Telegram-Id` bilan
har qanday talaba nomidan ish qiladi.
- [ ] `get_acting_user` uchun bot tokenидан ALOHIDA, yuqori entropiyали, aylantiriladigan ichki servis krediti.
- [ ] Bot-auth endpointларини tarmoq siyosati / mTLS bilan internetdan yopish (faqat bot ↔ api).
- [ ] Imkoni bo'lsa per-request HMAC: `sig = HMAC(secret, telegram_id + path + timestamp)`.
- [ ] Token audit `meta` yoki loglarga hech qachon yozilmasin (hozir yozilmaydi — regressiyani kuzatib turing).

### 9.2 MinIO yetim obyektlari
Yuklash `storage.put_document` ni DB commitidan oldin bajaradi; keyin rollback
bo'lса obyekt yozuvsiz qoladi.
- [ ] `scripts/reconcile_minio.py` ni kunlik cron sifatida ulash (`--delete` bilan yoki hisobot rejimida).

### 9.3 Verifikatsiyada keng `except`
`_analyze` endi kutilgan AI xatolarини (`APIError`, `httpx.HTTPError`,
`RuntimeError`, `ValueError`, `JSONDecodeError`, `TimeoutError`) alohida ushlaydi;
kutilmagan kod xatolari `verify.internal_error` sababи bilan NEEDS_REVIEW ga
tushadi va `logger.exception` bilan yoziladi.
- [ ] Celery'ga `task_annotations` / metrika: `verify.internal_error` yozuvlari monitoring ostида bo'lsin.
