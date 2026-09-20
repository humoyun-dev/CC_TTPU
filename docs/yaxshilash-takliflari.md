# Tizimni yaxshilash takliflari — 2026-09-20

Bu ro'yxat UMUMIY maslahat emas: har band shu sessiyada KO'RGAN narsamga
tayanadi va manbasi ko'rsatilgan. Tartib — QIYMAT bo'yicha.

Belgilar: 🔧 injinerlik ishi (men qila olaman) · ⚖️ sizning qaroringiz
kerak · 📏 hozir emas, o'lchovdan keyin.

---

## 1. 🔧 CI yo'q — hech narsa regressiyani to'xtatmaydi

**Nima ko'rdim.** 275 test, 3 locale pariteti, 4 manba qo'riqchisi,
2 frontend build, migratsiya aylanmasi — **hammasi qo'lda** ishga
tushiriladi. Shu sessiyada o'zim IKKI marta regressiya kiritdim
(`api.ts` dagi `Candidate` tipini regex buzdi; hujjat quyrug'i
dublikat bo'ldi) va ikkalasini ham faqat keyingi tekshiruvda topdim.

**Nega eng yuqorida.** Boshqa har qanday yaxshilanish CI bo'lmaganда
qo'lda tasdiqlashni talab qiladi. Bu esa yakka ishlaganda ham
qimmat, jamoa qo'shilganда imkonsiz.

**Nima kerak.** Bitta `.github/workflows/ci.yml`:
- xizmatlar: `pgvector/pgvector:pg16`, `redis`, `minio`;
- `alembic upgrade head` → `downgrade 0001` → `upgrade head`
  (aylanma sinovi);
- `ruff check`, `pytest -q`;
- ikkala ilovada `npm run build` (u locale pariteti va qo'riqchilarni
  o'zi chaqiradi).

**Diqqat:** CI'da worker YO'Q, ya'ni `test_m9` qulf muammosi
tug'ilmaydi (runbook'dagi `docker compose stop worker beat` faqat
lokal uchun). `GEMINI_API_KEY` ni CI'ga BERMASLIK kerak —
`tests/conftest.py` allaqachon soxta provayderni majburlaydi.

**Hajm:** 1 fayl, ~60 qator.

---

## 2. 🔧 Bot deyarli sinalmagan — holbuki u ASOSIY kanal

**Nima ko'rdim.** Loyiha "bot-first" deb loyihalangan (reja §6, spec
§5), lekin `app/bot/` uchun testlar amalda yo'q — faqat dispetcher
qurilishi. Brauzer sinovida topilgan **eng og'ir ikki nuqson**
(`get_or_create_draft` 500 va `_return_fresh` 500) servis qatlamida
edi va **bot ham xuddi shu funksiyalarni chaqiradi** —
`app/bot/api_client.py:179` aynan `POST .../draft/{type}` ga boradi.
Ya'ni bot foydalanuvchisi ham o'sha 500 larni olardi va buni hech kim
bilmasdi.

**Nima kerak.** aiogram'ning `Dispatcher.feed_update()` ni soxta
`Bot` bilan chaqirib handlerlarni haqiqiy token BO'LMASDAN yuritish
mumkin. `tests/_helpers.py` da `dispatcher()` allaqachon bor —
poydevor qo'yilgan.

Birinchi navbatda qoplanadigan oqimlar: `/start` → ro'yxatdan o'tish
FSM → pochta kodi → ariza qoralamasi → rozilik tugmasi → kuzatuv
savoliga javob (bir martalik `question_token` bilan).

**Hajm:** 1-2 fayl, ~15-20 test. Eng katta qoplov bo'shlig'i.

---

## 3. 🔧 Kirish va ro'yxatdan o'tishda tezlik cheklovi yo'q

**Nima ko'rdim.** Korxona havolasi uchun cheklov yozdim
(`core/ratelimit.py`), lekin:
- **kirish** — identifikator bo'yicha qulflash bor
  (`LOGIN_MAX_ATTEMPTS`), lekin **IP bo'yicha cheklov yo'q**: hujumchi
  har so'rovda boshqa pochta sinab, qulflashni umuman ko'rmaydi;
- **ro'yxatdan o'tish** — cheklov UMUMAN yo'q, va har urinish POCHTA
  YUBORADI. Ya'ni `ism.familiya@turin.uz` ni sanab chiqish ham,
  begona odamga pochta bombardimoni ham mumkin.

**Nima kerak.** Mavjud `ratelimit.hit()` ni ikki joyga qo'shish:
`/auth/login` (IP bo'yicha, masalan 20/daqiqa) va
`/auth/register` + `/auth/password/reset` (IP bo'yicha 5/soat).
Fail-open siyosati o'zgarmaydi.

**Hajm:** ~20 qator + 3 test.

---

## 4. ⚖️ Telegram bog'lamagan talabaga xabar YETIB BORMAYDI

**Nima ko'rdim.** SMTP sozlanmagan holatда 3 xabar navbatda qolib
qayta urinib turdi; talaba ularni FAQAT ilovaga kirganда ko'rdi.
Ilova ichidagi ro'yxat (0011) shu bo'shliqni yopadi, lekin **push
yo'q** — talaba o'zi kirmaguncha bilmaydi.

**Uch variant** (tanlash sizning):

| Variant | Foyda | Narx |
|---|---|---|
| **(a)** Kunlik POCHTA DAYJESTI: o'qilmagan xabarlar bittada | SMTP bor bo'lsa darhol ishlaydi; kam shovqin | Beat ishi + shablon (~80 qator) |
| **(b)** Telegramni MAJBURIY qilish (ro'yxatdan o'tishda) | Push ishonchli, bot-first dizaynga mos | Telegramsiz talaba tizimga kira olmaydi — siyosat qarori |
| **(c)** Web Push (brauzer bildirishnomasi) | Push, pochtaga bog'liq emas | Service worker + VAPID kalitlari + ruxsat oqimi (~1 kun) |

Tavsiyam: **(a)**, chunki eng arzon va SMTP baribir kerak. (b) ni
siyosat sifatida qo'shimcha qilish mumkin.

---

## 5. 🔧 Loglar korrelyatsiyasiz — nosozlikni topish qiyin

**Nima ko'rdim.** Bu loyihaning takrorlanuvchi mavzusi "jim nosozlik".
Lekin 500 chiqqanda sababni topish uchun SQL echo devoridan
`grep -A30 Traceback` qilishga majbur bo'ldim: loglar oddiy matn,
**so'rov identifikatori yo'q**, bir so'rovning qatorlarini
ajratib olish imkoni yo'q.

**Nima kerak.**
1. `X-Request-ID` middleware (kelgan sarlavhani oladi yoki yaratadi)
   va uni log formatiga qo'shish;
2. `logging` ni JSON formatterga o'tkazish (prodda);
3. SQL echo'ni standart holatda O'CHIRISH (hozir dev'da juda shovqinli
   — bu men nosozlik izlashда to'sqinlik qildi).

**Hajm:** ~50 qator. Keyinchalik Sentry/OpenTelemetry qo'shish osonlashadi.

---

## 6. ⚖️ Talabaning ma'lumotini OLISH va O'CHIRISH huquqi yo'q

**Nima ko'rdim.** Tizim PII bilan ishlaydi, rozilikni juda puxta
boshqaradi (doira, bekor qilish, jurnal), lekin:
- talaba "mening barcha ma'lumotimni ber" deya olmaydi;
- "hisobimni o'chir" yo'li yo'q.

TTPU Turin Politexnika universiteti bilan bog'liq, ya'ni GDPR
kutilmalari real. Ma'lumotlar modeli ikkisini ham qo'llab-quvvatlaydi
(hammasi `student_id` ga bog'langan), lekin **siyosat qarori sizniki**:
o'chirish qanday bo'ladi — qatorni yo'q qilish (hisobotlar buziladi)
yoki anonimlashtirish (`students` qatori qoladi, PII tozalanadi)?

Tavsiyam: **anonimlashtirish**, chunki bandlik hisoboti tarixiy
ko'rsatkich va uni buzish universitetga zarar. Eksport esa oddiy:
mavjud `dossier` mantig'i qayta ishlatiladi.

---

## 7. ⚖️ Rozilik MUDDATSIZ

**Nima ko'rdim.** `consent_records` da `revoked_at` bor, lekin
MUDDAT yo'q. Ya'ni 2026 yilda berilgan rozilik 2030 yilda ham kuchda
va uch yil oldin bitirgan talabaning ma'lumoti hali ham yuborilishi
mumkin.

**Nima kerak.** `expires_at` ustuni (masalan 12 oy) va
`consent_service.active_for` ga bitta shart. Muddat tugaganda talaba
qayta tasdiqlaydi.

**Nega qaror sizniki:** muddatni universitet siyosati belgilaydi
(12 oy? bitirgandan keyin 6 oy?).

**Hajm:** migratsiya + ~15 qator + 2 test.

---

## 8. 🔧 AI ballamagan nomzodlar qayta urinilmaydi

**Nima ko'rdim.** Tirik saralashда **13 nomzoddan 7 tasi** Gemini
limitiga urilib ballsiz qoldi (`no-AI 7`). Ular ro'yxatda qoladi
(to'g'ri — reja §13: AI xatosi "mos emas" degani emas), lekin
semantik ball YO'Q holda past o'ringa tushadi va **hech kim qayta
urinmaydi**.

**Nima kerak.** `semantic_score IS NULL` bo'lgan nomzodliklar uchun
chegaralangan qayta urinish: yo xodim panelidagi "qayta ballash"
tugmasi, yo beat ishi (24 soatda bir marta, faqat ochiq vakansiyalar).

**Hajm:** ~40 qator + 1 test.

---

## 9. 🔧 Zaxira nusxa QO'LDA

**Nima ko'rdim.** Runbook'da tiklash qadamlari bor
(`docs/implementation-progress.md`), lekin **zaxira olishni hech narsa
rejalashtirmaydi**. Ya'ni tiklash ko'rsatmasi bor, tiklanadigan nusxa
yo'q.

**Nima kerak.** Kunlik `pg_dump` + MinIO oynasi (`mc mirror`), 30 kun
saqlash, va CHORAKDA BIR MARTA tiklash mashqi (aks holda zaxira
ishlaydimi — bilmaymiz).

**Hajm:** cron + ~30 qatorlik skript. Tozalash skripti
(`scripts/prune.py`) bilan bir xil uslubda.

---

## 10. 📏 Hisobot unumdorligi — hozir emas, 5000 nomzodlikdan keyin

**Nima ko'rdim.** Konversiya hisoboti har bosqich uchun
`status_events` ustidan `EXISTS` qiladi (7 bosqich). Hozir 1 qatorda
bir zumda ishlaydi.

**Nima kerak.** HOZIR HECH NARSA. Buning o'rniga o'lchov: nomzodlik
soni 5000 dan oshganda hisobot vaqtini o'lchash. Sekinlashsa —
kechalik rollup jadvali. Oldindan optimallashtirish bu yerda
ortiqcha murakkablik bo'lardi.

---

## 11. 🔧 Qulaylik (accessibility) tekshirilmagan

**Nima ko'rdim.** Klaviatura navigatsiyasi, fokus holatlari,
ekran o'quvchi yorliqlarini umuman sinamadim. Xodim paneli — HAR
KUNLIK ish quroli, ya'ni klaviatura bilan ishlash muhim.

**Nima kerak.** Bir marta audit: fokus ko'rinishi, `aria-label` lar
(ayniqsa ikonkali tugmalar — `logout` tugmasini o'zim topa olmay
qoldim), forma yorliqlari bilan bog'lanish (`htmlFor`), rang
kontrasti. Korxona sahifasiga ham `<main>`/sarlavha ierarxiyasi.

---

## 12. 🔧 Demo ma'lumoti kambag'al

**Nima ko'rdim.** `scripts/seed.py` 3 talaba yaratadi. Saralash
foizini KO'RISH uchun qo'lda 12 sintetik talaba qo'shishga majbur
bo'ldim. Hisobot sonlari ham 1-2 qatorda ishonchli ko'rinmaydi.

**Nima kerak.** `scripts/seed.py --demo`: ~40 talaba, 5 korxona,
8 vakansiya, turli holatdagi nomzodliklar, bir nechta so'rovnoma.
Xodimlarni o'qitish, QA va ekran suratlari uchun.

---

## Yaxshilanish EMAS, lekin bilishingiz kerak (xavflar)

| Xavf | Holat |
|---|---|
| Dev bazadagi olti hisobga BIR XIL sinov paroli qo'yilgan (brauzer sinovi uchun men qo'ydim) | Qiymat ataylab bu hujjatga YOZILMAYDI. Umumiy muhitga chiqarilsa ALBATTA almashtirilishi kerak — `seed.py` ni `SEED_STAFF_PASSWORD`/`SEED_STUDENT_PASSWORD` bilan qayta yuritish yoki hashlarni to'g'ridan-to'g'ri yangilash |
| `.env` da HAQIQIY `GEMINI_API_KEY` | Testlar endi izolyatsiyalangan (`conftest.py`), lekin qo'lda skript ishga tushirish PUL sarflaydi |
| `.env` da ikki o'lik kalit (`OTP_DEV_STATIC_CODE`, `TELEGRAM_OTP_TTL_SECONDS`) | `extra="ignore"` tufayli jim e'tiborsiz; o'chirish xavfsiz |
| `PUBLIC_BASE_URL` prodda TO'G'RI bo'lishi SHART | Korxona havolasi va tasdiqlash havolalari aynan shundan quriladi — xato bo'lsa havolalar ishlamaydi |

---

## Agar bittasini tanlasam

**1-band (CI).** Qolgan o'n bir bandning har biri kod o'zgartiradi,
ya'ni har biri regressiya xavfi. CI bo'lmasa har o'zgarish uchun
275 testni qo'lda yuritish kerak — va shu sessiyada ko'rinib turgani
kabi, qo'lda tekshirish narsalarni o'tkazib yuboradi.
