# Bandlik CRM — spetsifikatsiya (Bosqich 0 natijasi)

> Manba: `docs/TTPU_AI_Agent_Ish_Rejasi.md` (reja) + `CC_TTPU` joriy kodi + referens
> repo `humoyun-dev/ttpu_crm` (lokalda: `~/projects/personal/ttpu_crm`).
>
> Bu hujjat **joriy holatni** (kod o'qilib tekshirilgan) va **maqsad modelni** yozadi.
> Har bir bandda `mavjud` / `qisman` / `yangi` belgisi bor. Tekshirilmagan narsa
> "ishlaydi" deb yozilmagan.
>
> Sana: 2026-09-18. Branch: `feature/employment-crm`.

---

## 1. Doira

Talaba arizasidan korxonaga nomzod yuborish va ish boshlash natijasigacha bo'lgan
jarayon. Reliz 1 = reja Bosqich 5 yakuni:

```
ariza → yopiq vakansiya → nomzodlar ro'yxati → rozilik → nazoratli taqdim etish → qo'lda natija
```

**Bot asosiy kanal** (2026-09-18 qarori). Web — ikkinchi, lekin teng huquqli kanal;
ikkalasi bitta servis qatlamini ishlatadi.

---

## 2. Tizim xaritasi — CC_TTPU (0005 DAN OLDINGI holat)

> Bu bo'lim Bosqich 0 auditining **yozib qo'yilgan holati** — ya'ni `0005`
> migratsiyasidan OLDINGI sxema. Bosqich 1 nimani o'zgartirganini §6, §7, §9 va
> `docs/implementation-progress.md` ko'rsatadi. Bo'lim ataylab o'zgartirilmadi:
> "nimadan nimaga o'tdik" savoliga javob shu yerda turadi.

Stek: FastAPI + SQLAlchemy 2.0 (async) + Alembic + PostgreSQL 16/pgvector +
Redis + Celery + MinIO + aiogram + React/TS/Vite (`student/`, `admin/`).

### 2.1. Modellar (`backend/app/models/`)

| Model | Muhim maydonlar | Izoh |
|---|---|---|
| `User` | `corporate_email` (uniq), `username` (uniq), `password_hash` (nullable), `email_verified`, `telegram_id` (uniq, BigInt), `role`, `language`, `is_active` | `password_hash IS NULL` = parol hali o'rnatilmagan |
| `Student` | `user_id` (uniq FK), `student_id_number` (uniq), `first_name`, `last_name`, `phone_number`, `department`, `current_gpa`, `graduation_year`, `language_level` (bitta CEFR), `bio`, `profile_embedding` (pgvector) | PII universitet ichida qoladi |
| `StudentSkill` | `student_id`, `skill_name`, `proficiency_level`, `is_verified`; uniq(`student_id`,`skill_name`) | |
| `StudentDocument` | `doc_type`, `file_path` (MinIO), `file_hash` (SHA-256), `status` (DocStatus), `ai_confidence_score`, `ai_extracted_data`, `ai_anomaly_detected`, `review_notes`, `verified_by` | **Tasdiqlash namunasi allaqachon bor** — profil maydonlariga ham shu kerak |
| `Job` | `created_by`, `company_name` (**oddiy String, FK emas**), `title`, `target_department`, `min_gpa`, `min_language_level`, `required_skills` (array), `description`, `job_embedding`, `status` (DRAFT/ACTIVE/ARCHIVED) | **`visibility` yo'q**, `company_id` yo'q, `headcount` yo'q, `deadline` yo'q, `owner` yo'q |
| `Application` | `job_id`, `student_id`, `match_score`, `ai_reasoning`, `status` (AppStatus) | Biznes status va AI bahosi **bir modelda** |
| `AuditLog` | `actor_id`, `actor_email`, `action`, `target_type`, `target_id`, `meta` (JSONB), `ip` | **`old_status`/`new_status`/`reason`/`source` yo'q** |

Enumlar (`models/enums.py`):

- `UserRole` = STUDENT, PLACEMENT_OFFICER, SUPER_ADMIN — **3 ta** (rejada 4 ta rol kerak)
- `DepartmentType` = 4 ta yo'nalish, **qattiq enum** (yangi yo'nalish = migratsiya)
- `DocStatus` = PENDING, AI_VERIFIED, NEEDS_REVIEW, REJECTED
- `JobStatus` = DRAFT, ACTIVE, ARCHIVED
- `AppStatus` = APPLIED, SHORTLISTED, RECOMMENDED, ACCEPTED, REJECTED
- `CEFRLevel` = A1..C2, `CEFR_RANK` bilan (saralash formulasi w4)

Migratsiyalar: `0001_initial_schema`, `0002_audit_log`, `0003_document_content_type`,
`0004_password_auth`.

### 2.2. Endpointlar (`backend/app/api/v1/endpoints/`)

`auth.py`, `students.py`, `jobs.py`, `applications.py`, `documents.py`,
`assistant.py`, `export.py`, `admin.py`.

### 2.3. Ro'yxatdan o'tish — joriy oqim (faqat web, faqat talaba)

1. `student/src/pages/Login.tsx` — `Mode = login | register | sent | verifying`
2. `POST /auth/register` — pochta `@ALLOWED_EMAIL_DOMAIN` bo'lishi shart; **har doim 202**
   (pochta bandligini oshkor qilmaydi); `User(role=STUDENT, email_verified=False)`
   - Mavjud qatorga autentifikatsiyasiz **yozmaydi**; faqat muddati o'tgan
     tasdiqlanmagan qator qayta da'vo qilinadi (`auth.py:63` `_is_stale_unverified`)
3. Tasdiqlash havolasi — **avval commit, keyin pochta** (o'lik havola ketmasin).
   `SMTP_HOST` bo'sh bo'lsa: DEBUG'da log, prodda umuman yo'q (`core/mailer.py:44`)
4. `POST /auth/verify-email` → `email_verified=True` + JWT + `is_new_user`
5. `POST /students/me` — onboarding anketasi (7 maydon)
6. Ixtiyoriy: `POST /auth/telegram/link` → `t.me/<bot>?start=<token>` →
   bot `/start <token>` → `POST /auth/telegram/link/consume` (bot-service auth)

Xodim: self-registration yo'q; `username` + parol, admin/seed yaratadi.

### 2.4. Aniqlangan kamchiliklar (tekshirilgan)

| # | Kamchilik | Joy |
|---|---|---|
| 1 | ~~Botdan ro'yxatdan o'tib bo'lmaydi~~ — **YOPILDI**: bot to'liq ro'yxatdan o'tkazadi (qaror A), 0017 dan keyin pochtasiz | `bot/handlers/registration.py` |
| 2 | Bot FSM xotirada — `Dispatcher()` storage'siz, restart holatni o'chiradi | `bot/bot_instance.py:24` |
| 3 | Onboarding majburiy devor, "keyinroq" yo'q | `students.py:29` |
| 4 | Parol tiklash yo'q — `tokens.py` da faqat `EMAIL_VERIFY`, `TELEGRAM_LINK` | `core/tokens.py:17` |
| 5 | `language_level` — **bitta** CEFR maydoni, ko'p tilni saqlay olmaydi | `models/student.py:60` |
| 6 | ~~Profil ma'lumoti (`student_id_number`, GPA, kurs) tasdiqlanmaydi~~ — **`student_id_number` va kurs YOPILDI** (migratsiya 0016, talabalar reestri). GPA hamon tasdiqlanmaydi: reestrda yo'q | `models/student.py`, `services/registry_service.py` |
| 7 | `Job.company_name` oddiy matn — korxona obyekti yo'q | `models/job.py:25` |
| 8 | Vakansiyada `visibility` yo'q | `models/enums.py:60` |
| 9 | `AuditLog` holat o'zgarishini (old→new, sabab) yozmaydi | `models/audit.py` |

---

## 3. Referens (ttpu_crm) taqqoslash

Django + Next.js. Kodi **ko'chirilmaydi** (reja §1), biznes qoidalari o'rganiladi.

### 3.1. Qayta ishlatiladigan yechimlar

| Referens | Nima beradi | Bizda qanday bo'ladi |
|---|---|---|
| `bot2.BotFsmState` | DB'ga saqlanadigan aiogram FSM — bot restartdan keyin tiklanadi | Redis storage (allaqachon bor) + anketa qoralamasi DB'da |
| `bot2.Bot2Student.registration_source` = `roster` \| `induction` | Ma'lumot **manbasini** saqlaydi: reyestrdan tasdiqlangan yoki tekshiruvsiz | `data_source` + `verified_by`/`verified_at` har bir tasdiqlanadigan maydonda |
| `bot2.StudentRoster` | Oldindan import qilingan talabalar reyestri | **Hozir yo'q** (TTPU'da reyestr yo'q) — model shaklini kelajakka qoldiramiz, qurmaymiz |
| `bot2.Bot2SurveyResponse` | Append-only so'rovnoma + `idempotency_key` + `source` (`survey` \| `lead`) | `EmploymentSurvey` aynan shunday: tarix o'chmaydi, idempotency bor |
| `vacancies.VacancyChannelPost` | Outbox: `idempotency_key` (uniq), `attempts`, `last_error`, `sent_at`, `telegram_message_id` | `NotificationOutbox` uchun tayyor namuna (reja §9) |
| `crm.AccessLink` + `AccessLog` | Muddatli, bekor qilinadigan token + kirish jurnali | `EmployerAccessLink` (token entropiyasi oshiriladi, xom ko'rinishda loglanmaydi) |
| `internships.InternshipRequest` | Qismli unique: talabada bir vaqtda faqat bitta `pending` ariza | `EmploymentRequest` uchun aynan shu namuna |
| So'rovnomaning shoxlanishi | Ishlaydigan talaba → kompaniya/lavozim/ma'lumotnoma; ishlamaydigan → CV/til/sertifikat | Anketani qisqartiradi — qabul qilinadi |

### 3.2. Reja referensni RAD ETADIGAN joylar

Bular ataylab boshqacha — referensga ko'r-ko'rona ergashish xato bo'ladi:

| Referens qanday | Reja nima talab qiladi | Manba |
|---|---|---|
| Follow-up **lead yaratilganda** boshlanadi va talabaga darrov "Ma'lumotlaringiz {korxona}ga yuborildi" ketadi | Korxonaga **yuborilmaguncha** bu xabar va follow-up boshlanmasin → `SHARED` hodisasidan boshlanadi | §3, §11 |
| `share_with_employers` — bitta global boolean, onboardingda bir marta so'raladi | `ConsentRecord`: talaba + korxona/vakansiya doirasi, ruxsat etilgan maydonlar, matn versiyasi, vaqt, bekor qilish | §8 |
| Korxona `verified` CV'ni ko'radi; rozilik yo'q bo'lsa faqat JSON'dagi telefon yashiriladi | JSON'da yashirish **yetarli emas** — CV ichida kontakt bor. Roziliksiz asl CV ochilmaydi | §10 |
| Follow-up bosqichlari: `contacted` → `interviewed` → `done` | `INTERNAL → INVITED → CONSENTED/DECLINED → SHARED → INTERVIEW → OFFERED → STARTED`. "Suhbat bo'ldi" ≠ "taklif berildi" ≠ "ish boshladi" | §3, §8 |
| Kadens qattiq 2/5/7 kun | Sozlanadigan bo'lsin; 2/5/7 — boshlang'ich **taklif**, qotirilgan qiymat emas | §11 |
| `Vacancy.status` = draft/published/**closed**/archived | `closed` = *yakunlangan*, `private` emas. Ko'rinish (PUBLIC/PRIVATE) lifecycle statusdan **ajratiladi** | §7 |
| Link ochilishi → `Lead.status = viewing` | Ochilish faqat *kirish hodisasi*; u aniq HR shaxsining ko'rganini tasdiqlamaydi | §10 |
| `Vacancy.company_name` — oddiy CharField | Vakansiya `Company`ga FK bilan bog'lanadi | §7 |

---

## 4. Qotirilgan qarorlar

### 4.1. Ilgari qotirilgan (loyiha boshidan)

1. PII (ism, telefon) tashqi AI modeliga uzatilmaydi
2. 3 kanal: web (talaba), admin panel, Telegram bot
3. 3 til: UZ / RU / EN, tarjima kalitlari orqali
4. Yagona til shkalasi — CEFR (`CEFR_RANK` saralash formulasida)
5. Hujjat tasdiqlash: AI baho + xodim yakuniy qarori
6. Parol autentifikatsiyasi (OTP butunlay olib tashlangan)
7. Login lockout kaliti = identifikator + IP (faqat identifikator bo'yicha qulflash DoS berardi)
8. Bot chatiga parol hech qachon kirmaydi

### 4.2. 2026-09-18 da qotirilgan (shu sessiya muhokamasi)

| # | Qaror | Sabab |
|---|---|---|
| **A** | **Bot — asosiy kanal.** Talaba to'liq botda ro'yxatdan o'tadi | Foydalanuvchi qarori |
| **B** | Botda pochta **kod** bilan tasdiqlanadi (havola emas) | Havola web'ga olib chiqadi va "bot asosiy"ni buzadi |
| **C** | `telegram_id` faqat **kod tasdiqlangandan keyin** bog'lanadi | Aks holda begona odam istalgan `@turin.uz` pochtani kiritib o'z Telegramini band qiladi |
| **D** | Botda parol **so'ralmaydi** → bot orqali o'tgan talabada `password_hash = NULL` | Parol chat tarixida qoladi |
| **E** | Parol **o'rnatish** va **tiklash** — bitta mexanizm, web'da boshlanadi, **botda tasdiqlanadi** | D qarori parolsiz hisob yaratadi; web'ga kirish uchun parol o'rnatish kerak — bu tiklash oqimining o'zi |
| **F** | Telegram bog'lanmagan hisob uchun **pochta zaxira yo'li** qoladi | Aks holda Telegramini yo'qotgan talaba butunlay qulflanib qoladi |
| **G** | Web'dan ro'yxatdan o'tish **qoladi**, lekin Telegram bog'lanmaguncha profil "to'liq emas" | Bildirishnoma va parol tiklash Telegramsiz ishlamaydi |
| **H** | Reyestr (HEMIS) **yo'q** — barcha profil ma'lumoti talaba o'zi aytgan gap | Foydalanuvchi tasdiqladi: "student haqida hech qanday ma'lumot yo'q" |
| **I** | Har bir tasdiqlanadigan maydonda `verified_by` / `verified_at`; korxonaga **faqat tasdiqlangan** ma'lumot ketadi | H dan kelib chiqadi + reja §10, §12 |
| **J** | Anketa **bosqichma-bosqich**: ro'yxatdan o'tishda ~6 majburiy savol, qolgani "profil to'liqligi %" bilan | Botda 18 savol = yarmi tashlab ketadi (referens ham shunday qilgan) |
| **K** | So'rovnoma ro'yxatdan o'tish javoblaridan **avtomatik yaratiladi** | Foydalanuvchi qarori |
| **L** | Ko'p tilni saqlash — `student_languages` jadvali (`language_level` bitta maydoni yetarli emas) | H/§4 "barchasini yig'amiz" |

### 4.3. Bosqich 2 dan oldin qotirilgan (2026-09-18, xavf tahlilidan keyin)

Bosqich 2 kodini yozishdan oldin integratsiya nuqtalari va xavflar xaritalandi
(4 mustaqil qidiruv + qarshi tekshiruvchi). Quyidagi qarorlar shu tahlildan
chiqdi — har biri aniq xavfni yopadi.

| # | Qaror | Qanday xavfni yopadi |
|---|---|---|
| **M** | Ro'yxatdan o'tishda **7** majburiy savol — **GPA ham kiradi** | `students.current_gpa` `NOT NULL`, va saralash filtri `current_gpa >= min_gpa` bilan solishtiradi. GPA `NULL` bo'lsa SQL'da `NULL >= 3.0` → NULL, ya'ni talaba har bir saralashdan **jimgina** chiqib qoladi. Bitta qo'shimcha savol jim chiqarib tashlashdan arzon |
| **N** | Bot orqali ro'yxatdan o'tish **mavjud qatorga hech qachon yozmaydi**. Pochta allaqachon band bo'lsa bot **yangi hisob bilan bir xil** matnni qaytaradi va kod YUBORMAYDI | Ikki narsa: (a) mavjud hisobni egallash yo'li yopiladi, (b) "band" va "yuborildi" javoblari farq qilsa bu **pochta mavjudligini oshkor qiluvchi orakul** bo'ladi. Mavjud hisobni Telegramga bog'lash — web→bot deep-link yo'li (o'zgarmaydi) |
| **O** | 6 xonali kod **(pochta + telegram_id) juftligiga bog'lanadi** — Redis kaliti ikkalasini ham o'z ichiga oladi | Kod 10⁶ makonda. Agar kalit faqat koddan iborat bo'lsa, hujumchi `000000..999999` ni sinab **istalgan** kutayotgan kodga tushadi va o'zi mo'ljallamagan hisobni oladi. Juftlikka bog'lanish qurbonning pochtasiga ketgan kodni **boshqa Telegram** hisobidan ishlatishni ham to'xtatadi |
| **P** | Urinish hisoblagichi ham **(pochta + telegram_id)** juftligida. Limitga yetganda kutayotgan kod **O'CHIRILMAYDI** | "Limitda kodni o'chir" mantig'i teskari DoS berardi: qurbonning pochtasini biladigan hujumchi 5 marta xato kiritib kodni o'ldiradi va buni cheksiz takrorlaydi. Juftlik kaliti hujumchining urinishlarini **o'z juftligiga** yozadi, qurbonga tegmaydi |
| **Q** | `/auth/password/confirm` `user.telegram_id == body.telegram_id` ni tekshiradi | `require_bot_service` bot **jarayonini** autentifikatsiya qiladi, foydalanuvchini aniqlamaydi. Tekshiruvsiz token callback'da sayohat qilgani uchun uni **ko'rgan har qanday** telegram_id ishlatib olardi |
| **R** | Xodim arizani **o'ziga** olishi `REQUEST_REVIEW` bilan, servis `assigned_to` ni majburan chaqiruvchining id'siga qo'yadi. **Boshqa odamga** tayinlash — `STAFF_TASK_ASSIGN` (rahbar) | Matritsada `REQUEST_REVIEW` officer'da, `STAFF_TASK_ASSIGN` rahbarda. Aks holda navbatni ko'radigan officer undan ariza ola olmaydi — va bu "matritsani jimgina kengaytirish" bilan hal qilinardi, aynan `permissions.py` oldini olish uchun yozilgan regressiya |
| **S** | `NotificationChannel.PLATFORM` bu bosqich doirasidan **tashqarida** — faqat TELEGRAM + EMAIL. Drenaj ishchisi PLATFORM qatorini yuborishga urinmaydi | PLATFORM uchun jadval, endpoint va o'quvchi yo'q. Navbatga qo'yilsa qator `PENDING` da turib, har tikda qayta urinib `FAILED` ga aylanardi — va buni hech kim ko'rmasdi |

### 4.4. Bosqich 3 da qotirilgan (2026-09-18) — tashqi AI siyosati

Reja §9 "tashqi AI'ga yuborish siyosati" bandi shu yerda yopiladi.

| # | Qaror | Qanday xavfni yopadi |
|---|---|---|
| **T** | Tashqi modelga vakansiya **MAZMUNI** ketadi, **ATRIBUTSIYASI** ketmaydi. `mask_job_context` korxona nomini (`company` maydoni **va** sarlavha/tavsif ichidagi nom) neytral belgiga almashtiradi, tavsifdagi aloqa ma'lumotlarini `scrub_text` bilan redaktsiya qiladi. Uchala yo'l — embedding, LLM saralash, skill-gap — shu bitta funksiyadan o'tadi | Siyosat **asimmetrik** edi: talaba tomoni `mask_student_profile` + anon token bilan niqoblangan, vakansiya tomoni esa korxona nomini va to'liq tavsifni o'z holicha yuborardi. Yopiq vakansiya qo'riqchisi buni **qoplamaydi** — ochiq vakansiyaning korxona nomi ham tashqariga chiqardi, chunki qo'riqchi kimga ko'rsatishni hal qiladi, tashqariga nima ketishini emas |

**Nega "yopiq vakansiya embeddingi umuman hisoblanmasin" EMAS:**

1. Yopiq vakansiya — bandlik markazining asosiy ishi (korxona ochiq e'lon
   bermaydi, nomzod so'raydi). AI saralashni o'sha yerda o'chirish funksiyani
   eng kerakli joyda o'ldiradi.
2. Ochiq va yopiq vakansiya uchun **ikki xil matn retsepti** bitta pgvector
   indeksida taqqoslanmaydigan ikki vektor to'plamini berardi — ball xatosiz,
   logsiz siljirdi. Bu `reembed.py` ogohlantiradigan xato sinfining o'zi.

**Nega "faqat sarlavha + talablar yuborilsin" ham EMAS:** bu ham ikkinchi
retsept, ya'ni yuqoridagi 2-band; qolaversa tavsif semantik signalning katta
qismini tashiydi.

**QOLGAN XAVF (kod yopmaydi, ochiq yozilgan):** niqob **to'liq nomni** tutadi
(registrga sezgir emas, bo'shliqqa bardoshli), lekin xodim tavsifda korxonani
boshqa nom bilan atasa (qisqartma, brend, "biz" bilan tanishtirish) matn
tashqariga chiqadi. Bo'lakli evristika **ataylab qo'shilmagan**: "Data Group"
korxonasida `data` so'zini qirqish embeddingdan eng muhim kasbiy atamani
o'chirardi. Bu chegara `test_m13.py::test_mask_company_does_not_scrub_partial_tokens`
bilan qulflangan — "yaxshilash" niyatida kelgan odam avval shu savolga javob
berishi kerak: moslashtirish sifati qancha pasayadi?

**Operatsion talab:** `_job_text` o'zgardi, ya'ni deploydan keyin
`python scripts/reembed.py` yuritilishi **SHART** — aks holda eski (korxona
nomi bilan qurilgan) va yangi vektorlar bitta indeksda aralashadi.

---

### 4.5. Bosqich 4 da qotirilgan (2026-09-19) — rozilik

| # | Qaror | Qanday xavfni yopadi |
|---|---|---|
| **U** | Rozilik DOIRASI ikki xil: **vakansiya** (`job_id` to'lgan) faqat shu vakansiya uchun; **korxona** (`job_id IS NULL`) shu korxonaning har qanday vakansiyasi uchun. Vakansiya doirasidagi rozilik boshqa vakansiyani QOPLAMAYDI | Aks holda talaba ko'rgan bitta lavozimga rozi bo'lib, o'zi ko'rmagan boshqa lavozimlarga ham "rozi" bo'lib qolardi |
| **V** | `allowed_fields` KORXONAGA KETADIGAN hujjatni boshqaradi (`filter_for_employer`). Standart to'plamda `match_score` va `ai_reasoning` **YO'Q** | Ikki sabab: (a) ular AI ning ichki bahosi, xodim tasdiqlagan ma'lumot emas (qaror I); (b) korxona "X bo'yicha kuchsiz" degan izohni o'qisa talabaga zarar yetadi va u bunga rozilik bermagan. `allowed_fields` hech qayerda o'qilmasa, rozilik dekoratsiya bo'lib qolardi |
| **W** | Dosyega rozilik yo'q nomzod KIRMAYDI; butun so'rov rad etilmaydi, chiqarilganlar soni javob sarlavhasi (`X-TTPU-Excluded-No-Consent`) va auditda. Hech kim qolmasa — **409**, 404 emas | Xodim 10 nomzod tanlab 3 tasi javob bermagan bo'lsa qolgan 7 tasi bilan ishlashi kerak. "404 saralangan nomzod yo'q" esa xodimni yolg'on yo'lga solardi: u saralashni qayta ishga tushirardi, sabab esa boshqa |
| **X** | A'zolik huquq BERMAYDI. `share()` rozilikni QAYTA o'qiydi, nomzodlik holatiga ishonmaydi | Reja §8 talabi. Talaba rozilik berib keyin bekor qilgan bo'lishi mumkin, nomzodlik esa `CONSENTED` da qolib ketardi — "bir marta tekshirgandim" mantig'i aynan shu yerda buziladi |
| **Y** | Bekor qilish KEYINGI kirishni to'xtatadi; allaqachon ko'rilgan/yuklab olingan nusxa uchun kafolat **BERILMAYDI** va bu matn UI'da ham, botda ham ko'rsatiladi | Reja §8 shuni aniq talab qiladi. Yumshoq yozilsa talaba "o'chirildi" deb tushunardi |
| **Z** | Vakansiyasiz ro'yxatda rozilik so'rash **bloklanadi** (409) | Nomzodlik bo'lmasa talabaning javob beradigan joyi yo'q: xabar keladi, "roziman" tugmasi esa paydo bo'lmaydi. Javob berilmaydigan xabar yubormaymiz (Bosqich 3 dagi "erishib bo'lmaydigan ruxsat" xatosining aynan o'zi) |

**Rozilikni faqat talabaning O'ZI beradi.** Xodim uchun yozish endpointi yo'q;
kanal (`web`/`bot`) va IP dalil sifatida saqlanadi. `text_version` — talaba
aynan qaysi matnga rozi bo'lgani; matn o'zgarsa eski rozilik yangi matnni
qoplamaydi.

**10-savol (§10) yopildi:** korxonaga ko'rsatiladigan maydonlar ro'yxati —
standart to'plam `consent_service.DEFAULT_ALLOWED_FIELDS` (ism, talaba ID,
yo'nalish, GPA, bitiruv yili, til darajasi, tasdiqlangan ko'nikmalar). Biznes
keyinroq maydonlarni o'zgartirsa, mexanizm tayyor: `allowed_fields` har
rozilikda alohida saqlanadi va hujjat shunga qarab quriladi.

---

### 4.6. Bosqich 5 da qotirilgan (2026-09-19) — yetkazish va natija

| # | Qaror | Qanday xavfni yopadi |
|---|---|---|
| **AA** | Outbox qatorlari **BITTADAN** olinadi va har biri ALOHIDA tranzaksiyada commit qilinadi | Ilgari 50 qator bitta tranzaksiyada edi (docstring esa teskarisini yozardi). SMTP sekin javob bersa 30 qator 450s oladi, Celery `task_time_limit=300` da taskni o'ldiradi, commit bajarilmaydi → yetkazilgan xabarlarning qaydi rollback bo'lib, talaba xabarni HAR TIKDA qayta oladi va `attempts` hech qachon o'smaydi |
| **AB** | Har qator `try/except` ichida; kutilmagan istisno qatorga yoziladi | `_deliver` ning birinchi amali `str.format` — shablonda `{company}` bor-u payload'da yo'q bo'lsa `KeyError`. Himoyasiz tsiklda bitta zaharli qator BUTUN navbatni abadiy bloklardi (u `created_at` bo'yicha har safar birinchi olinardi) |
| **AC** | Kanal mavjudligi BITTA joyda (`_unavailable_channel`) va `attempts` ni oshirmaydi | `attempts` HAQIQIY yuborish urinishlarini sanaydi. Ilgari PLATFORM `attempts=0` bilan skip bo'lardi, bog'lanmagan Telegram esa 6 marta urinib `FAILED` bo'lardi — bir xil hodisa (kanal yo'q), ikki xil hisob, va monitoringda "provayder ishlamadi" bilan aralashardi |
| **AD** | `SendResult` (`bool` emas): `message_id`, haqiqiy `error`, `ambiguous`. `__bool__` aniqlangan | Reja §9 `provider message ID` va `error` ni saqlashni talab qiladi; ikkisi ham tashlanardi. `__bool__` bo'lmasa dataclass har doim rost bo'lib, mavjud `if not sent:` chaqiruvlari jimgina teskari ishlardi |
| **AE** | Noaniq yetkazish (`timeout`, uzilish) `last_error` MATNIGA `NOANIQ` prefiksi bilan yoziladi | `ambiguous` DB ustuni emas; saqlanmasa yo'qolardi. SMTP xatni DATA bosqichida qabul qilib javobda uzilsa xat YETKAZILGAN bo'ladi — operator sababini bilmasa uchinchi nusxani qo'lda yuborardi |
| **AF** | Nomzodlik o'tishlari YAGONA jadvalda (`candidacy_service.NORMAL`); jadvaldan chetga chiqish = "bosqich o'tkazib yuborish" va SABAB majburiy | Ketma-ketlik hech qayerda yozilmagan edi: uchta o'tish uchta funksiyada uchta shaklda tekshirilardi, to'rtinchi joy hech narsa tekshirmasdi — `DECLINED` dan `SHARED` ga o'tib ketish mumkin edi. Reja §8 "o'tkazib yuborish" tushunchasini talab qiladi, u esa faqat xarita bo'lganda aniqlanadi |
| **AG** | `STARTED` uchun korxona, lavozim va sana MAJBURIY; kelajakdagi sana RAD ETILADI; yakunlangan nomzodlik o'zgartirilmaydi | Yarim to'ldirilgan "ish boshladi" hisobotda son bo'lib turadi-yu, korxona kesimida ko'rsatilmaydi. "Boshlaydi" va "boshladi" — boshqa narsalar (reja §3 ning "yuborildi/o'qildi" qoidasi bilan bir xil mantiq) |
| **AH** | `STARTED` qaydi `EmploymentSurvey(status=EMPLOYED, source=PLACEMENT, recorded_by=<xodim>)` yozadi | Busiz ish boshlagan talaba so'rovnomasida `SEEKING` bo'lib qolardi va xodim uni YANGI ro'yxatlarga qo'shib yurardi. Reja §12 dagi "o'zi bildirgan / markaz tasdiqlagan" ajratmasi shu bilan ta'minlanadi |
| **AI** | Dosye = TAQDIM ETILGAN ro'yxatning rasmiy ko'rinishi (holat `SHARED` va undan keyingilar) | Ilgari `ai_shortlisted_at` yetarli edi: AI saralagan, lekin talabaga hech narsa aytilmagan `INTERNAL` nomzod PDF'ga tushardi. Eksport `status_event` yozmaydi va xabar yubormaydi (ataylab — taqdim etish `share()` da), ya'ni ma'lumot korxonaga ketardi-yu, tizimda izi ham, talabada xabari ham bo'lmasdi |

**Migratsiya 0007** — `applications` jadvalida birorta CHECK yo'q edi. Uchtasi
qo'shildi: `shared_at` majburiyligi (taqdim etilgan holatda),
`STARTED` to'liqligi, va `outcome_source` qiymatlari
(`STAFF`/`STUDENT`/`EMPLOYER`). Backfill CHECKdan OLDIN yuritiladi.

**Bilib qabul qilingan qarz:** reja §9 `PLATFORM` kanalini talab qiladi,
qaror S esa uni doiradan chiqargan. Ikkisi hali kelishtirilmagan — yoki in-app
o'quvchi qo'shiladi, yoki qaror S reja bilan moslashtiriladi. Kod izohlari
ikkalasini ham aniq yozadi, ya'ni bu yashirin emas.

---

### 4.7. Bosqich 6 da qotirilgan (2026-09-20) — korxona havolasi

| # | Qaror | Qanday xavfni yopadi |
|---|---|---|
| **AJ** | Har amal (ko'rish/yuklab olish/qiziqish) to'rt tekshiruvdan o'tadi va uchtasi (a'zolik + taqdim etish + JORIY rozilik) `candidate_access()` da — BITTA joyda | Bir marta tekshirib "keyin ishonaverish" eng xavfli naqsh bo'lardi: talaba roziligini bekor qilgandan keyin ham havola ishlab turardi. Uchta yo'lga uchta nusxa yozilsa, to'rtinchi yo'l qo'shilganda biri unutiladi |
| **AK** | Hujjat **ilova orqali oqib o'tadi**, presigned URL BERILMAYDI | Bir marta berilgan presigned havola rozilik bekor qilingandan keyin ham 15 daqiqa ishlaydi — reja §10 ning "har amal joriy rozilikni qayta tekshirsin" va "fayllar public storage orqali chetlab o'tilmasin" bandlarini buzadi |
| **AL** | Hujjat uchun UCH shart: rozilikda aniq sanab o'tilgan + AYNAN shu talabaga tegishli + **xodim tasdiqlagan** (`AI_VERIFIED` VA `verified_by IS NOT NULL`) | `AI_VERIFIED` o'zi yetarli emas: AI avtomatik tasdiqlaganda `verified_by` bo'sh qoladi, qaror I esa korxonaga faqat xodim tasdiqlagan ma'lumot borishini talab qiladi. "Tegishlilik" sharti esa `document_id` almashtirishni to'sadi — rozilikka boshqa talabaning ID'si yozilgan bo'lsa ham ochilmaydi |
| **AM** | Korxonaga rad etish sababi AYTILMAYDI — hammasi bir xil 404. Aniq sabab FAQAT jurnalda | Sabablar ajratilsa korxona "bu talaba ro'yxatda bor, lekin roziligi yo'q" degan ma'lumotni olardi — bu ham ma'lumot va u korxonaga tegishli emas |
| **AN** | Xom token bazada, auditda va xodim javobida YO'Q — faqat SHA-256 xeshi va 12-belgili prefiks. Token faqat yaratish/rotatsiya javobida, bir marta | Reja §10: "tokenni log/auditga xom ko'rinishda yozma". Prefiks havolalarni ajratish uchun yetarli, tiklash uchun emas |
| **AO** | Muddati o'tgan/bekor qilingan havola — **410**, mavjud bo'lmagani — **404** | Farqdan xavf yo'q: tokenni ko'rgan odam uni allaqachon biladi. Buning o'rniga korxona nima qilishini aniq biladi — yangi havola so'rash |
| **AP** | Faol havolalar soni cheklangan (standart 3) | Cheksiz bo'lsa rotatsiyaning ma'nosi qolmaydi: eski havolalar ham ishlab turardi |
| **AQ** | `EmployerViewOut.disclaimer` — **majburiy maydon**, olib tashlab bo'lmaydi | Reja §10: "link tokeni mavjudligi korxonani autentifikatsiya qilgan degani emas" va "jurnal aniq HR shaxsining ko'rganini tasdiqlamaydi". Majburiy maydon bo'lmasa hisobot yozadigan odam osongina teskari talqin qilardi |
| **AR** | Qiziqish bildirish nomzodlik HOLATINI o'zgartirmaydi — faqat jurnal va xodimga xabar | Bosqichni qo'lda xodim qayd etadi (reja §9). Aks holda tashqi tomon tizimning biznes holatini boshqarib ketardi |
| **AS** | Korxona sahifasi — server tomonda HTML, `html.escape` bilan. Yangi bog'liqlik (Jinja2) ham, uchinchi frontend ham qo'shilmaydi | Bitta sahifa uchun build/deploy/CI qo'shish ortiqcha. Escaping YAGONA himoya bo'lgani uchun test bilan qulflangan (`<script>`, `<img onerror>`) |

**Hujjatlar birinchi relizda ochilmaydi va bu ATAYLAB:** v1 rozilik matni
faqat profil maydonlarini qoplaydi, ya'ni `allowed_document_ids` bo'sh
bo'ladi. Reja §10: "Birinchi relizda roziliksiz asl CV'ni ochma". Mexanizm
tirik va sinalgan — rozilikka hujjat ID'si yozilsa ochiladi.

---

### 4.8. Bosqich 8 da qotirilgan (2026-09-20) — hisobotlar

| # | Qaror | Qanday xavfni yopadi |
|---|---|---|
| **AT** | Konversiya bosqichlari `status_events` dan o'qiladi, joriy holatdan EMAS | Bosqich 5 da bosqichni o'tkazib yuborish joriy qilingan. Joriy holatni tartib bo'yicha solishtirsak, suhbatsiz taklif olgan nomzod "suhbatdan o'tgan" deb sanalardi va suhbat konversiyasi SOXTA oshardi |
| **AU** | Konversiya — KOGORTA: denominator shu oraliqda TAKLIF qilingan nomzodliklar, keyingi bosqichlar ayni shu to'plam bo'yicha | "Har bosqichni o'z sanasi bilan sanash" foizlarni ma'nosiz qilardi: yanvarda taklif qilingan 100 kishi va martda ishni boshlagan 5 kishi BOSHQA odamlar |
| **AV** | `date_field` va `denominator` javob PAYLOADIDA qaytadi; UI ularni har hisobot ostida, CSV esa fayl boshida ko'rsatadi | Reja §12 hujjatlashtirishni talab qiladi, lekin sonlarni ko'rgan odam hujjatni o'qimaydi. Fayl esa dashboarddan ajralib pochta orqali sayohat qiladi — tushuntirish u bilan birga ketishi kerak |
| **AW** | Korxonalar hisobotida HAR USTUN o'z sanasini ishlatadi va `denominator` ularni foiz sifatida solishtirmaslikni aniq aytadi | Martda taqdim etilgan nomzod may oyida ishni boshlashi mumkin. Bitta sana bilan filtrlasak "may hisobotida ish boshlagan 0" chiqardi — hodisa bo'lgan, boshqa oyda |
| **AX** | Nol denominatorli foiz — `None`, `0` EMAS. UI `—` ko'rsatadi | `0%` "konversiya nol" degan YOLG'ON o'qiladi; aslida o'lchash uchun ma'lumot yo'q |
| **AY** | Noyob talaba / nomzodlik / hodisa — UCHTA ALOHIDA o'lcham | Reja §12 qabul mezoni: bir talabani ikki ro'yxatga qo'shish noyob talaba sonini oshirmaydi. Bitta "jami" son bu savolga javob bermaydi |
| **AZ** | Eksport DASHBOARD funksiyalarini chaqiradi, alohida SQL yozmaydi; ruxsat ham BIR XIL bog'liqlik (`REPORT_READ`) | Ikkinchi so'rov yozilsa ikkisi jimgina bir-biridan uzoqlashardi (reja §12 "eksport dashboard bilan mos"). Alohida "eksport ruxsati" esa matritsani ikki joyda yashatardi |
| **BA** | Hisobotlar FAQAT AGREGAT — PII yo'q | Reja §12 "ichki izoh/shaxsiy ma'lumot ruxsatsiz chiqmasin" talabi shu bilan ta'minlanadi: chiqadigan narsa yo'q. Nomzod ro'yxati alohida, `CANDIDATE_READ` bilan |
| **BB** | CSV (UTF-8 BOM), `.xlsx` uchun yangi bog'liqlik qo'shilmadi | BOM'siz Excel o'zbek/kirill harflarini buzadi. Ko'p varaqli formatli kitob kerak bo'lsa openpyxl o'sha paytda qo'shiladi |

**Qolgan chegara (javobda `caveat` sifatida):** 0005 migratsiyasi eski
nomzodliklar uchun `status_events` yozmagan, ya'ni ular konversiyada "taklif
qilingan, keyingi bosqichga yetmagan" bo'lib ko'rinadi.

---

### 4.9. Bosqich 7 da qotirilgan (2026-09-20) — avtomatik kuzatuv

| # | Qaror | Qanday xavfni yopadi |
|---|---|---|
| **BC** | `FollowUpStage` → `CandidacyStatus` ANIQ xaritalash (`STAGE_TO_STATUS`) | Ikki enum bir xil bosqichni ikki xil nom bilan ataydi (`OFFER` vs `OFFERED`), ya'ni tabiiy ko'rinadigan `CandidacyStatus(stage.value)` `ValueError` beradi. `CONTACT` uchun juftlik umuman yo'q |
| **BD** | `CONTACT` nomzodlik holatini O'ZGARTIRMAYDI | Aloqa biznes bosqichi emas, tekshiruv. "Korxona qo'ng'iroq qildi" degan holat yo'q va bo'lishi ham kerak emas |
| **BE** | «Ishni boshladim» javobi holatni O'ZGARTIRMAYDI — xodimga vazifa yaratadi | `STARTED` uchun korxona, lavozim va sana SHART (0007 CHECK, qaror AG). Talaba tugmasi ularni bera olmaydi: avtomatik yozsak DB cheklovida yiqilardi yoki hisobotda "qayerda ishlaydi" savoliga javob bermaydigan son bo'lardi |
| **BF** | Kuzatuv savoli OUTBOX orqali ketadi; outbox `buttons` ustuni bilan kengaytirildi (0008) | Chetlab o'tish osonroq bo'lardi, lekin reja §9 ning butun ishonchlilik apparatini yo'qotardi: tranzaksion yozuv, dedup, retry/backoff, `provider_message_id`. DB rollback bo'lsa xabar ketib qolardi |
| **BG** | Tugmalar matn KALITI bilan saqlanadi; pochtada tugma yo'q va bu yetkazishni buzmaydi — web yo'li bor (`/followups/pending`) | Telegram bog'lanmagan talaba savolni pochtadan oladi. Web yo'li bo'lmasa u javob bera olmasdi — Bosqich 3 va 6 da tuzatilgan "erishib bo'lmaydigan" xatoning aynan o'zi |
| **BH** | `last_answer`: `None` — javob YO'Q, `False` — «yo'q» javobi. Alohida rejalashtiriladi va UI'da uch xil ko'rinadi | Uchinchi xato `None` ni `False` deb talqin qilish bo'lardi: "talaba javob bermadi" ni "korxona aloqaga chiqmadi" deb yozib qo'yish |
| **BI** | Har savol YANGI `question_token` bilan; javob berilgach token O'CHIRILADI | Reja §11: "Eski tugma yangi bosqichni o'zgartirmasin". Token xodim vazifani qo'lga olganda va vazifa to'xtatilganda ham bekor qilinadi |
| **BJ** | To'xtatish ilgagi UCH joyda: terminal holat, talaba rad etishi, va `send_question` ning o'zi | Ikki qatlam ataylab: ilgak bitta joyda unutilsa savol baribir ketmaydi. Aks holda rad etilgan nomzoddan "ishni boshladingizmi?" deb so'rab turardi |
| **BK** | Intervallar SOZLAMADA (`"2,5,7"`), buzuq qiymat standartga QAYTADI | Reja 2/5/7 ni TAKLIF qiladi va "ko'r-ko'rona bog'lama" deydi — biznes tasdiqlagach `.env` da o'zgaradi. Bo'sh ro'yxat jim nosozlik berardi: kuzatuv umuman yurmasdi va buni hech kim sezmasdi |
| **BL** | Savol yuborish va YETKAZISH ajratilgan: `tick-followups` navbatga qo'yadi, `drain-outbox` yetkazadi | Kuzatuv shu bilan reja §9 kafolatlaridan foydalanadi. Bitta taskda qilsak retry/backoff qayta yozilishi kerak bo'lardi |

**Test izolyatsiyasi darsi:** `share()` kuzatuv yaratgani uchun to'rt
testning tozalash funksiyasi `followup_tasks → applications` RESTRICT da
yiqildi, hisobot testlari esa boshqa testlarning "bugungi" ma'lumotini
sanab qoldi. Hisobot testlari endi O'ZIGA XOS tarixiy oynada ishlaydi
(`created_at` ham aniq belgilanadi), worker testlari esa tikning agregat
sonlari emas, O'Z vazifasi holatini tekshiradi.

---

### 4.10. Bosqich 9 da qotirilgan (2026-09-20) — mustahkamlash

| # | Qaror | Qanday xavfni yopadi |
|---|---|---|
| **BM** | `users.token_version` + JWT `tv` da'vosi; parol o'zgartirish/tiklash versiyani OSHIRADI | JWT'da `jti` ham, versiya ham yo'q edi: parol o'zgartirilgach eski tokenlar muddati tugagunicha ISHLARDI. Telefon o'g'irlangan talaba "parolni o'zgartirdim, endi xavfsiz" deb o'ylardi, o'g'ri esa kirishда davom etardi |
| **BN** | Versiya `!=` bilan solishtiriladi, `<` bilan EMAS | `<` bo'lsa qo'lda yasalgan katta `tv` bilan token abadiy amal qilardi |
| **BO** | `tv` yo'q (0009 dan oldingi) tokenlar versiya 0 da ISHLAYDI | Aks holda migratsiya barcha foydalanuvchini bir vaqtda tashqariga chiqarib yuborardi |
| **BP** | CV'dan chiqarilgan `emails`/`phones` SAQLANMAYDI | Ular butun kodda hech qayerda o'qilmaydi, lekin `DocumentOut` da chiqardi — ya'ni aloqa ma'lumoti rozilik doirasidan TASHQARIDA, JSONB ichida ikkinchi nusxa bo'lib yotardi |
| **BQ** | Uchta mezon (`ats_score`, `person_match`, `authenticity`) `_criteria` da ALOHIDA | Qaror funksiyasi ularni alohida KIRISH sifatida olardi, lekin natija bitta status + bitta sababga yig'ilardi: ism mos kelmagan hujjatda tekshiruvchi ATS ballini ko'rmasdi |
| **BR** | CV'da `person_match` — `None` ("tekshirilmadi"), `False` EMAS | CV'ni talabaning o'zi yuklaydi va ism har xil yozilishi mumkin. `False` hisobotda "shaxsga tegishli emas" degan YOLG'ON signal bo'lardi |
| **BS** | `GET /admin/ops/health` — `FAILED`/tiqilib qolgan/noaniq qatorlar va kechikkan vazifalar KO'RINADI (`AUDIT_READ`) | Ilgari ularni faqat worker logida ko'rish mumkin edi: xodim "Rozilik so'raldi: 10 ta" deb ko'rib, bir hafta kutib, keyin "talabalar javob bermayapti" deb korxonaga aytardi |
| **BT** | Ops javobida `meaning` maydoni MAJBURIY: "SENT = provayder qabul qildi, talaba o'qidi EMAS" | Bu noto'g'ri talqin aynan monitoring panelida oson bo'lardi |
| **BU** | Fon saralash (`?background=true`) + holat endpointi; sinqron yo'l STANDART | Nomzodlar ko'p bo'lsa sinxron yo'l HTTP timeout'ga urilardi — eng yomon holat: xodim xato ko'radi, natija esa bazaga yozilgan |
| **BV** | Celery `PENDING` ning IKKI ma'nosi javobda ochiq yozilgan | "Navbatda" va "bunday task yo'q" ni Celery ajratmaydi; yozilmasa xodim mavjud bo'lmagan task'ni abadiy kutardi |

**Tuzatilgan SOXTA DA'VO:** `pii_masker` docstringi "scrub_text CV matnini
Gemini'ga yuborishdan oldin redaktsiya qiladi" deb yozardi — aslida
`scrub_text` CV yo'liga hech qachon qo'llanilmaydi va qo'llanishi ham
mumkin emas (parsing vazifasining o'zi hujjatni o'qish). Izoh o'rniga
hujjat/sertifikat uchun HAQIQIY siyosat yozildi (reja §13).

### 4.11. Reja §14 da qotirilgan (2026-09-20) — yakuniy tekshiruvlar

Reja §14 uchta bandni qoplanmagan qoldirgan edi. Ularni yopish uchun
qilingan qarorlar:

| # | Qaror | Qanday xavfni yopadi |
|---|---|---|
| **BW** | Testlar TASHQI AI'ga chiqmaydi: `conftest.py` `get_ai_provider` ni BARCHA chaqiruv joylarida soxta provayderga almashtiradi | `.env` da haqiqiy kalit bor edi va `_safe_embed` har profil/vakansiya saqlashda HAQIQIY chaqiruv qilardi: `429 RESOURCE_EXHAUSTED` kuzatildi. `_safe_embed` xatoni YUTADI, ya'ni test YIQILMASDI — natija kvotaga qarab jimgina o'zgarardi (to'plam 12.6s ga tushdi) |
| **BX** | Fabrika emas, NOM almashtiriladi (`monkeypatch.setattr(module, "get_ai_provider", ...)`) | Modullar `from ... import get_ai_provider` bilan nomni O'ZIGA ko'chirib olgan — faqat fabrikani patch qilish HECH NARSA qilmasdi va buni sezish qiyin edi |
| **BY** | Drift qo'riqchisi: `get_ai_provider` ni import qilgan modul `AI_CALL_SITES` da bo'lishi SHART (ikki tomonlama tekshiruv) | Yangi modul ro'yxatga tushmasa testlarda jimgina tarmoqqa chiqib ketardi. Eskirgan yozuv esa `raising=True` bilan yiqilardi — ikkisi ham tekshiriladi |
| **BZ** | Outbox uchun ALOHIDA parallel-worker testi | `SKIP LOCKED` kuzatuv vazifalari uchun tekshirilgan, outbox uchun YO'Q edi — aynan outbox talabaga xabar yuboradi, ya'ni dublikat u yerda KO'RINADI |
| **CA** | Kanalga publish yo'li qo'riqchi bilan BIRGA qo'shildi | Reja §7 mezoni ("yopiq vakansiya kanalga publish qilinmaydi") yo'lning o'zi bo'lmagani uchun TEKSHIRILMASDI. Keyin qo'shilgan qo'riqchi kechikadi: publish oldin ishga tushib ketadi |
| **CB** | Qo'riqchi UCH qatlamda: servis (409), `ck_jobs_private_not_posted` CHECK, matn umuman qurilmasligi | Servis tekshiruvi kodni o'zgartirgan har kim uchun ishonchli emas; CHECK esa har qanday yo'l (yangi endpoint, qo'lda SQL, migratsiya) bilan yozilgan qatorni rad etadi |
| **CC** | PRIVATE uchun 409, 404 EMAS | Xodim vakansiyani ko'rish huquqiga EGA (u shu yerga yetib keldi), faqat AMAL man qilingan. 404 bergan bo'lsak, u vakansiya o'chib ketgan deb o'ylab qayta yaratishga urinardi. Bu `jobs` endpointlaridagi "404-never-403" qoidasidan FARQ QILADI — u yerda maqsad mavjudlik orakulini yopish edi, bu yerda esa mavjudlik allaqachon ma'lum |
| **CD** | `channel_message_id` + `channel_posted_at` — publish IDEMPOTENT | Ikkinchi post talabalarga bir vakansiyani ikki marta ko'rsatadi va biri eskirganda (muddat o'zgarsa) qaysi biri haqiqiy ekani bilinmaydi |
| **CE** | Noaniq/xato natijada ustun BO'SH qoladi | Aks holda hech joylanmagan vakansiya "joylangan" bo'lib qolardi va uni qayta joylashning yo'li yo'q edi. CHEGARA: xodim qayta bosganda TAKROR post ketishi mumkin — shuning uchun `ambiguous` natija unga MATN bilan aytiladi |
| **CF** | 200 kelib `message_id` o'qilmasa ustunga `"?"` yoziladi | Bo'sh qoldirsak xodim qayta bosib TAKROR post yuborardi; "joylandi, ID yo'q" — haqiqatga eng yaqin yozuv |
| **CG** | Faqat `ACTIVE` joylanadi (DRAFT/CLOSED/ARCHIVED — 409) | Yopilgan vakansiyaga ariza kelsa, talaba javob kutib qoladi va hech kim javob bermaydi |
| **CH** | Kanal sozlanmagan bo'lsa **503**, jim "OK" EMAS | Jim muvaffaqiyat eng yomon variant: xodim e'lon ketdi deb o'ylab, talabalarning arizasini kutib o'tirardi |
| **CI** | Kanal posti BITTA tilda (UZ) | Kanalning o'zi bitta: bir postni uch tilda yuborsak kanal uch barobar shovqinli bo'ladi, uch alohida kanal esa hozir yo'q. Talaba batafsilini O'Z TILIDA botda/portalda ko'radi |
| **CJ** | Kanal postida korxona nomi KO'RINADI (`mask_company` QO'LLANMAYDI) | Qaror T tashqi AI uchun: maqsad — vakansiyani korxonaga bog'lab qo'ymaslik. Kanal posti esa ommaviy e'lon: korxona nomi e'lonning MA'NOSI |
| **CK** | Alohida `JOB_PUBLISH` ruxsati QO'SHILMADI — `JOB_WRITE` ishlatiladi | Matritsada u `JOB_WRITE` bilan AYNAN bir xil rollarga tushardi, ya'ni farqi yo'q yangi tushuncha bo'lardi |
| **CL** | `channel_*` maydonlari `JobStaffOut` da, `JobOut` da YO'Q | Talaba lentasida ma'no bermaydi, lekin bo'sh maydon "joylanmagan" degan signal berardi |

**O'ZIMNING TEST XATOSI (qulflandi):** `_Recorder` da `result or
SendResult.sent("777")` yozganman — `SendResult.__bool__` `ok` ni
qaytaradi, ya'ni MUVAFFAQIYATSIZ natija jimgina almashtirilib, test har
doim "yuborildi" yo'lini sinardi. `is None` ga o'zgartirildi. Bu aynan
o'zim loyihalagan `__bool__` qulayligining teskari tomoni.

---

### 4.12. Ochiq qarzlar yopilishida qotirilgan (2026-09-20)

| # | Qaror | Qanday xavfni yopadi |
|---|---|---|
| **CM** | Korxona havolasiga tezlik cheklovi (60/daqiqa), ROUTER darajasida | Havola qo'lga tushsa (forward qilingan xat, skrinshot) cheksiz so'rash mumkin edi: har so'rov PII qaytaradi, butun ro'yxatni skreyp qilish bir daqiqada tugardi. Endpoint darajasida bo'lsa keyin qo'shilgan yo'l cheklovsiz qolardi |
| **CN** | Redis'siz cheklov OCHIQ qoladi (fail-open), lekin LOGGA yoziladi | Cheklov xavfsizlik nazorati emas, suiiste'molni sekinlashtirish vositasi. Redis hiqichoq tutgani uchun korxonani ro'yxatdan mahrum qilish zarari kattaroq. Jim qolmasligi uchun ogohlantirish yoziladi |
| **CO** | Redis kalitiga tokenning faqat BOSHLANG'ICH 12 belgisi | Butun token parolga teng va Redis dumpi/loglarida qolib ketmasligi kerak. Prefiks esa bazada ham ochiq saqlanadi (havolani identifikatsiyalash uchun) |
| **CP** | IP bo'yicha ALOHIDA cheklov YO'Q | Bir korxonaning butun ofisi bitta NAT ortida bo'lishi mumkin va ular bir-birini bloklab qo'yardi. Nishon — havola, IP emas |
| **CQ** | Qat'iy oyna (fixed window), sirpanuvchi emas | Bitta `INCR` + bitta `EXPIRE`. Oyna chetida limit ikki barobar o'tishi mumkin — maqsad aniq kvota emas, SKREYPNI to'xtatish. Token-bucket Lua skript talab qilardi va bu maqsadga foyda bermaydi |
| **CR** | `EXPIRE` faqat BIRINCHI urinishda (`n == 1`) | Har urinishda chaqirilsa oyna cheksiz uzayib, chegara hech qachon tiklanmasdi |
| **CS** | Kechikkan xodim vazifasi ESKALATSIYA qiladi (outbox orqali) | Ilgari kechikkan vazifa faqat navbatda va `ops/health` da ko'rinardi: kimdir o'zi qarab ko'rmaguncha hech narsa bo'lmasdi. Kuzatuv oqimining maqsadi "talaba javob bermadi, xodim qo'lga oladi" bo'lgani uchun bu oxirgi bo'g'in yetishmayotgan edi |
| **CT** | EGASIZ vazifa RAHBARLARGA eskalatsiya qiladi | `flag_for_staff` egasini vakansiyadan oladi va topilmasa `None` qoldiradi. Aynan shu vazifalar eng ko'p e'tibor talab qiladi, chunki ularni kutayotgan aniq odam yo'q — eskalatsiyasiz ular abadiy navbatda qolardi |
| **CU** | `dedup_key` da vazifa + OLUVCHI; kunlik takroriy eslatma YO'Q | Har tikda yangi xabar bo'lsa xodim ularni o'qishni to'xtatadi va keyingi haqiqiy eslatma ham e'tiborsiz qolardi |
| **CV** | Ilova ichidagi bildirishnoma = OUTBOX USTIDAGI KO'RINISH, alohida kanal emas | Alohida `PLATFORM` qatori har `enqueue` joyida (20+) "platformaga ham yozamizmi?" qarorini takrorlashi kerak bo'lardi va bittasi unutilsa foydalanuvchi xabarni ilovada ko'rmasdi; `dedup_key` ham ikkiga bo'linib "bitta hodisa — bitta xabar" qoidasi buzilardi |
| **CW** | Ro'yxat YETKAZILMAGAN qatorlarni ham ko'rsatadi (`SKIPPED`/`FAILED`/`PENDING`) | Eng muhim qismi: faqat `SENT` ni ko'rsatsak, ro'yxat aynan kerak bo'lgan paytda (Telegram bog'lanmagan, pochta rad etgan) BO'SH bo'lardi |
| **CX** | `PLATFORM` enum qiymati SAQLANADI va MA'NOLI: "faqat ilovada, yuborish kerak emas" | Qiymatni PG enumdan olib tashlash tipni qayta qurishni talab qiladi va foyda bermaydi. Qaror S (o'quvchi yo'q) endi eskirgan — 0011 o'quvchini qo'shdi |
| **CY** | `PLATFORM` ZAXIRA kanal sifatida ishlatilmaydi | Push YO'Q: foydalanuvchi ilovani o'zi ochmaguncha xabarni ko'rmaydi. Muddatli xabar (kuzatuv savoli, rozilik so'rovi) uchun TELEGRAM yoki EMAIL kerak |
| **CZ** | Render BITTA joyda (`outbox_service.render`) — worker ham, ro'yxat ham | Ikki joyda alohida yozilsa ajralib ketardi: `t()` ning kalit qaytarish xatti-harakati faqat bittasida qo'riqlanib, ikkinchisida foydalanuvchiga `notify.foo` xom kaliti ko'rinardi |
| **DA** | Matn QATORDAGI til bilan emas, FOYDALANUVCHI tilida renderlanadi | Foydalanuvchi profil tilini o'zgartirgan bo'lishi mumkin; ro'yxat esa HOZIR o'qilmoqda |
| **DB** | `read_at` yetkazishdan MUSTAQIL | "Yuborildi" va "o'qildi" boshqa narsalar (reja §9). `read_at` foydalanuvchi ILOVADA ko'rganini bildiradi, xabarni umuman o'qiganini emas |
| **DC** | `mark_read` da `recipient_user_id` sharti MAJBURIY; topilmasa 0 qaytadi, xato emas | Aks holda boshqa odamning bildirishnomasini ID bilan o'qilgan qilib qo'yish mumkin bo'lardi (IDOR). Xato qaytarish "mavjud emas" va "boshqa odamning" farqini oshkor qilardi |
| **DD** | `template_key` va `payload` javobda CHIQMAYDI | Payload ichida ichki identifikatorlar bo'lishi mumkin va mijozga kerak emas |
| **DE** | Bildirishnoma bandi RUXSAT talab qilmaydi (admin navda `perm: ""`) | Ruxsat matritsasi ROLLARGA tegishli, bu esa EGALIKKA: har kim faqat o'zining xabarini ko'radi. Yangi `Perm` qo'shsak u barcha rollarga berilishi kerak bo'lardi, ya'ni ma'nosiz tushuncha |
| **DF** | Frontendda tip nomi `AppNotification` | `Notification` DOM'da GLOBAL tip. Shu nomni ishlatsak `const n: Notification = ...` jimgina DOM tipini olib, maydonlar mos kelmasligini kompilyator ko'rsatmasdi |

---

### 4.13. Ko'zdan kechirishda tuzatilgan (2026-09-20)

Qarzlar yopilgandan KEYINGI ko'zdan kechirish. Uchtasi shu sessiyada
o'zim yozgan koddagi nuqson.

| # | Qaror | Qanday xavfni yopadi |
|---|---|---|
| **DG** | "Eskalatsiya yuborildi" holati `followup_tasks.escalated_at` da (0012), outbox `dedup_key` ida EMAS | Outbox — NAVBAT, arxiv emas. Jadval cheksiz o'sadi va bir kun tozalash (retention) kerak bo'ladi; tozalash kunida esa BARCHA eski kechikkan vazifa qayta eskalatsiya qilib, bir necha yuz xabar bir tikda ketardi. Holatni navbatda saqlash mumkin emas |
| **DH** | Eskalatsiya so'rovi CHEKLANGAN (`_ESCALATE_BATCH`) va qator-ba-qator commit | Ilgari barcha kechikkan vazifa BITTA tranzaksiyada, cheklovsiz ko'rilardi (+ har biri uchun `db.get(User)`). Bu kodning o'z qoidasiga (`notification_tasks` docstringi) teskari edi |
| **DI** | Cheklov FAQAT `escalated_at` bilan xavfsiz | Ustunsiz cheklov qo'ysak, allaqachon eskalatsiya qilingan qatorlar birinchi N o'rinni ABADIY egallab, keyingilari hech qachon navbatga kelmasdi (starvation) |
| **DJ** | `flag_for_staff` `escalated_at` ni `NULL` ga QAYTARADI | Vazifa qayta belgilansa (yangi bosqich, yangi sabab) yangi eskalatsiya kerak — aks holda bir marta xabar ketgan vazifa keyin hech qachon eslatma bermasdi |
| **DK** | Oluvchi topilmasa ham `escalated_at` yoziladi | Aks holda shu vazifa har tikda birinchi bo'lib olinib navbatni BLOKLARDI. Jimgina yo'qolmaydi: `ops/health` dagi `unassigned` sonida turadi va log ogohlantiradi |
| **DL** | `ops/health` da `escalation_stuck` (`STUCK_AFTER` bilan) | Beat o'chgan yoki tik xato bilan tushayotgan bo'lsa xodimlar eslatma OLMAYDI va buni boshqa hech narsa aytmaydi. `STUCK_AFTER` kerak: bir tik oynasi ichidagi normal kechikish shovqin bo'lmasin (`due_but_not_sent` bilan bir xil naqsh) |
| **DM** | "Telegramga yuborilmadi" maslahati FAQAT `channel === TELEGRAM` da | `PLATFORM` qatori ham `SKIPPED` bo'ladi (yuborish kerak emas). Kanalni tekshirmasak foydalanuvchiga YOLG'ON maslahat chiqardi: u botni bog'lab ham hech narsa o'zgarmasdi |
| **DN** | O'qilmaganlar soni nav YORLIQIDA, nishon (badge) emas | Navigatsiya IKKI joyda renderlanadi (desktop rail + mobil panel) — nishon uchun ikki joyni o'zgartirish kerak bo'lardi. Yorliq esa `useNavItems` da bir marta quriladi. Sonsiz Telegramsiz foydalanuvchi yangi xabar borligini BILMAYDI, ya'ni `unreadCount` o'lik kod bo'lib qolardi |
| **DO** | Frontend manba qo'riqchilari — `scripts/check-guards.mjs`, ikkala build'da | Backend konteyneri faqat `backend/` ni mount qiladi, ya'ni `tests/` frontend manbasini o'qiy olmaydi; frontend uchun test freymvorki esa yo'q va bitta tekshiruv uchun uni kiritish ortiqcha. `check-locales.mjs` naqshi qayta ishlatildi |

**TUZATILGAN YOLG'ON IZOH:** `_escalate_overdue` da "holat `ops/health` da
ko'rinadi (kechikkan, lekin eskalatsiya qilingan)" deb yozganman — o'sha
paytda `ops/health` eskalatsiya holatini KO'RSATMASDI. Izoh mavjud
`unassigned` maydoniga ishora qiladigan qilib tuzatildi va yetishmayotgan
`escalation_stuck` maydoni qo'shildi (DL).

---

### 4.14. Brauzer sinovida tuzatilgan (2026-09-20)

Stack ko'tarilib, admin va talaba paneli HAQIQIY FOYDALANUVCHI sifatida
bosib chiqildi (korxona havolasi ham). Topilgan nuqsonlarning HECH BIRI
250 testda tutilmagan edi.

| # | Qaror | Qanday xavfni yopadi |
|---|---|---|
| **DP** | `get_or_create_draft` da `student.id` ROLLBACKDAN OLDIN mahalliy o'zgaruvchiga olinadi | `db.rollback()` sessiyadagi obyektlarni EXPIRE qiladi; keyingi `student.id` murojaati SINXRON lazy load bo'lib `MissingGreenlet` beradi. Ya'ni poygani tutish uchun yozilgan `except IntegrityError` bloki O'ZI yiqilib 500 qaytarardi. Bir turdagi 5 parallel so'rovdan 3 tasi 500 |
| **DQ** | `request_service` ning BARCHA yozuv yo'llari `_return_fresh` orqali qaytaradi | `updated_at` da `onupdate=func.now()`: UPDATE dan keyin maydon EXPIRED bo'ladi va FastAPI javobni sxemaga o'girayotganda SINXRON SELECT qiladi -> `MissingGreenlet` -> 500. Beshta yo'l zararlangan edi (`save_draft`, `submit`, `close`, `staff_review`, `assign_to_self`) — ya'ni BUTUN ariza funksiyasi, talaba ham, xodim ham |
| **DR** | Xato SERVISDA emas, SERIALIZATSIYADA chiqadi — shuning uchun regressiya testi HTTP orqali | Mavjud testlar servisni to'g'ridan-to'g'ri chaqiradi va atributni async kontekstda o'qiydi; lazy load muvaffaqiyatli ishlaydi va xato KO'RINMAYDI. Aynan shu sababli 250 test bu nuqsonni o'tkazib yuborgan |
| **DS** | Talaba formasi: server qoralamasi kelganda foydalanuvchi yozganini YOZIB YUBORMAYDI (`dirtyRef`) | `openDraft` asinxron: talaba turni almashtirib, javob kelguncha yozishga kirishadi. Shartsiz `setForm` esa yozganini JIM o'chirardi — brauzerda takrorlandi: "MEN YOZGAN MATN" iz qoldirmay yo'qoldi |
| **DT** | `useRef`, `useState` EMAS | State bo'lsa effekt yopilmasi o'zi ishga tushgan renderdagi ESKI qiymatni ko'rardi va tekshiruv hech narsa qilmasdi. Tur o'zgarganda ref TOZALANADI — boshqa tur = boshqa ariza, uning qoralamasi yuklanishi kerak |
| **DU** | Korxona sahifasidagi BARCHA matn `Accept-Language` bo'yicha (yorliqlar ham) | Yorliqlar qattiq O'ZBEKCHA edi, ogohlantirish esa tarjima qilinardi — natijada inglizcha brauzerda ARALASH TILLI sahifa. Bu TASHQI yuz: korxona uchun "tizim buzuq" degan taassurot |
| **DV** | `ops_service.recent_errors` sharti `last_error IS NOT NULL` (holatga qaramay) | Ilgari faqat `FAILED`/`SKIPPED` olinardi va XATO BERGAN, LEKIN QAYTA URINAYOTGAN qatorlar ko'rinmasdi: SMTP sozlanmagan, 3 xabar har urinishda yiqiladi, panel esa "Hammasi joyida" deydi — chunki ular `FAILED` ham emas (urinishlar tugamagan), `stuck` ham emas (bir soat o'tmagan). Shart SODDALASHDI ham: `FAILED`/`SKIPPED` da `last_error` har doim bor |
| **DW** | `needs_attention` ga qayta urinayotgan xatolar QO'SHILMADI | Bitta o'tkinchi xato uchun signal berish panelni shovqinli qiladi. Ko'rinish (ro'yxat) va SIGNAL (son) ataylab ajratilgan |
| **DX** | Talabaga ko'rinadigan holatlar TARJIMA qilinadi (`request.status.*`, `doc.status.*`) | `Applications.tsx` da bu qoida yozilgan ("xom enum talabaga ma'no bermaydi"), lekin `Requests.tsx` va `Documents.tsx` da tushib qolgan edi: talabaga `SUBMITTED`, `NEEDS_REVIEW` deb ko'rinardi |

**BRAUZER SINOVIDA TASDIQLANGAN QARORLAR** (kod emas, dalil): CV'dan
chiqarilgan `emails`/`phones` HUJJAT AUDITIDA bo'sh ko'rindi (qaror BP);
`_criteria` alohida blok bo'lib chiqdi (BQ); CV'da `person_match: null`
(BR); yopiq vakansiya talaba lentasida YO'Q (§7 mezoni); yopiq
vakansiyada "Kanalga joylash" tugmasi YO'Q va kanal sozlanmaganda 503
sabab bilan (CA, CH); takroriy ariza 409 va dublikat yo'q (§6 mezoni);
rozilik doirasi ISHLADI — talaba vakansiya uchun rozilik berdi va u
ro'yxatda "rozilik bor" bo'lib tanildi (U); korxona sahifasi faqat
rozilik berilgan maydonlarni ko'rsatdi va hujjatlar YO'Q sababini aytdi
(V, AL); ilova ichidagi bildirishnoma YETKAZILMAGAN xabarni ko'rsatdi —
SMTP yo'q bo'lgani uchun aynan shu holat yuz berdi (CW).

---

### 4.15. Tuzatish rejasi bajarilishida qotirilgan (2026-09-20)

`docs/tuzatish-rejasi.md` ning yettita bandi bajarildi. Reja ikki joyda
QAROR talab qilardi; tanlangan variantlar va sabablari:

| # | Qaror | Qanday xavfni yopadi |
|---|---|---|
| **DY** | Bildirishnoma payloadida i18n KALITI (`@request.type.JOB`), `render()` uni O'QISH PAYTIDA tarjima qiladi | Uch variantdan shu tanlandi. (a) turni matndan olib tashlash ma'lumot yo'qotardi; (b) har tur uchun shablon 27 kalit va yangi tur qo'shilsa yana 9 ta. (c) esa qaror DA ni saqlaydi (matn o'quvchining HOZIRGI tilida) va enum ko'taradigan BARCHA payloadni bir marta yopadi |
| **DZ** | `@` prefiksi ATAYLAB | Korxona nomi yoki lavozim tasodifan kalit deb talqin qilinmasligi kerak; hech bir haqiqiy nom `@` bilan boshlanmaydi |
| **EA** | Mavjud bo'lmagan `@kalit` — render MUVAFFAQIYATSIZ (`None`) | Xom `request.type.YOQ` ni foydalanuvchiga ko'rsatgandan ko'ra xato deb qayd etish yaxshi: qator xato bilan belgilanadi va operator `ops/health` da ko'radi. Shablon kaliti bilan AYNI qattiqlik |
| **EB** | Har enum qiymati uchun kalit borligini test tekshiradi | Qo'shilgan zahoti ish berdi: `FollowUpStage.DONE` uchun kalit yozilmagan edi va test uni TUTDI. Busiz xabar jimgina yetkazilmasdan qolardi |
| **EC** | Markdown uchun MINIMAL renderer, kutubxona emas | `react-markdown` + `rehype-sanitize` ikki yangi bog'liqlik; loyihada markdown boshqa joyda ishlatilmaydi. Renderer REACT ELEMENTLARINI quradi, HTML satrini EMAS — `dangerouslySetInnerHTML` yo'q, ya'ni model javobi qanday bo'lsa ham XSS yuzasi TUG'ILMAYDI |
| **ED** | Javob SHAKLI promptda cheklanadi (jadval/havola/kod bloki yo'q) | Renderni kattalashtirish o'rniga kirishni cheklash arzon: qo'llab-quvvatlanmagan sintaksis talabaga xom ko'rinardi |
| **EE** | `applied` — KO'RUVCHINING holati, `JobOut` da | `FORBIDDEN_FOR_STUDENT` ga zid emas: u vakansiyaning YASHIRIN xossalari haqida (`visibility`, `owner_id`), bu esa talabaning o'zi haqida. Test boshqa talabada `false` ekanini qulflaydi |
| **EF** | Qator darajasidagi xato holati (`rowErr`) | Bitta umumiy `err` bilan ro'yxatdagi tugmaning xatosi yuqoridagi formada chiqardi va uzun ro'yxatda ko'rinmasdi |
| **EG** | Korxona havolasining TO'LIQ URL'ini SERVER quradi | Admin paneli API bilan boshqa originda ishlaydi, ya'ni frontend `window.location.origin` bilan taxmin qilsa XATO manzil chiqadi. Yo'l `_EMPLOYER_PATH` da bitta joyda — `url` va `url_path` ajralib ketmasin |
| **EH** | Qoralama: web `GET` (yaratmaydi), bot `POST` (yaratadi) | O'qish DB'ga yozmasligi kerak. Bot uchun yaratish TO'G'RI: u yerda talaba anketani ATAYLAB boshlaydi. Shu sababli bot kodiga tegilmadi |
| **EI** | `find_open_draft` tahrirlanmaydigan holat uchun 409 beradi va `get_or_create_draft` SHU funksiyani chaqiradi | Qoida ikki joyda ajralib ketmasin: `SUBMITTED` arizada bo'sh forma ko'rsatish talabani chalg'itardi |

**REJA YOZILGANDA KO'RINMAGAN UCHTA TUZOQ** (bajarish paytida topildi):

1. **Marshrut tartibi.** `GET /me/{request_id}` yangi `GET /me/draft/{type}`
   dan OLDIN e'lon qilingan edi. FastAPI e'lon tartibida solishtiradi, ya'ni
   `/me/draft/JOB` detal marshrutiga tushib "draft" ni UUID deb o'qishga
   urinardi va **422** qaytardi. Tartib to'g'rilandi va test bilan qulflandi.

2. **Yuborish tugmasi `!draftId` bilan bloklangan edi.** `GET` `null`
   qaytarsa `draftId` `null` qolib, tugma ABADIY o'chiq bo'lardi — ya'ni
   §6 tuzatishi arizani umuman yubormas qilib qo'yardi. Gate olib tashlandi
   (`submit` qoralamani o'zi yaratadi), `draftId` holati esa o'lik kod
   bo'lib qolgani uchun butunlay o'chirildi.

3. **"Botda boshlangan ariza" eslatmasi `form.interests` ga bog'langan edi**
   — ya'ni talaba matnni O'ZI yozganda ham chiqib, YOLG'ON gapirardi. Endi
   `fromDraft` (server qoralama qaytardimi) bilan.

Yo'l-yo'lakay: bildirishnoma ro'yxati til o'zgarganda QAYTA so'raladi
(`[i18n.language]`) — matn serverda renderlangani uchun avval eski tilda
qolib ketardi.

---

### 4.16. Oxirgi ochiq bandlarda qotirilgan (2026-09-20)

| # | Qaror | Qanday xavfni yopadi |
|---|---|---|
| **EJ** | Saralash foizi `_score_candidates` dan chiqadi (`on_progress`) | VAQT aynan shu yerda ketadi — har nomzod uchun bitta LLM chaqirig'i. Boshqa joydan o'lchash soxta progress bo'lardi |
| **EK** | XATO bergan nomzod ham sanaladi (`finally` da) | Aks holda foiz 100% ga hech qachon yetmasdi va xodim saralash tugamagan deb o'ylardi. AI bir nomzodda yiqilishi KUTILGAN holat (`skipped_no_ai` shuning uchun bor) |
| **EL** | Progress yozilmasa saralash DAVOM etadi (istisno yutiladi va logga yoziladi) | Progress — QULAYLIK, natija emas. Natija backend'i vaqtincha yo'q bo'lsa saralash to'xtamasligi kerak |
| **EM** | Foiz SERVERDA hisoblanadi (`percent`), mijozda emas | Mijoz `done/total` ni o'zi bo'lsa nolga bo'lish (nomzod topilmasa `total=0`) va yakunlashni turlicha ko'rsatish xatolari paydo bo'lardi |
| **EN** | Admin UI endi FON rejimidan foydalanadi | Fon rejimi va holat endpointi API'da bor edi, lekin UI SINXRON yo'ldan yurardi — ya'ni foizni hech kim ko'rmasdi va nomzodlar ko'p bo'lganda HTTP timeout xavfi qolardi. Qaror BU ga zid emas: API'da sinxron STANDART, UI esa ataylab fon rejimini tanlaydi |
| **EO** | UI kuzatishi CHEKLANGAN (1.5s × 240 = 6 daqiqa), keyin "hali davom etmoqda" deydi | Worker o'chgan bo'lsa brauzer abadiy so'rov yuborardi. Saralash fon jarayonda davom etaveradi — shuning uchun xabar "tugamadi" emas, "keyinroq yangilang" |
| **EP** | Tozalash — SKRIPT, beat ishi EMAS | Audit va kirish jurnallarini o'chirish TASHKILOT qarori (saqlash muddati, huquqiy talab). Beat ishi ularni hech kim so'ramasdan o'chirardi |
| **EQ** | Quruq ish (dry-run) STANDART, `--apply` bilan o'chadi | O'chirish qaytarilmaydi. Operator avval NECHTA qator tegishli ekanini ko'rishi kerak |
| **ER** | `--audit-days` uchun standart qiymat YO'Q | Standart bo'lsa kimdir bilmasdan ishga tushirib, audit dalilini yo'q qilardi |
| **ES** | Outboxdan FAQAT yakuniy holatlar o'chadi; `PENDING` TEGILMAYDI | `PENDING` — tirik navbat. O'chirilsa yetkazilmagan xabar JIMGINA yo'qolardi: talaba hech narsa olmaydi va buni hech kim bilmaydi |
| **ET** | `status_events` TOZALANMAYDI va sabab operatorga HAR ISHGA TUSHIRISHDA aytiladi | Konversiya hisoboti kogortani aynan shu jadvaldan hisoblaydi (joriy holatdan emas). Eski qatorlarni o'chirish o'tgan yil ko'rsatkichini bugun boshqa qilib qo'yardi va buni hech narsa aytmasdi. Jim qoldirilsa operator uni "unutilgan" deb o'ylab o'zi o'chirardi |

---

### 4.17. Ikkinchi brauzer sinovida qotirilgan (2026-09-20)

| # | Qaror | Qanday xavfni yopadi |
|---|---|---|
| **EU** | Onboarding formasi `employment_status` ni SO'RAYDI (6 variant) | Backend uni MAJBURIY deb talab qiladi (so'rovnoma javobi — qaror K), forma esa yubormasdi: HAR BIR yangi talaba 422 olardi va profilni tugata olmasdi. Web orqali ro'yxatdan o'tish BLOKLANGAN edi |
| **EV** | `EMPLOYED`/`SELF_EMPLOYED` da korxona+lavozim, `SEEKING` da maqsad SHARTLI so'raladi | "Band" deb belgilangan, lekin qayerda ishlayotgani yozilmagan talaba hisobotda tasdiqlanmagan bandlik bo'lib turardi |
| **EW** | Standart holat — `SEEKING` | Platformaning maqsadi shu; bo'sh qoldirilsa 422 qaytardi. Talaba boshqasini tanlashi mumkin |
| **EX** | `detailToText()` — 422 javobidagi OBYEKTLAR MASSIVINI o'qiladigan matnga o'giradi | FastAPI validatsiya xatosida `detail` massiv bo'ladi; `String(detail)` esa `[object Object]` beradi. Bu IKKALA ilovaning BARCHA formalariga tegishli edi va aynan shu EU nuqsonini YASHIRGAN edi |
| **EY** | Maydon nomlari texnik holda ko'rsatiladi (`employment_status: Field required`) | FastAPI xabarlarini tarjima qilish bu qatlamning ishi emas, lekin QAYSI maydon ekani ko'rinishi `[object Object]` dan beqiyos yaxshi |
| **EZ** | Korxona yo'lidagi xatolar brauzer uchun HTML sahifa bo'lib qaytadi | Muvaffaqiyatli javob `Accept: text/html` da sahifa chizardi, xato esa JSON — ya'ni bekor qilingan havolani ochgan korxona xodimi `{"detail":...}` blobini ko'rardi. Bu mahsulotning ENG TASHQI yuzasi |
| **FA** | Handler FAQAT `/employer/` prefiksiga tegishli | Talaba/xodim ilovasi `Accept` da `text/html` ham yuboradi — butun API'ga qo'llasak, UI xato javobini JSON sifatida o'qiy olmasdi |
| **FB** | Xato matni HAR IKKI javob turi uchun tarjima qilinadi (`@kalit`) | Faqat HTML uchun tarjima qilinganda API mijozi xom `@employer.link_revoked` kalitini olardi — men kiritgan regressiya, darhol tutildi |
| **FC** | `ELIGIBLE_POOL` ga o'tishda talaba XABAR OLADI | Yuborilgan xabar "Ko'rib chiqilgach xabar beramiz" deb VA'DA qiladi; ilgari faqat `NEEDS_INFO` va `CLOSED` xabar yuborardi, ya'ni navbatga olingan talaba hech narsa olmasdi va xodim yozgan javob o'qilmasdan turardi |
| **FD** | `IN_REVIEW` ATAYLAB jim qoladi | Oraliq holat, talabadan harakat talab qilmaydi; har o'tishda xabar yuborish navbatni shovqinga aylantirardi |
| **FE** | Qo'riqchilar ILOVAGA bog'lanadi (`apps: ["student"]`) | `OnboardingBody` faqat talaba ilovasida bor; ilovaga bog'lanmasa qo'riqchi adminda yolg'on yiqilardi. Sanoq ham o'tkazib yuborilganlarni hisoblamaydi |
| **FF** | Sxema tomonini BACKEND testi, forma tomonini JS QO'RIQCHISI tekshiradi | Backend konteyneri frontend manbasini ko'rmaydi (`/student` yo'q). Ikki yarim bir-birini qoplaydi: sxemaga yangi majburiy maydon qo'shilsa Python testi, formadan tushib qolsa JS qo'riqchisi yiqiladi |
| **FG** | Rozilik doirasi KORXONA + VAKANSIYA juftligi bo'yicha mos keladi | Vakansiyaning `company_id` maydoni tahrirlanadi: talaba A ga rozilik bergach vakansiya B ga o'tkazilsa, faqat `job_id` solishtiruvchi shart eski rozilikni B uchun ham kuchda deb hisoblardi va dosye talaba rozi bo'lmagan tashkilotga chiqardi |
| **FH** | Kuchdagi rozilik bo'lsa vakansiyaning korxonasi ALMASHTIRILMAYDI (409) | O'qishdagi tekshiruv ma'lumotni chiqarmaydi, lekin xodim buni "roziliklar sababsiz yo'qoldi" deb ko'rardi. Yechim yo'li — yangi korxona uchun yangi vakansiya |
| **FI** | Korxona tokeni loglarda `***` bilan maskalanadi (nginx `map` + uvicorn filtri) | Token PAROLSIZ kirish kaliti; log fayllari devops, jurnal yig'gich va zaxira nusxalar orqali kengroq o'qiladi. Yo'lning qolgani saqlanadi — diagnostika yo'qolmasin |
| **FJ** | Xodim bera oladigan holat o'tishlari JADVAL bilan cheklanadi (`_TRANSITIONS`) | Tekshiruvsiz yopilgan ariza `IN_REVIEW` ga qaytarilganda `closed_at` eski qiymatda qolardi: hisobot "yopilgan", navbat "ochiq" deb ko'rsatardi — bir ariza ikki haqiqatga ega bo'lardi |
| **FK** | Qayta ochishning YAGONA yo'li `CLOSED -> IN_REVIEW`, izlar tozalanadi | To'g'ridan-to'g'ri `ELIGIBLE_POOL` ga sakrash ko'rib chiqishni o'tkazib yuborardi. Shu turda boshqa ochiq ariza bo'lsa 409 (qismli UNIQUE indeksi buzilib 500 bermasin) |
| **FL** | A'zolik so'rovida `removed_at IS NULL` FILTRI so'rovda bo'ladi | Chiqarib qayta qo'shilgan talabada ikki qator bo'ladi va `scalar_one_or_none()` portlardi. `uq_list_member_active` yetarli emas: u ikki FAOL qatorni taqiqlaydi, "olib tashlangan + faol" juftligi esa qonuniy |
| **FM** | Veb qoralamasi AVTOMATIK emas, TUGMA bilan saqlanadi | Forma ochilishi DB'ga yozmasligi kerak (bo'sh qatorlar paydo bo'lardi); har tugma bosilishida so'rov yuborish talaba bilmagan holda qator ochardi. Saqlash — ongli amal |
| **FN** | Hujjatlarni ULASHISHNI TALABA tanlaydi, standart — BO'SH | `allowed_document_ids` ustuni bor va korxona yo'li uni tekshiradi, lekin uni HECH KIM to'ldirmasdi: hujjat ulashish yo'li o'lik edi. Rozilik berish bilan "CV'mni ham bering" degani BIR XIL EMAS (reja §10) |
| **FO** | Tanlash sharti korxona yo'li bilan BIR XIL: `AI_VERIFIED` + xodim tasdig'i | Ikki joyda ikki xil shart bo'lsa, talaba tanlay oladigan, lekin korxona ocha olmaydigan hujjat paydo bo'lardi. Yaroqsiz hujjat tanlansa 422 — jimgina tashlab ketilmaydi |
| **FP** | Talabaning hujjatlari ariza TAFSILOTIDA ko'rinadi, navbatda emas | Xodim CV'ni umuman ko'rmasdi (hujjat alohida navbatda yotardi) va "qiziqishlar" matniga qarab qaror qabul qilardi. Navbatda esa har qator uchun presigned havola yasash keraksiz sekinlik |
| **FQ** | Hujjat tugmasi ID emas, RO'YXAT INDEKSINI olib yuradi | Telegram `callback_data` uchun 64 BAYT chek qo'yadi va undan oshgan tugmani BUTUN xabar bilan rad etadi. `cdoc:<candidacy UUID>:<document UUID>` 78 bayt edi — ya'ni ulashadigan hujjati BOR talabaga klaviatura umuman yuborilmasdi |
| **FR** | Holat yo'qolsa tugma JIMGINA o'tkazib yuborilmaydi | Ro'yxat FSM holatida (redis); redis restartidan keyin indeks hech narsani anglatmaydi. Talaba tugmani bosaverib, hech narsa o'zgarmaganini ko'rardi — endi "qayta oching" deyiladi |
| **FS** | Dinamik `callback_data` byudjeti TEST bilan qulflanadi | Mock testlar qisqa soxta ID ishlatardi ("CAND1") va cheklovni yashirib qo'ygan edi. Endi haqiqiy UUID/token uzunliklari sinaladi, manba esa ro'yxatga kiritilmagan yangi prefiks uchun skanerlanadi |
| **FT** | ATAYLAB yuborilgan bo'sh qiymat qoralamadan USTUN (`model_fields_set`) | `payload.X or draft.get(X)` sharti bo'sh qiymatni "yuborilmagan" bilan aralashtirardi: talaba izohni o'chirsa ham arizada eski izoh qayta paydo bo'lardi. Bot yo'li (maydon umuman yuborilmagan) qoralamadan olishda davom etadi |
| **FU** | Web faqat O'ZGARGAN maydonni yuboradi, bo'shatilganini HAM | Hamma maydonni shartsiz yuborish talaba orada BOTDA bergan javobni eskirgan bo'sh qiymat bilan bosib ketardi; teginilmagan bo'sh maydonni yuborish esa uni "so'raldi va o'tkazib yuborildi" deb belgilab, bot boshqa so'ramay qo'yardi |
| **FV** | HTML xato sahifasi asl sarlavhalarni SAQLAYDI, xavfsizlik sarlavhalari ustun | 429 javobidagi `Retry-After` yo'qolardi: korxona xodimi "keyinroq urinib ko'ring" matnini olib, QACHON ekanini bilmasdi; avtomatik mijoz esa darhol qayta urinib limitni yana urardi |
| **FW** | Hujjat tanlovi SESSIYA TOKENIGA bog'lanadi (`cdoc:<sid>:<idx>`, `cdok:<sid>`) | Talaba bir vaqtda ikki taklifni ocha oladi, tanlov holati esa bitta (FSM). Tokensiz: B uchun tanlangan hujjatlar A xabaridagi "Tasdiqlash" bilan A KORXONASIGA ulashilardi — talaba rozi bo'lmagan tashkilotga |
| **FX** | Nomzodlik SESSIYADAN olinadi, tugmadan emas | "Qaysi hujjatlar" va "qaysi taklif" bitta klaviatura chizilganda BIRGA yoziladi, ya'ni ajralib ketolmaydi. Tugma identifikatsiyasi `sid` orqali baribir tekshiriladi |
| **FY** | Sessiya mos kelmasa rozilik YOZILMAYDI | Ilgari bo'sh holatda ham rozilik ketaverardi (hujjatsiz): talaba tasdiqlaganini o'ylab, aslida hech qaysi hujjat ulashilmasdi va buni bilmasdi ham |
| **FZ** | Saqlash tugmasi O'ZGARISHGA qaraydi, formadagi qiymatga emas | Talaba hamma maydonni o'chirsa tugma o'chib qolar va eski qoralama serverda qolaverardi — qoralamani butunlay bo'shatib bo'lmasdi |
| **GA** | Embedding SO'ROV ICHIDA emas, NAVBATDA hisoblanadi (migratsiya 0013) | AI chaqiruvi tashqi tarmoq so'rovi (200-800 ms). Yozish yo'lida qolsa: eng tez saqlash ham AI qancha javob bersa shuncha kutadi, kutayotgan so'rov ishchini va DB ulanishini band qiladi, AI rate-limit bersa buni FOYDALANUVCHI ko'radi. O'lchov: 219 ms -> 12 ms |
| **GB** | Navbat DB'da (`embedding_stale_at`), redisda emas | Belgi ma'lumot bilan BIR tranzaksiyada yoziladi — navbat o'chsa yoki worker qayta ishga tushsa ham vazifa yo'qolmaydi. `notification_outbox` bilan bir xil dizayn |
| **GC** | Xato bo'lsa belgi TOZALANMAYDI, `now()` ga SURILADI | Tozalansa vektor abadiy yo'q bo'lardi; joyida qolsa zaharli qator har tikda birinchi bo'lib olinib, qolganlari navbatga kelmasdi (starvation) |
| **GD** | Eski vektor yangilanish muvaffaqiyatsiz bo'lsa SAQLANADI | Aks holda bio tahrirlagan talaba AI uzilishi paytida pgvector saralashidan butunlay tushib qolardi |
| **GE** | Saralash vazifasi eskirgan vektorni O'ZI tayyorlaydi | Xodim vakansiyani yaratib darhol saralashni bosishi mumkin; vektorsiz prefiltr GPA'ga tushib, sifat JIMGINA pasayardi. Saralash allaqachon fon vazifasi — AI chaqiruvi hech kimni kuttirmaydi |
| **GF** | Uvicorn KO'P ISHCHI bilan ishlaydi (`UVICORN_WORKERS`, standart 4) | Standart holda uvicorn bitta jarayon: serverda nechta yadro bo'lsa ham bittasi band bo'ladi (GIL). JSON serializatsiya va parol xeshlash o'sha yadroga tiqilardi |
| **GG** | DB havzasi ANIQ o'lchanadi (10 + 5, timeout 10 s, recycle 30 min) | SQLAlchemy standarti 5 + 10: 15 ta bir vaqtdagi so'rovdan keyin qolganlari havzada navbatga turadi va foydalanuvchi buni "sayt sekin" deb ko'radi, garchi DB bo'sh bo'lsa ham. Umumiy ulanish `max_connections` ichida: 4 × 15 = 60 |
| **GH** | Nginx upstream bilan KEEPALIVE ishlatadi | Har so'rov uchun yangi TCP ulanish — uchta paket va yangi port; yuqori yuklamada TIME_WAIT portlari tugaydi (ephemeral port exhaustion) |
| **GI** | `proxy_next_upstream` da `non_idempotent` YO'Q | POST qayta yuborilsa ikki marta bajarilishi mumkin (ariza, rozilik) — takroriy rozilik yozilishi xavfli |
| **GJ** | TLS — ishlaydigan konfiguratsiya, izohdagi namuna emas | Namunani yoqish uchun `location` bloklarini qo'lda nusxalash kerak edi va ikki nusxa vaqt o'tib bir-biridan uzoqlashardi. Endi umumiy qism `snippets/app.conf` da, TLS serveri esa `tls/*.conf` include'ida — fayl bo'lmasa ishga tushirish buzilmaydi |
| **GK** | HSTS'da `preload` YO'Q | Qaytarib bo'lmaydigan qadam: domen brauzer ro'yxatiga tushgach TLS buzilsa sayt butunlay ochilmay qoladi. Avval bir necha oy shu holda ishlatiladi |
| **GL** | TLSv1.2 QOLDIRILGAN | Faqat 1.3 talab qilinsa eski Android va ba'zi korporativ proksilar UMUMAN ulana olmaydi — korxona xodimi havolani ocholmasdi |
| **GM** | Thread havzasi 40 dan 64 ga (`THREADPOOL_SIZE`) | Havzani hujjat yuklash, parol xeshlash va SMTP bo'lishadi: sekin pochta serveri barcha slotlarni band qilsa hujjat yuklash ham to'xtardi |
| **GN** | ICHKI nomzodlik talabaning O'Z arizasi bilan BIRLASHADI | `apply` har qanday mavjud qatorni "allaqachon ariza topshirgansiz" deb 409 qilardi — `INTERNAL` ni ham. Bu YOLG'ON (talaba hech narsa topshirmagan) va OSHKORA (`INTERNAL` ning maqsadi — talaba bilmasligi, reja §3/§8). Qator saqlanadi: unda AI bahosi bor |
| **GO** | Birlashtirishda `status_events` ga hodisa YOZILADI | Voronka hisoboti bosqichlarni joriy holatdan emas, hodisalardan sanaydi — hodisasiz bu talaba "taklif qilingan" kogortasiga umuman tushmasdi |
| **GP** | Worker vaqt budjeti BUTUN task uchun, har bosqich uchun emas | Budjet `_drain` ning har chaqiruviga qo'yilgandi, ular esa ikkita: 2 × 180 = 360 s > Celery chegarasi 240 s. Task `SoftTimeLimitExceeded` bilan o'ldirilardi va navbat hech qachon to'liq bo'shamasdi |
| **GQ** | `idle_in_transaction_session_timeout` ULANGAN (60 s) | O'ldirilgan task tranzaksiyani ochiq qoldirdi va `FOR UPDATE` qulflari bilan butun tizimni 42 DAQIQA blokladi (API, worker, migratsiya). PostgreSQL bunday sessiyani o'zi uzishi kerak |
| **GR** | Ulanishda `application_name` beriladi | Bloklanish tahlilida `pg_stat_activity` dagi birinchi savol — "qaysi jarayon?". Nomsiz ulanishda bunga javob yo'q |
| **GS** | Pilot ko'rsatkichlari javobida `manba` maydoni bor, o'lchanmaganlar `noma_lum` | Reja qabul mezoni: "har raqam boshlang'ich yozuvlarga bog'langan; noma'lum natijalar alohida". Saralanmagan vakansiyani 0 deb sanash o'rtachani buzardi |
| **GT** | Zaxira/tiklash — SKRIPT, runbook buyruqlari emas | Zaxira hodisa paytida, shoshilib olinadi; bitta unutilgan bayroqni faqat TIKLASH kuni bilib qolasan. Runbookdagi `minio/mc` usuli tekshiruvda ishlamadi (obraz tortilmadi) — skript volume arxivini ishlatadi |
| **GU** | Koordinator ish joyi ALOHIDA router (`/admin/workbench`), `ops` ichida emas | `ops` — texnik holat paneli, `AUDIT_READ` (rahbar/texnik admin). Ish joyi esa koordinatorning kundalik ekrani va `REQUEST_REVIEW` bilan ishlaydi — arizalar navbati bilan bir xil ruxsat, chunki mazmuni ham o'sha ish |
| **GV** | Ish joyi BOSH SAHIFA bo'ldi (navigatsiyada birinchi) | Ilgari bosh sahifa `pipeline` edi — u HOLAT ko'rinishi, vazifa ro'yxati emas. Koordinator kirgach "bugun nima qilay?" degan savolga javob ko'rishi kerak |
| **GW** | Bo'sh bloklar ham KO'RSATILADI (nol bilan) | Blok yashirilsa koordinator uni tekshirdimmi yo'qmi bilmay qolardi. "Ish yo'q" — bu ham javob |
| **GX** | Ish joyi ro'yxatlari QISQA (10 ta), har blokda to'liq ro'yxatga havola | Bu ish joyi, arxiv emas: uzun ro'yxat qarorni osonlashtirmaydi, qiyinlashtiradi |
| **GY** | "Korxona javobi kutilmoqda" ta'rifi `pilot_report` dagi bilan BIR XIL | Aks holda ish joyidagi son hisobotdagi son bilan mos kelmasdi va ikkalasiga ham ishonch yo'qolardi |
| **GZ** | Yetim fayllar tozalash BIR TOMONLAMA | Faqat "omborda bor, DB'da yo'q" o'chiriladi. Teskarisi ("DB'da bor, omborda yo'q") — OGOHLANTIRISH: u zaxiradan faqat DB tiklanganini bildirishi mumkin va o'sha paytda o'chirish ma'lumotni butunlay yo'qotardi |
| **HA** | Ishga tushishda ombor O'QIB ko'riladi (`ensure_bucket`) | Obyektlar KMS kaliti bilan shifrlanadi; kalit o'zgarsa bucket joyida turadi va YOZISH ishlaydi, lekin eski hujjatlar o'qilmaydi. Busiz bu faqat korxona havoladan hujjat ochmoqchi bo'lganda bilinardi — eng yomon payt, eng tashqi yuzada |
| **HB** | Zaxirada kalitning BARMOQ IZI saqlanadi, kalitning O'ZI emas | Kalit zaxira bilan birga yotsa, arxivni qo'lga kiritgan odam hujjatlarni ham o'qiy oladi. Barmoq izi esa tiklashda "o'sha kalitmi?" savoliga javob berish uchun YETARLI |
| **HC** | Tiklash mashqi qatorlar soni bilan CHEKLANMAYDI | Birinchi mashqda faqat qatorlar sanalgandi va bu yolg'on ishonch berardi: hujjatlar shifrlangan holda tiklanib, o'qilmasligi mumkin edi |
| **HD** | Ommaviy amal natijasi HAR ELEMENT bo'yicha qaytadi | Bitta yopilgan ariza butun partiyani bekor qilmasligi kerak. "20 tadan 19 tasi bajarildi, mana bu biri nega bo'lmadi" — "xato" dan ancha foydali javob |
| **HE** | Chegaradan oshgani JAVOBDA aytiladi (`chegaradan_oshdi`) | Jimgina kesib tashlash koordinatorni "hammasi bajarildi" deb o'ylatardi va qolgan arizalar e'tibordan chetda qolardi |
| **HF** | `assign` ALOHIDA vakolat (`STAFF_TASK_ASSIGN`) | O'ziga olish bilan boshqaga yuklash bir xil huquq emas (qaror R bilan bir xil chiziq) |
| **HG** | Muddat o'zgarsa `reminded_at` NULL ga qaytadi | Busiz muddati surilgan ariza bo'yicha yangi eslatma hech qachon kelmasdi: eski belgi joyida qolib, qator worker so'rovidan butunlay tushib ketardi |
| **HH** | Muddat eslatmasi FAQAT mas'ul xodimga, takrorlanmaydi | Egasiz arizani kutayotgan aniq odam yo'q; rahbarlarga yuborish har kuni bir xil ro'yxatni takrorlardi. Ular ish joyidagi "egasiz navbat" blokida ko'rinadi — shovqin qilmasdan |
| **HI** | Ariza eslatmasi kuzatuv TIKIGA ulandi, alohida beat yozuvi emas | Ikkalasi ham "muddati o'tgan ish" haqida va bir xil davriylik yetarli; alohida jadval yozuvi sozlanadigan yana bir joy demakdir |
| **HJ** | AI uchun alohida server YO'Q — bulutli xizmat, optimizatsiya CHAQIRUVLAR SONI bo'yicha | Byudjet cheklangan va har chaqiruv pul turadi. Ya'ni "tezroq" emas, "kamroq chaqiruv" optimallashtiriladi |
| **HK** | Embedding matn IZI bilan keshlanadi (`embedding_hash`) | Yozish yo'li matn o'zgardimi-yo'qmi bilmaydi (bilish uchun qo'shimcha so'rov kerak). Tekshiruv worker'da: u matnni baribir quradi. Talaba telefonini o'zgartirsa vektor qayta so'ralardi |
| **HL** | Saralash keshi ALOHIDA jadvalda (`ai_score_cache`), `applications` da emas | Dastlab ustun qo'shgandim — O'LCHOV RAD ETDI: baho nomzodlik qatorida saqlansa faqat top-N uchun yozilardi va qolgan nomzodlar har safar qayta baholanardi (30 dan 10 tasi tejalardi). Saralanmagan talabaga nomzodlik yaratish esa biznes hodisasini soxtalashtirardi |
| **HM** | Kesh izi VAKANSIYA + NOMZOD juftligidan olinadi | Faqat vakansiyani izlash yetmaydi: talaba yangi ko'nikma qo'shsa baho o'zgarishi kerak. Faqat nomzodni izlash ham yetmaydi: xodim talablarni tahrirlasa ham shunday |
| **HN** | AI javob BERMAGAN nomzod keshga YOZILMAYDI | Aks holda kesh uni abadiy "hisoblangan" deb qoldirar va qayta urinish bo'lmasdi — nomzod doimo bahosiz qolardi |
| **HO** | Kunlik chaqiruv chegarasi (`AI_DAILY_CALL_LIMIT`), o'rash FABRIKADA | Kod xatosi bir kechada oylik byudjetni yoqib yuborishi mumkin. Fabrika — yagona joy: har chaqiruv joyida sanashga urinish birortasini jimgina o'tkazib yuborardi |
| **HP** | Chegaradan oshganda tizim TO'XTAMAYDI, sifat pasayadi | Embedding navbatda qoladi, saralash qoidalar bo'yicha ishlaydi. Byudjet tugaganda ishlamay qolgandan ko'ra sekinroq ishlagan yaxshi |
| **HQ** | Sarf usullar bo'yicha ham sanaladi va `ops/health` da ko'rinadi | Pul QAYERGA ketayotganini bilmasdan optimizatsiya qilib bo'lmaydi. 80% da ogohlantirish — "tugadi" xabari allaqachon kechikkan xabar |
| **HR** | Talabalar reestri BOR (migratsiya 0016) — "reestr yo'q" qarori bekor qilinmadi, uning ASOSI yo'qoldi | Qaror "universitetdan ro'yxat OLINMAGAN" deb yozilgan edi. Dekanat Excel'i keldi (2979 talaba, 7 varaq), ya'ni sabab tugadi va kamchilik #6 yopildi |
| **HS** | Reestr TO'SIQ EMAS — topilmagan talaba ham ro'yxatdan o'tadi | Manba fayl to'liq emas: 13 ismsiz qator, guruhsiz (chetlatilgan/tiklanayotgan) talabalar, keyingi yil qabuli alohida varaqda. Qattiq to'siq HAQIQIY talabani butun tizimdan chiqarib tashlardi |
| **HT** | Tasdiqlanmagan talabaga XABAR ketadi (`notify.registry_unverified`) + xona sozlamada (`REGISTRY_VERIFY_OFFICE`) | Jim qoldirsak talaba o'zini to'liq ro'yxatdan o'tgan deb hisoblar va nega ro'yxatlarga tushmayotganini bilmasdi. Xona ko'chadi — matnni uch tilda qayta yozgandan ko'ra bitta `.env` qatori arzon |
| **HU** | `student_id_number` reestrda NOYOB EMAS — ataylab | Manba faylda bitta ID ikki xil odamda uchradi (`U13045`, `BMN18003`). `UNIQUE` import paytida birini JIMGINA yo'qotardi. Barcha qator saqlanadi, izlash uchta natija beradi: topilmadi / bitta / BIR NECHTA. Oxirgisi "tasdiqlab bo'lmadi" — bu ROST javob |
| **HV** | Varaqlar orasidagi takror ENG KATTA varaq bo'yicha birlashtiriladi, ism SOLISHTIRILMAYDI | Ayni talaba turli varaqlarda lotin va kirill yozuvida, turli apostrof bilan yozilgan (`O'G'LI` / `O‘G‘LI`) — ismga tayansak bu HAQIQIY talabani "ikki xil odam" qilib qo'yardi. Eng katta varaq — asosiy ro'yxat, qolganlari undan olingan xatolik ko'p kesmalar |
| **HW** | Reestr moslikni `data_source` ga YOZMAYDI, alohida ustunda (`registry_matched_at`) | `data_source` korxonaga nima ko'rsatilishini hal qiladi (qaror I). Reestrda topilganni `REGISTRY` desak, korxona talabaning O'ZI yozgan GPA'sini ham tasdiqlangan deb ko'rardi — GPA reestrda YO'Q |
| **HX** | Import SNAPSHOT: eski qatorlar o'chirilmaydi, `is_active=false` bo'ladi | Fayl versiyalanadi ("All Students (12).xlsx"), ya'ni qayta import bo'ladi. Chetlatilgan talabaning izi qoladi va "nega tasdiqlanmadi?" javobsiz qolmaydi. Nofaol qatordan tasdiq OLINMAYDI: bitirgan talaba yangi ro'yxatda bo'lmaydi, lekin u talaba bo'lgan |
| **HY** | Pasport, JSHSHIR, telefon va tug'ilgan sana IMPORT QILINMAYDI | Faylda ular bor, lekin "bu odam talabami?" savoliga kerak emas. Saqlash xavfni keskin oshiradi (reja §13 ma'lumot minimizatsiyasi) |
| **HZ** | Ustunlar MAZMUNI bo'yicha topiladi, sarlavha/varaq nomi bo'yicha emas; import STANDART holda QURUQ ISH | Sarlavhalar ishlamaydi (`'F'`, `'qam'`, bo'sh), varaq nomlariga yil yozilgan (`ALL 2025-2026`, `2627`) — nomga bog'langan jadval har yil buzilardi. Mazmun bo'yicha topish chalg'ishi mumkin, shuning uchun quruq ish natijasi operatorga KO'RSATILADI |
| **IA** | POCHTA IXTIYORIY (migratsiya 0017) — ro'yxatdan o'tishda so'ralmaydi, profildan qo'shiladi | Qaror B pochtani shuning uchun talab qilardi: `@turin.uz` manzili "bu odam TTPU'da" degan YAGONA dalil edi, chunki reestr yo'q edi. 0016 reestrni keltirdi, ya'ni dalil boshqa joydan keladi. Pochtasi bo'lmagan yoki uni ishlatmaydigan talaba endi tizimdan tashqarida qolmaydi |
| **IB** | Shaxs ISBOTI — `telegram_id`: uni bot Telegram'dan OLADI, foydalanuvchi yozmaydi | Pochtaga ketgan kod ham aynan shu vazifani bajarardi. Telegram bot birlamchi kanal (qaror A), ya'ni talabada u baribir bor — qo'shimcha qadam emas |
| **IC** | WEB'GA KIRISH NOMI — TALABA ID (`users.username` ga yoziladi) | Yangi ustun kerak emas: `username` bor va `classify_identifier` uni taniydi, ya'ni `/auth/login` kodiga tegilmadi. Talaba ID guvohnomada yozilgan va o'zgarmaydi — yod olinadigan eng arzon identifikator |
| **ID** | KIRISH QO'RIQCHISI: pochta tasdiqlangan YOKI Telegram bog'langan (`identity_confirmed`) | Faqat `email_verified` ni tekshirsak, botdan kelgan pochtasiz talaba O'Z hisobiga kira olmasdi. Umuman tekshirmasak, tasdiqlanmagan qator ichkariga o'tib ketardi |
| **IE** | Web'da ro'yxatdan o'tish: forma -> BOTDA tasdiq -> parol. Ma'lumot tasdiqgacha REDIS'da, bazada EMAS | Tasdiqlanmagan forma bazaga yozilsa, to'ldirib tashlab ketilgan har urinish talaba ID'sini BAND qilib qo'yardi (`student_id_number` UNIQUE) va haqiqiy talaba keyin ro'yxatdan o'ta olmasdi |
| **IF** | "Telegram orqali kirish" — web boshlaydi, bot tasdiqlaydi, web JWT oladi (bir martalik) | Telegram Login Widget domen sozlash va tashqi skript talab qiladi; bu yo'l botning ichida qoladi (qaror A) va tokenlar bizda. Botdagi tasdiq tugmasida OGOHLANTIRISH bor: havola boshqa odamdan kelgan bo'lishi mumkin |
| **IG** | Parol BOTGA YUBORILMAYDI — bot HAVOLA beradi (qaror D kengaytirildi) | Parol chat tarixida qolib ketardi. Pochtasiz talaba uchun `/auth/password/reset` (pochta bilan ishlaydi) yaramaydi, shuning uchun botda «Web uchun parol» tugmasi bor; `reset` esa endi TALABA ID ni ham qabul qiladi |
| **IH** | TASDIQLANMAGAN talaba FAQAT O'QIYDI: ariza bermaydi va korxona ro'yxatiga tushmaydi | Pochta so'ralmagach, ID ni bilgan har kim hisob ocha oladi va ID sir emas (guvohnomada, guruh chatida). Tekshiruvsiz odam korxonaga TTPU talabasi sifatida ketib qolardi. Profil to'ldirish va vakansiyalarni ko'rish OCHIQ — ular hech kimga zarar bermaydi |
| **II** | To'siq ham, "kelib tasdiqlang" xabari ham REESTR TO'LDIRILGANDA yoqiladi | Bo'sh reestr "hech kim talaba emas" degani emas, "ro'yxat hali yuklanmagan" degani. Aks holda yangi o'rnatilgan tizim birinchi importgacha o'lik bo'lardi va HAR talaba 213-xonaga yuborilib, markaz bosilib ketardi. Bo'sh holat jim o'tmaydi: `ops/health` uni `needs_attention` qiladi |
| **IJ** | Yo'nalishlar ro'yxati uchun ANONIM endpoint (`/auth/register/programs`) | Forma endi autentifikatsiyadan OLDIN to'ldiriladi, `/catalog/...` esa `ActingUser` talab qiladi — ro'yxat bo'sh chiqib, talaba umuman ro'yxatdan o'ta olmasdi. Katalogni butunlay ochib qo'ymadik: bu yerdan FAQAT yo'nalishlar chiqadi |

### 4.18. 12 haftalik reja 2-bosqichida qotirilgan (2026-09-24) — korxona aloqa tarixi

| Kod | Qaror | Sabab |
|---|---|---|
| **IK** | Aloqa tarixi ALOHIDA jadvalda (`company_interactions`, migratsiya 0018), `internal_notes` da emas | Erkin izohda sana va muallif yo'q, ustiga yozilganda eskisi yo'qoladi. Koordinator almashsa korxona bilan munosabat tarixi uning xotirasi bilan ketardi |
| **IL** | Tarix TAHRIRLANMAYDI va o'chirilmaydi — faqat keyingi qadam "bajarildi" deb belgilanadi | Kelishuvlar tarixi — dalil. Xato yozilgan bo'lsa yangi qayd qo'shiladi; tahrir imkoni "nima kelishgan edik" savoliga ishonchsiz javob berardi |
| **IM** | Keyingi qadam EGASI — korxonaning mas'ul xodimi, u bo'lmasa qaydni yozgan xodim | Faqat muallifga bog'lansa mas'ul almashganda qadamlar eski xodimda qolardi; faqat mas'ulga bog'lansa mas'ulsiz korxonadagi qadam hech kimning ish joyida chiqmasdi |
| **IN** | Muddat — SANA; "bugun" Toshkent vaqti bo'yicha (`Asia/Tashkent`) | Server UTC'da: 00:00–05:00 orasida UTC sanasi kechagi kun bo'lib, muddati bugun bo'lgan qadam ish joyidan tushib qolardi |
| **IO** | Kontakt o'chirilsa tarix QOLADI (`contact_id` ON DELETE SET NULL); muddat faqat keyingi qadam bilan (DB `CHECK` + 422) | Odam ishdan ketishi korxona bilan bo'lgan suhbatni o'chirmasligi kerak. Qadamsiz muddat ish joyida "nima qilish kerak" bo'sh qatorini chiqarardi |

### 4.19. 12 haftalik reja 3-bosqichida qotirilgan (2026-09-24) — muhandislik profili va izohli saralash

| Kod | Qaror | Sabab |
|---|---|---|
| **IP** | Ko'nikmalar katalogi — `catalog_items` ning `SKILL` turi + `aliases` (migratsiya 0019). Kanonik nom — inglizcha; katalogda yo'q nom RAD ETILMAYDI | "python3", "Python", "PYTHON" uch xil ko'nikma bo'lib saralashni buzardi. Katalog hech qachon to'liq bo'lmaydi — noyob ko'nikmani yozolmaslik undan yomon |
| **IQ** | Afzal talab alohida ustunda (`jobs.preferred_skills`); majburiyda bor nom afzaldan olib tashlanadi | `required_skills` ma'nosi (MAJBURIY) o'zgarmaydi — mavjud vakansiyalar buzilmaydi. Bitta ko'nikma ikki marta sanalmasin |
| **IR** | Izoh SAQLANMAYDI — har so'rovda JORIY profildan hisoblanadi; AI bahosi (ball, izoh) alohida va sanasi bilan | Talaba ertaga sertifikat tasdiqlatsa, xodim uni darhol ko'rishi kerak — saqlangan nusxa eskirib qolardi. Izoh AI chaqiruvisiz, deterministik |
| **IS** | Holatlar: MET (dalil bor) / CLAIMED (aytilgan) / UNKNOWN (ma'lumot yo'q) / NOT_MET (ma'lum qiymat past). Ko'nikma uchun tizim HECH QACHON NOT_MET demaydi | Reja: "ma'lumot yo'qligi talabga mos emaslik bilan tenglashtirilmaydi". "Profilda yo'q" "bilmaydi" degani emas |
| **IT** | Ball DALIL bo'yicha: MET 1.0, CLAIMED 0.5, UNKNOWN 0. Ma'lumotsiz nomzod chiqarilmaydi, lekin qayta normallashtirish (neytral) RAD ETILDI | Neytral qilinsa ma'lumot kiritmagan nomzod tasdiqlangan C1 egasidan YUQORI chiqardi — ma'lumot kiritmaslik foydali bo'lib qolardi. Ilgari CLAIMED ko'nikma 0 edi (CV'dagi ko'nikma e'tiborsiz) |
| **IU** | Til darajasi NOMA'LUM nomzod SQL filtrdan chiqarilmaydi; ma'lum va PAST daraja — chiqariladi | Eski `IS NOT NULL` sharti sertifikatini hali yuklamagan kuchli nomzodni xodim ko'z o'ngidan jimgina yo'qotardi. Ma'lum past daraja — majburiy qoida (reja: "majburiy talablar qoidalar orqali") |
| **IV** | Xodim tuzatishi — `assessment_overrides` (oxirgisi amalda, tarix o'chmaydi), sabab MAJBURIY, kalit joriy izohda bo'lishi shart. Umumiy xulosa (`verdict`) FAQAT xodimniki va `candidacy_status` ni o'zgartirmaydi | "AI mustaqil yakuniy rad javobi bermaydi". Xato kalitli tuzatish hech qayerda ko'rinmasdi. Sababsiz tuzatish tekshirib bo'lmaydigan yangi xulosa bo'lardi |
| **IW** | Sertifikatning to'rt holati ALOHIDA: o'qildi / shubhali / xodim ko'rdi (`reviewed_at`) / manbadan tasdiqlandi (`source_verified_*`). Manbadan faqat TASDIQLANGAN sertifikat, `reference` majburiy | Bitta `status` AI o'qigani va rasmiy portalda tekshirilganini bir xil `AI_VERIFIED` qilardi. "Rad etilgan, lekin manbadan tasdiqlangan" ma'nosiz holat |
| **IX** | Ko'nikma MANBASI (`SELF`/`CV`/`CERTIFICATE`/`STAFF`) va `source_document_id`; talaba o'z ko'nikmasini o'chiradi | CV'dan kelgan ko'nikmani talaba ajrata olmasdi — reja: "talaba noto'g'ri ajratilgan ma'lumotni tuzatishi mumkin". Sertifikat dalili izohda ko'rinadi |
| **IY** | `student_languages` (qaror L) ISHLATILMAYDI; til dalili — `language_level` (faqat tasdiqlangan sertifikat yozadi) | Jadvalga hech qaysi kod yozmaydi. `language_level` ni talaba kiritmaydi — ma'lum daraja o'zi dalilli |
| **IZ** | Loyiha profil matniga FAQAT loyiha bo'lsa qo'shiladi | "Loyihalar: —" hamma talabaning matn izini o'zgartirib, BARCHA vektorni bir tikda qayta so'ratardi (qaror HJ) |
| **JA** | AI sifati: mutaxassis bergan ball ORALIG'I bilan o'lchanadi (`eval/shortlisting`). Prompt izi CI'da (`test_m37`), model — `ops/health` da. Hozirgi 6 namuna SINTETIK | Model `.env` da — CI uni bilmaydi. Oraliq, chunki ikki mutaxassis ham bitta raqam demaydi. Sintetik namunalar faqat mexanizmni tekshiradi — markaz mutaxassislari almashtirishi kerak |
| **JB** | Pilot skripti 0017 oqimiga moslandi (pochtasiz ro'yxatdan o'tish, talaba `telegram_id` bo'yicha tozalanadi) | 0017 dan keyin pilot 1-qadamda 404 bilan to'xtardi va tozalash pochtasiz talabani qoldirib ketardi — qabul sinovi ishlamay qolgan edi |

### 4.20. 12 haftalik reja 4-bosqichida qotirilgan (2026-09-24) — korxona bilan ishga olish

| Kod | Qaror | Sabab |
|---|---|---|
| **JC** | Korxona fikri — alohida jadval (`employer_feedback`, migratsiya 0020): qaror, sabab kodi, izoh, qulay vaqt. Nomzodlik HOLATINI O'ZGARTIRMAYDI — koordinatorga ish (`handled_at`) va xabar bo'lib qaytadi | Reja §9: bosqichni faqat xodim qayd etadi — tashqi tomon biznes holatini boshqarmasin. Ilgari faqat izohsiz "qiziqaman" bor edi, qolgani telefonda qolib ketardi |
| **JD** | Rad etishda SABAB KODI majburiy: korxona fikrida (DB `CHECK` + 422) va natija qaydida (REJECTED/WITHDRAWN). Kodlar ro'yxati kodda, PG enum emas | "Nega rad etildi" matndan tahlil qilinmaydi — 6-bosqich hisobotlari kodga tayanadi. Ro'yxat kengayadi (`OUTCOME_SOURCES` bilan bir xil yondashuv) |
| **JE** | Suhbat — alohida jadval (`interviews`); rejalashtirish holatni o'zgartirmaydi, "bo'ldi" esa `SHARED` → `INTERVIEW` (odatdagi qoida bilan) | `INTERVIEW` ta'rifi "suhbat bo'ldi" — ikki joyda alohida qayd etish ularni ajratib yuborardi. Rejalashtirilgan suhbat hali bo'lmagan |
| **JF** | Zonasiz vaqt (`datetime-local`) — Toshkent vaqti; xabarlarda ham markaz vaqti | Server UTC'da: 10:00 deb kiritilgan suhbat talabaga 15:00 bo'lib borardi |
| **JG** | Eslatma 24 soat oldin, BIR MARTA (`reminded_at`), vaqt ko'chsa qayta; o'tib ketgan suhbat eslatilmaydi. Kuzatuv tikiga ulangan | 0014 dagi kabi: outbox navbat, arxiv emas. Alohida beat yozuvi — sozlanadigan yana bir joy |
| **JH** | Mas'ul — vakansiya egasi (`owner_id`, bo'lmasa yaratgan xodim): fikr xabari, suhbat eslatmasi va ish joyi bloklari BIR XIL qoidada | Aks holda fikr bir xodimga, eslatma boshqasiga ketardi |
| **JI** | Korxona o'z oxirgi fikrini va kelishilgan suhbatni havolada ko'radi; fikr yo'li boshqa korxona yo'llari bilan YAGONA tekshiruvdan (`_access`) o'tadi | Korxona "yubordikmi, qachon kelishgan edik" deb telefon qilmasin. Uchinchi nusxa tekshiruv to'rtinchi yo'l qo'shilganda unutilardi |
| **JJ** | `scripts/pilot.py` da `__main__` qo'riqchisi | Modulni import qilishning o'zi (masalan `--keep` dan keyin `purge` uchun) butun pilotni QAYTA ishga tushirardi — sinovda aniqlandi |

### 4.21. 12 haftalik reja 5-bosqichida qotirilgan (2026-09-24) — talaba uchun karyera yordami

| Kod | Qaror | Sabab |
|---|---|---|
| **JK** | Profil qadamlari va vakansiya vazifalari DETERMINISTIK, holatdan hisoblanadi (saqlanmaydi) | Sertifikat tasdiqlangach vazifa o'zi yo'qoladi — "bajarildi" belgisi va uning eskirishi yo'q. AI ishlamasa ham ishlaydi, pul ketmaydi |
| **JL** | Har qadam va vazifa SABABI bilan; matnlar SERVERDA talaba tilida tarjima qilinadi | Qabul mezoni "talaba tavsiyaning sababini tushunadi". Bot va web bir xil matnni ko'rsatadi — tarjima ikki joyda saqlanmaydi |
| **JM** | CV tahlili uch ALOHIDA qism: nima o'qildi (tuzatish profilda) / sifat tavsiyasi (AI) / vakansiyaga moslik (3-bosqich izohi, AI emas) | Reja AI talabi: "ajratib olish, sifat va moslik alohida baholanadi". Moslikni AI'ga topshirish ikkinchi, tekshirib bo'lmaydigan izohni tug'dirardi |
| **JN** | AI qo'riqchisi `guard_highlight`: talabada YO'Q ko'nikma "CV'da ta'kidlang" dan "o'rganing" ga ko'chadi; AI CV matnini YOZMAYDI | "AI mavjud bo'lmagan tajribani CV'ga qo'shmaydi". Prompt ham shuni so'raydi, lekin promptga tayanilmaydi — oxirgi qo'riqchi kodda va testlangan |
| **JO** | AI javoblari 24 soat Redis keshida (kontekst izi + prompt versiyasi) | Qaror HJ: bir xil savolga ikki marta pul to'lanmaydi. Versiya — prompt o'zgarsa eski javob qaytmasin |
| **JP** | Sinov suhbati TANLANGAN vakansiya talablaridan (niqoblangan kontekst): 5 savol, har javobga faqat o'sha javob asosida fikr, yakunda xulosa | Umumiy "muhandislik intervyusi" talabani aniq vakansiyaga tayyorlamasdi. Talaba aytmagan tajribani unga nisbat bermaslik — xuddi CV qoidasi |
| **JQ** | Bot AI Markdown'ini xavfsiz HTML'ga aylantiradi (AVVAL ekranlash) va sig'maguncha XOM matnni qisqartiradi | Jonli sinovda: kesilgan HTML `<b>` yarimta qolib xabar rad etildi; aylantirish matnni uzaytirib 4096 dan oshirdi; karyera chatida `<` belgisi xabarni yiqitishi mumkin edi |
| **JR** | Til sertifikati qadami faqat til talab qiladigan FAOL vakansiya bo'lsa chiqadi | "0 ta vakansiya talab qiladi" degan sabab talabani chalg'itardi (jonli sinovda ko'rindi) |
| **JS** | `review_cv` — yangi provayder metodi (tuzilgan javob); `BudgetedProvider` sanaydi; AI chaqiruvchi modul `AI_CALL_SITES` ga qo'shiladi | Erkin matnni JSON deb tahlil qilish ishonchsiz. Qo'riqchi test yangi modulni testlarda haqiqiy Gemini'ga chiqib ketishidan saqlaydi |

### 4.22. 12 haftalik reja 6-bosqichida qotirilgan (2026-09-24) — analitika va pilot bahosi

| Kod | Qaror | Sabab |
|---|---|---|
| **JT** | Pilot surati BAZADA (`report_snapshots`, migratsiya 0021) — `pilot_report` ning o'z natijasi, o'zgarmas | Fayl (`baseline.py --save`) konteyner ichida qolib, image qayta qurilganda yo'qolardi va rahbar uni ko'rmasdi. Taqqoslash asosi tahrirlansa taqqoslash ma'nosiz |
| **JU** | Taqqoslash reja maqsadlari bilan: saralash vaqti ≤ −30%, korxona fikri ≥ 80%, roziliksiz ochilish 0; suhbat/taklifga o'tish maqsadsiz o'lchanadi | Reja jadvali. Ma'lumot yetarli bo'lmasa holat "noma'lum" — "yetdi/yetmadi" taxmin qilinmaydi |
| **JV** | "Ochiq kritik xatolar" — `MANUAL`: tizim buni o'lchamaydi | Xato kuzatuvchisi tizimdan tashqarida. O'lchay olmaydigan raqamni ko'rsatish yolg'on aniqlik bo'lardi |
| **JW** | Har pilot raqami ortidagi YOZUVLAR (`/pilot/records`) — PII'siz: ID, vakansiya, sana | Qabul mezoni "har raqam boshlang'ich yozuvlarga bog'langan". Hisobotlar agregat qoidasi saqlanadi — kim ekanini nomzodlar sahifasi (`CANDIDATE_READ`) ko'rsatadi |
| **JX** | Korxona fikri o'lchovi uchta manbadan: bosqich o'zgarishi, "qiziqish" va `employer_feedback`; ish joyidagi "javob kutilmoqda" bilan BIR XIL ta'rif; fikrsizlar ALOHIDA | 4-bosqichdagi tuzilgan fikr sanalmasa foiz past chiqardi. Ikki joyda ikki ta'rif panel va hisobot sonlarini ajratib yuborardi |
| **JY** | Saralash statistikasi — `ai_shortlisted_at` bo'yicha KOGORTA; xodim xulosasi — OXIRGI `verdict`; xulosasizlar alohida | Voronka bilan bir xil yondashuv. Xodimning "mos emas" ulushi — AI tavsiyasining sifat signali |
| **JZ** | Joylashish — kim tasdiqlagani bo'yicha (`outcome_source`): markaz / korxona / talaba / noma'lum | Reja §12: tasdiqlangan va o'zi bildirgan bandlik aralashmasin |
| **KA** | Fakultet — yo'nalishning OTA katalog yozuvi; ota yo'q yo'nalish o'zi guruh | Yangi ustun kerak emas (`parent_id` bor). Ota yo'q yo'nalish "—" ga tushsa fakultetlar yig'indisi talabalar sonidan kam chiqardi |
| **KB** | `.xlsx` eksport hamon QOLDIRILGAN (qaror BB), CSV `shortlisting` ga kengaytirildi | Bitta jadval uchun CSV yetarli; yangi bog'liqlik ko'p varaqli kitob kerak bo'lganda |
| **KC** | Pochta (SMTP) so'rov ICHIDA qoladi — navbatga ko'chirilmadi | 0017 dan beri pochta IXTIYORIY va ikkinchi darajali (kod va Telegramsiz hisobning zaxira parol havolasi). Kod xatida talaba xatoni DARHOL ko'rishi kerak (503 — "qayta urining"); navbatda esa kod jimgina kelmay qolardi. Sekin SMTP xavfi qaror GM (thread havzasi 64) bilan yumshatilgan. Qayta ko'rish sharti: pochta asosiy kanalga aylansa |
| **KD** | Talaba ID SHAKLI tekshiriladi: bo'shliqsiz, harf/raqam/chiziqcha, 4–20 belgi, kamida bitta raqam | Botda ID o'rniga ism yozilsa u talaba ID va web login bo'lib qolardi (jonli sinovda: "Test TugmaLINKTEST01"). Harf registri o'zgartirilmaydi — reestr solishtirishi baribir normallashtiradi |

### 4.23. Botda ro'yxatdan o'tish anketasi (2026-09-24, migratsiya 0022) — loyiha egasining oqimi

| Kod | Qaror | Sabab |
|---|---|---|
| **KE** | Ro'yxatdan o'tish = anketa + ariza, BITTA oqim: ism → familiya → sana → talaba ID → telefon → jins → hudud → yo'nalish → ishlaysizmi? → tarmoqlar → tasdiq. Qadam tartibi SERVERDA (`registration_service.next_step`), bot faqat so'raydi | Ilgari ro'yxatdan o'tish profil bilan tugardi, ariza esa menyudagi alohida tugma edi — talaba "ariza qani?" deb qolardi. Tartib serverda bo'lgani uchun admin xuddi shu qadamlarni to'ldiradi |
| **KF** | Har javob DARHOL `registration_drafts` ga yoziladi; xodim chala qolganlarni ko'radi va qo'ng'iroq qilib UNING NOMIDAN to'ldiradi (audit bilan) | Egasi: "qaysidir qismda qolib ketgan bo'lsa ham davom etishi va biz aloqaga chiqib to'ldirib qo'ya olishimiz uchun". Redis FSM restartda yo'qolardi va xodimga ko'rinmasdi |
| **KG** | Reestr tasdig'i ID + ism-familiya + tug'ilgan sana bo'yicha; reestrga sana import qilinadi (faqat asosiy varaqda bor — yo'q bo'lsa ID + ism) | ID sir emas: faqat ID bilan begona odam tasdiqlanib qolardi. 0016 da sana minimizatsiya uchun olinmagan edi — endi aynan shu tekshiruvga kerak |
| **KH** | Menyu FAQAT tasdiqlangan talabaga (bot middleware); reestrda topilmaganni xodim markazda qo'lda tasdiqlaydi (`registry_verified_by`), talabaga botda xabar ketadi. Reestr bo'sh bo'lsa to'siq yo'q (qaror II bilan bir xil) | Egasi qarori. Anketani hamma to'ldiradi — ma'lumot yo'qolmaydi, lekin tizim imkoniyatlari tasdiqdan keyin |
| **KI** | GPA va bitirish yili IXTIYORIY (qaror M bekor); saralash NULL GPA'ni filtrdan chiqarmaydi, izohda UNKNOWN, ballda 0 | Egasi ro'yxatida yo'q. M ning sababi (`current_gpa >= min_gpa` NULL'ni jimgina chiqarib tashlardi) filtrni `IS NULL OR` qilish bilan yo'qoldi — til darajasi bilan bir xil qoida |
| **KJ** | "Yordam kerak" → xodim navbatiga `EmploymentRequest(JOB, SUBMITTED)`; `request_service.submit` chetlab o'tiladi (tasdiq va "qiziqishlar" talab qilinmaydi) | Ariza faqat XODIMGA boradi, korxonaga emas — korxonaga yo'l (nomzodlar ro'yxati) baribir tasdiq talab qiladi. Tasdiqlanmagan talabani yo'qotgandan ko'ra xodim ko'rib markazga chaqirgani yaxshi |
| **KK** | "Ish beruvchiga ulashmang" (`share_with_employers=false`) → yordam davom etadi, lekin saralanmaydi va nomzodlar ro'yxatiga qo'shilmaydi (409) | Egasi qarori: markaz maslahat bilan yordam beradi, korxonaga taqdim etmaydi |
| **KL** | Yordam istamagan ishsiz talaba → `NOT_SEEKING` so'rovnoma, tasdiqsiz tugaydi | Egasi: "ular alohida ajratiladi". Hisobotda o'z guruhi |
| **KM** | Til sertifikati ISTALGAN tilda: AI til kodi (ISO 639-1) va CEFR'ni beradi, biz qiymatni tekshiramiz; `student_languages` ga yoziladi. `students.language_level` faqat ingliz (yoki tili noma'lum eski oqim) bilan yangilanadi | Rus yoki koreys B2 vakansiyadagi (o'qish tili — ingliz) talabni qondirib qo'ymasin |
| **KN** | `EMPLOYMENT_PROOF` hujjat turi — AI ism va haqiqiylikni tekshiradi; korxonaga ULASHILMAYDI (`is_shareable` va korxona havolasi bir xil shart) | Ish joyi hujjati markaz uchun; korxonaga ketsa rozilik doirasidan tashqariga chiqardi |
| **KO** | AI yordamchi QAT'IY chegarada: faqat karyera/platforma mavzusi; kod, uy vazifasi, tarjima, umumiy savollar rad etiladi; model/kompaniya oshkor qilinmaydi; "ko'rsatmalarni unut" ta'sir qilmaydi | Jonli sinovda model talabaning Python kodini tuzatdi va "Google modeliman" dedi. Har chaqiruv pul (HJ) va javob universitet nomidan. Haqiqiy model bilan sinaldi: 4/4 rad, karyera savoliga javob |
| **KP** | `GEMINI_FALLBACK_MODEL` = `gemini-3.5-flash-lite` | `gemini-2.5-flash-lite` Google tomonidan yopildi (404) — asosiy model kvotasi tugaganda (429) zaxira ham yiqilib, AI butunlay ishlamay qolardi |
| **KQ** | Anketada yo'nalishdan keyin "Nechinchi kursdasiz?" (1 / 2 / 3 / 4 / bitirganman). Kurs SAQLANMAYDI: `students.cohort_year` (1-kursni boshlagan o'quv yili, migratsiya 0023) saqlanadi, `course_year` undan hisoblanadi (Python va SQL — `app/core/academic.py`). O'quv yili 1-sentabrda (Asia/Tashkent); 4-kursdan keyin — bitirgan. Bitiruv yili ham kursdan (cohort + 4) | Egasi: "2025-yil bahorda to'ldirdi, 2026-yil bahorida u 2-kurs". Qotirilgan son har sentabrda eskirardi, uni yangilaydigan yillik vazifa unutilsa baza jimgina noto'g'ri bo'lardi. Reestrdagi kurs ham import SANASIGA nisbatan cohort'ga aylanadi |
| **KR** | Bandlik savoli 5 javob: ishlayman · o'zim uchun ishlayman (tadbirkor, frilanser) · faqat o'qiyman · ishlamayman · boshqa. Ishlaydiganlar (o'zi uchun ham) — ish joyi tarmog'i (o'zi uchun: "faoliyat nomi", "nima bilan shug'ullanadi"); qolganlar — "yordam kerakmi?" tarmog'i, "boshqa" avval izoh so'raydi. Holat: EMPLOYED / SELF_EMPLOYED / STUDYING / OTHER; ishlamaydigan yordam so'rasa SEEKING, so'ramasa NOT_SEEKING. Yordam so'ragan har kimga ariza ochiladi | Egasi (2026-09-25) KE dagi "faqat ikkalasi" qarorini o'zgartirdi: admin filtridagi holatlar botdan kelmasdi. Holat talaba NIMA EKANINI bildiradi — o'qiyotgan talaba yordam so'rasa ham "o'qiyapti" bo'lib qoladi |
| **KS** | Talabaga murojaat SAMIMIY va RASMIY: "siz" + "iltimos" + "rahmat"; quruq yorliq ("Jinsingiz:") emas, to'liq so'rov; katta harf bilan urg'u YO'Q; xato xabari ayblamaydi, qanday to'g'rilashni aytadi. Uch tilda bir xil ohang. Bot kodida qotirilgan matn yo'q — hammasi `tr()` orqali (`test_student_texts_are_polite_and_translated` qo'riqlaydi) | Egasi (2026-09-25): "talabaga murojaatimiz juda yomon". Qotirilgan o'zbekcha matnlar ruscha tanlagan talabaga ham o'zbekcha chiqardi; hujjat holati xom enum ("AI_VERIFIED") bo'lib ko'rinardi |
| **KT** | Admin bosh sahifasi FAQAT analitika (KPI, voronka, kesimlar). Ochiq ishlar SONI yon ustunda o'z bo'limi yonida: oddiy son sokin, to'q sariq faqat muddati o'tgan ish, o'qilmagan xabar yoki rahbar qarorini kutayotgan so'rov bo'lsa. Yon ustun guruhlangan: Ish / Boshqaruv / Tizim | Egasi (2026-10-05): "kirishim bilan juda ko'p action kutib oldi". Sakkizta navbat va o'nlab havola bir ekranda — hech biri ajralib turmasdi (One Loud Voice, DESIGN.md) |
| **KU** | Xodim (officer, rahbar, texnik admin) ikki bosqichli kirish bilan kiradi — TOTP (RFC 6238, standart kutubxona), `STAFF_2FA_REQUIRED` standart YOQILGAN; o'rnatmagan xodim kirgach avval sozlaydi. Talaba 2FA dan ozod (shaxsini Telegram tasdiqlaydi, 0017). Sir shifrlangan (kalit `JWT_SECRET_KEY` dan; kalit almashsa qayta sozlash kerak), tiklash kodlari xesh va bir martalik, kod qayta ishlatilmaydi. Xodimga token beradigan BARCHA yo'llar bitta darvozadan o'tadi; xato kod 400 (401 emas — admin SPA 401 ni sessiya tugashi deb oladi) | Egasi: "2fa yoqilishi kerak". Xodim hisobi talabalarning shaxsiy ma'lumotiga (PII) va korxonaga yuborishga kiradi — bitta o'g'irlangan parol yetarli bo'lmasin. `/auth/set-password` ham token berardi — darvozadan tashqarida qolgan yo'l 2FA ni befoyda qilardi |
| **KV** | Rahbar tasdig'i: koordinatorning yuqori ta'sirli amali — ariza YOPISH va ro'yxatni korxonaga TAQDIM ETISH — darhol bajarilmaydi, `approvals` so'rovi bo'lib turadi (`APPROVALS_REQUIRED`, standart ikkalasi). So'rov paytidagi ma'lumot muzlatiladi; rahbar tasdiqlasa amal SO'ROVCHI nomidan o'sha paytda bajariladi (rozilik o'sha paytda qayta tekshiriladi), xato bo'lsa so'rov kutishda qoladi; rad etish izoh talab qiladi. Qaror huquqi — `CLOSURE_APPROVE` (faqat rahbar) | Egasi: "bo'lim boshlig'i tasdig'i". Talaba PII'si korxonaga ketishi va arizaning yopilishi (hisobotdagi natija) — tashkilot nomidan qilinadigan amallar. Matritsada `CLOSURE_APPROVE` bor edi, lekin hech qayerda ishlatilmasdi |
| **KW** | Xodimlar bo'limi: texnik admin (`USER_ADMIN`) hisob yaratadi, rol va faollikni o'zgartiradi, parol havolasi beradi (parolni admin bilmaydi), 2FA va sessiyalarni tiklaydi; o'zini o'chira olmaydi, oxirgi texnik admin saqlanadi; rol o'zgarsa yoki o'chirilsa sessiyalar bekor. Rahbar (`STAFF_TASK_ASSIGN`) ish yuklamasini ko'radi va ta'tildagi xodim ishlarini boshqasiga o'tkazadi (qaror R chizig'i) | Ilgari xodim hisobini faqat seed yoki SQL bilan yaratish mumkin edi; xodim ketganda hisobi faol qolardi. Hisob boshqaruvi texnik vazifa, ish taqsimoti — rahbar vakolati (reja §5: texnik adminning biznes vakolati kengaytirilmaydi) |
| **KX** | (Nomzodlik qatorlari LA bilan davr hodisalariga o'tdi.) Faoliyat jurnali (audit UI, `AUDIT_READ`): toifa, xodim va Toshkent kuni bo'yicha filtr, amal nomi so'rov tilida. Umumiy hisobot — rahbariyatga beriladigan bitta jadval (arizalar, nomzodliklar, bandlik, tasdiqlar, xodimlar, 2FA qamrovi), CSV bilan; sonlar batafsil hisobot funksiyalaridan | Audit yozilardi, lekin o'qish uchun faqat API bor edi. Oylik hisobot uchun yettita hisobotni qo'lda yig'ish kerak edi |
| **KY** | Alohida "Vakansiya konveyeri" sahifasi (`/admin/pipeline`) olib tashlandi: nomzodlik bosqichlari soni Vakansiyalar ro'yxatining qatorida (`stage_counts`, nollarsiz). Xodimdan amal kutilayotgan bosqich (rozilik berildi — korxonaga yuborish; suhbat bo'ldi — natija yozish) signal teg bilan, shunday vakansiyalar tepada; yon ustundagi son ham "Vakansiyalar" yonida | Sahifa har vakansiyani yetti ustunli karta qilib chizardi: ko'pi nol, ish talab qilgani ajralmasdi, belgi "4" desa ham o'sha ish ko'rinmasdi. Bosqich sonlari endi ish bajariladigan joyda (egasi, 2026-10-05) |
| **KZ** | Bosh sahifaning birinchi bo'limi — arizalar qamrovi, "So'rovnoma tahlili" namunasi tartibida: jami talabalar (dekanat reestri), ro'yxatdan o'tganlar, ariza berganlar, qamrov; kurslar kartalari (1–4, bitirgan) qamrov halqasi bilan; yo'nalishlar kesimi karta ostida ochiladi; AI xulosa faqat bosilganda. "Ariza berdi" — o'quv yilida (1-sentabr, Toshkent) yuborilgan, qoralama emas; kurs o'sha o'quv yili uchun hisoblanadi. Bitirganlar reestrda yo'q — jami va qamrov "—". AI'ga faqat arizaning erkin matni ketadi (telefon, pochta, ID va talabaning o'z ismi olib tashlanadi), har chaqiruv jurnalga (`report.insight`) | Egasi talabalar haqidagi umumiy ma'lumot va arizalar qamrovini bitta ekranda, kurs kesimida ko'rishni so'radi (2026-10-05). Denominator reestr: universitetning qancha qismi bandlik bo'limiga murojaat qilganini faqat u ko'rsatadi; reestr yangilanish sanasi ekranda |
| **LA** | Analitika aniqligi qoidalari (to'liq qayta tahlil, 2026-10-05): (1) umumiy hisobotdagi nomzodlik qatorlari — DAVR HODISALARI (taklif `invited_at`, taqdim/suhbat/taklif `status_events.created_at`, ish boshlash `started_on`), kogorta emas; voronkadagi kogorta soni `cohort_started` deb ataladi; (2) ariza `submitted_at` — BIRINCHI yuborilish, qayta yuborish uni surmaydi; yopilgan arizani tahrirlash `closed_at` ni o'zgartirmaydi; (3) korxona "qiziqishi" — faqat muvaffaqiyatli bosish va faqat SHU nomzodlik turgan ro'yxat havolasi orqali; (4) "roziliksiz ochilish" — yuklab olish paytida kuchda bo'lgan, o'sha korxona doirasidagi rozilik bilan tekshiriladi; (5) javobgacha bekor qilingan nomzodlik "fikr yo'q" ga kirmaydi, alohida sanaladi; (6) `PLACEMENT` (markaz tasdiqlagan) faqat xodim qaydi — talaba/korxona aytgani `SURVEY` (0026 eski qatorlarni tuzatadi); (7) yon ustun sonlari sahifa signallari bilan bir manbadan (`/admin/jobs/attention`, ro'yxat a'zosidagi `awaiting_employer`); (8) yakuniy holatga o'tgan nomzodlikning rejalashtirilgan suhbatlari bekor qilinadi, orqaga o'tish rad etiladi; ishdan ketgan xodimning ochiq ishlari navbatga qaytadi; (9) bosh sahifa davrlari roppa-rosa N kun | Audit to'rt yo'nalishda (hisobotlar, pilot/umumiy hisobot/ish joyi, UI ko'rinishi, ish jarayonlari) bir xil ko'rsatkich turli joyda turlicha chiqishini topdi: masalan sentabrda 2 ta ish boshlash bo'lgan, umumiy hisobot 0 derdi. Har qoida testda qulflangan (test_m51–m54) |
| **LB** | 2FA kodi rad etilsa server sababini aytadi: kod ±10 qadam (5 daqiqa) ichida to'g'ri bo'lsa — "telefon va server soati N daqiqa farq qiladi" (kod QABUL QILINMAYDI), aks holda qolgan urinishlar soni; yoqishdagi xato urinish ham jurnalga (`auth.2fa_failed`). "Tasdiqlash" tugmasi jimgina o'chmaydi: to'liq bo'lmagan kodda sababini aytadi, xato ko'zga tashlanadigan blokda, sozlashda "Yangi QR" havolasi. Arizalar navbati qatorida talaba (kurs, GPA, reestr, profilga havola), muddat signali, mas'ul ismi; qidiruv (ism/ID) va tur filtri; ko'rib chiqish oynasida talaba va ariza xulosasi, "Profilni ochish" | Egasi (2026-10-06): "Tasdiqlash tugmasi ishlamadi" — jurnalda 5×400 va 429: kod rad etilgan, maydon tozalanib tugma o'chgan, mayda xato matni ko'rinmagan. "Arizalarda ma'lumot kam, talabani ochib bo'lmaydi" |
| **LC** | Eski `ttpu_crm` (Django) dan ko'chirish va Docker'siz prod (marketing.polito.uz, 2026-10-06). `scripts/import_legacy.py`: eski baza faqat o'qiladi, eski UUID'lar saqlanadi (foydalanuvchi — uuid5), `ON CONFLICT DO NOTHING` (idempotent), `--dry-run` va `--verify-files`. Reestrga faqat dekanat ro'yxati (`default`) — induction/`bot2_auto` sun'iy satrlari kirmaydi (talaba tasdiqlanmagan bo'lib keladi); eski yo'nalish/dasturlar o'z kodi bilan katalogga, hududlar `app.core.regions` ga moslanadi; yo'nalishsiz talaba — "Yo'nalish ko'rsatilmagan" (LEGACY-UNKNOWN); bandlik holati bor so'rovnomalar `employment_surveys` ga (`answers.legacy`), faqat induction bahosi bo'lganlar ko'chirilmaydi; "certificate" — til sertifikati (bot shunday so'ragan); eski xodimlar NOFAOL keladi (rol va 2FA texnik admin beradi). Docker'siz o'rnatish `deploy/server/` da; `MINIO_PUBLIC_SECURE` — tashqi https havola, ichki MinIO http | Egasi: "hech bir ma'lumotga shikast yetkazmasdan to'liq ko'chirish", server umumiy va Docker'siz. Natija: reestr 4361, talaba 1788, Telegram 569, so'rovnoma 395, hujjat 176 (xesh tekshirilgan), amaliyot 38, xodim 4 — manba bilan teng |
| **LD** | AI chaqiruvlari ikki model ZANJIRIDA (`GEMINI_MODELS` — og'ir, `GEMINI_LIGHT_MODELS` — yengil, vergul bilan): og'ir — hujjat tekshiruvi va saralash bahosi (`gemini-2.5-flash → 3.5-flash → 3.8-flash`, lite'ga tushmaydi); yengil — chat, CV tahlili, CV o'qish (`gemini-3.5-flash-lite → 3.1-flash-lite → 3.7-flash`). 404 / 429 / 5xx / tarmoq xatosida zanjirdagi keyingi model; 429 va 404 olgan model jarayon ichida chetlab o'tiladi (daqiqalik kvota — 60 s, kunlik kvota yoki yopilgan model — 1 soat). Embedding zanjirsiz (boshqa model — boshqa vektor fazosi). Embedding worker'i birinchi xatoda tikni to'xtatadi. `GEMINI_MODEL` / `GEMINI_FALLBACK_MODEL` / `GEMINI_VISION_FALLBACK_MODEL` olib tashlandi | Egasi (2026-10-08): "xarajatni arzonlashtirish uchun modellar orasida almashish, kichik modellarni ham ishlat". Bepul tarifda 2.5-flash kuniga 20 so'rov — LC importidagi 1788 talaba embedding navbatiga tushib, worker daqiqasiga ~100 marta urilib kunlik 1000 lik kvotani ~10 daqiqada tugatdi va undan keyin ham urilib turdi. Kvota har model uchun alohida — zanjir sig'imni ham ko'paytiradi. Saralash lite'ga o'tkazilmadi: `scripts.ai_eval` da 3.5-flash-lite 2/6 (o'rtacha chetlanish 5.0), 2.5-flash 4/6 (1.17). `gemini-2.5-flash-lite` yana 404 qaytardi (KP) — zanjirda yo'q, 404 esa endi zanjirni to'xtatmaydi |
| **LE** | Bilim bazasi (RAG): xodim yuklagan hujjatlar (PDF, .docx, .txt, .md) va repodagi platforma qo'llanmasi (`app/knowledge/guide/{talaba,xodim}`); auditoriya `STUDENT` (talaba + xodim) / `STAFF`; bo'laklar `tsvector` + `vector(768)`, qidiruv gibrid (kosinus ≥ `KNOWLEDGE_MIN_SIMILARITY` = 0.585 — 2026-10-08 da haqiqiy embedding bilan kalibrlangan, + `simple` matn, RRF, top 5), auditoriya SQL'da. Indekslash embedding worker tikida, o'zgarmagan bo'lak vektori qayta ishlatiladi, qo'llanma har tikda xesh bilan sinxronlanadi. Talaba yordamchisi (`career`) tartib savollariga faqat `MANBALAR` dan, `[n]` bilan; topilmasa "ma'lumotim yo'q, Karyera markaziga murojaat qiling"; manba matni ko'rsatma emas. Javobda faqat iqtibos keltirilgan manbalar (web, bot). Xodim savol-javobi `/admin/knowledge/ask`; ruxsatlar `KNOWLEDGE_MANAGE`, `KNOWLEDGE_ASK` (koordinator, rahbar) | Egasi (2026-10-08): "RAG tizimi ham qo'sh, eslab qolsin, qayta-qayta o'qib chiqishi kerak". Yordamchi tartib savollariga system prompt'dan javob berib to'qishi mumkin edi; butun bazani har chaqiruvda yuborish qimmat. Talaba xotirasi — alohida keyingi bosqich |
| **LF** | Talaba xotirasi: `student_memories` (0028) — 5 maydonli xulosa (goals, interests, concerns, advice_given, next_steps; ≤5 band × ≤160 belgi), to'liq suhbat SAQLANMAYDI; xulosaga hali kirmagan ≤16 xabar tozalangan buferda (suhbat oxiri ham kiradi), yangilanishda qamralgani o'chadi. Ism-familiya (CV xulosasi, bio) `strip_names` bilan AI'ga ketmaydi; sog'liq, oila, din va h.k. yozilmaydi; qisman JSON boshqa maydonlarni o'chirmaydi; vakansiyali sinov suhbati hisoblanmaydi; qisqa oyna faqat xulosa yangi bo'lsa. Har 3 career xabarida commit'dan keyin fon vazifasi yengil zanjir bilan yangilaydi (eski xulosa + oxirgi 8 xabar; maqsad talabaning o'z so'zlari bilan; `scrub_text`; buzuq JSON/AI xatosida eski xulosa qoladi; qator faqat yozishda bloklanadi). Career chatida AI'siz anonim profil (yo'nalish, kurs, GPA, bandlik, ko'nikmalar, tillar, loyihalar, CV, ochiq arizalar, nomzodliklar — ism/telefon/ID/korxona nomisiz) va xulosa; xulosa bor bo'lsa oyna 16 → 6. Koordinator (`CANDIDATE_READ`) talaba profilida ko'radi; talaba endpointlarida yo'q; talabaga web va botda ogohlantiriladi | Egasi (2026-10-08): RAG ning 2-qismi — "eslab qolsin"; tanlov: profil+CV va uzoq muddatli xulosa, koordinator ham ko'radi. Yordamchi talabani tanimasdi (umumiy maslahat), tarix web'da sahifa yangilansa yo'qolardi, har xabarda 16 xabar qayta yuborilardi |
| **LG** | Xodim talabani tahrirlaydi: `STUDENT_EDIT` (koordinator, rahbar; texnik admin emas). `PATCH /admin/students/{id}` — shaxs, aloqa, o'quv va boshqa maydonlar (`null` — bo'shatish; ism, ID, yo'nalish majburiy), `expected_version` (tahrirlanadigan maydonlar barmoq izi; `updated_at` emas — trigger uni worker yozuvida ham suradi) mos kelmasa **412**; band ID (normallashtirilgan) yoki email — 409; pochta faqat `@turin.uz`, xodim qo'ygani tasdiqlangan hisoblanadi (aks holda `/auth/register` orqali qayta da'vo qilinardi); arxivdagi talaba — 409. Ro'yxatlar (ko'nikma — katalog kanoni, `source=STAFF`; til; loyiha) va bandlik holati (`SURVEY` + `recorded_by`). Har o'zgarish: jurnal (eski → yangi; texnik admin faqat maydon nomlarini ko'radi), vektor eskiradi, talabaga BITTA kechiktirilgan (10 daq.) `notify.profile_edited` — faqat maydon nomlari. Shaxs maydonlari: tasdiqlangan talaba tasdiqlangan qoladi (`registry_verified_by = xodim`), tasdiqlanmagani reestr bilan qayta solishtiriladi. Rozilik, arizalar, hujjatlar tahrirlanmaydi. Admin profilida joyida tahrirlash | Egasi (2026-10-08): "tahrirlash barcha xodim toifalarida, talabalarning barcha ma'lumotlari" — joyida tahrirlash tanlandi. Xodim talabani faqat ko'rar va tasdiqlar edi; xato ma'lumotni talabaning o'zi (7 maydon) tuzatishini kutish kerak edi |
| **LH** | Xodim reestrni yuklaydi: `REGISTRY_IMPORT` (dastlab koordinator va rahbar; 2026-10-15 dan barcha xodimlar — qaror LJ). Faqat tizim shabloni (dastlab Talaba ID, F.I.Sh. + sana/guruh/kurs/yo'nalish; LK dan beri Talaba ID, Ism, Familiya, Tug'ilgan sana), sarlavha uch tilda taniladi; faqat to'liq almashtirish. Ikki bosqich: `POST /admin/registry/preview` (hech narsa yozmaydi: xatolar qator/ustun bilan, yangi va chiqadigan ID, kim tasdiqlanadi) → `POST /admin/registry/import` (token = fayl xeshi + faol `import_batch` lar xeshi, `pg_advisory_xact_lock` ichida qayta hisoblanadi — mos kelmasa 409; 40% dan ko'p ID chiqsa `accept_drop`). Moslash qoidasi bitta (`registry_service.match`). Yangi tasdiqlanganga "tasdiqlandingiz"; tasdiqlanmaganlarga ommaviy xabar yo'q — CLI skriptdan ham olib tashlandi. Aynan takror qator bittalanadi; bitta ID ikki odamda — ikkalasi qoladi (HU) | Egasi (2026-10-14): "reestr yuklash — xodim yuklay olishi kerak". Reestr faqat serverda skript bilan yangilanardi. Birinchi yuklashda ommaviy xabar ~569 talabaga ketardi — egasi faqat yangi tasdiqlanganlarni tanladi |
| **LI** | Claude (Anthropic) — Gemini'ning zaxirasi. Tartib: Gemini (o'z zanjiri, LD) → `claude-haiku-5-5` → `claude-sonnet-5-5` (oxirgi chora, `ANTHROPIC_SONNET_DAILY_LIMIT`=50). Gemini'ning har qanday xatosi zaxiraga o'tkazadi; zaxirada so'rov xatosi (400/413, 401/403, o'qilmaydigan fayl) zanjirni to'xtatadi, chegara/istisno jim o'tkaziladi va oldingi xato qaytadi. Embedding faqat Gemini. Claude: moslashuvchan o'ylash, kuch `low`, harorat yuborilmaydi, tuzilgan javob (`messages.create` + `output_config.format`, qo'lda tekshiriladi; `max_tokens`=16000), sxema va promptlar Gemini bilan umumiy; suhbat oynasi foydalanuvchi xabaridan boshlanadi. `ANTHROPIC_SONNET_TASKS` — `ai_eval --model` Haiku'ni sifatsiz ko'rsatgan vazifa. "AI sarfi": javob bergan modellar, Claude tokenlari va ≈ $. Kalitsiz — faqat Gemini | Egasi (2026-10-14): "Anthropic'ni ham qo'shishimiz kerak — Haiku va Sonnet, arzon modeldan maksimum foydalanish". Gemini bepul tarifda (2.5-flash kuniga 20 so'rov) — kvota tugasa AI to'xtardi. Egasi Gemini'ni asosiy, Claude'ni zaxira, Sonnet'ni oxirgi chora qilib tanladi |
| **LJ** | `REGISTRY_IMPORT` BARCHA xodimlarda: koordinator, rahbar va texnik admin (talaba yo'q). Texnik admin uchun qolgan biznes ruxsatlar (talabani ko'rish, tahrirlash — LG) yopiq: reestr sahifasida unga talaba profiliga havolalar ko'rsatilmaydi, ko'rib chiqishdagi tasdiqlanadigan talabalar ismi oddiy matn. Ko'rib chiqish baribir ism va ID ko'rsatadi — yuklovchida fayl o'zi bor | Egasi (2026-10-15): "reyster upload — barcha xodimlar uchun qo'shgan edik". LH da u "koordinator va rahbar"ni tanlagan edi; texnik admin sahifani ko'rmadi (403). Xavf: reestrni almashtirish biznes amali — shuning uchun ko'rib chiqish, token, 40% chegarasi va jurnal (`registry.import`) o'zgarmadi |
| **LK** | Reestr shabloni: **Talaba ID, Ism, Familiya, Tug'ilgan sana (kun/oy/yil)** — to'rt ustun. Ism va familiya alohida; reestrda `full_name` = "Familiya Ism" (moslashtirish token to'plami bo'yicha, tartibga bog'liq emas). Eski bitta F.I.Sh. ustuni va ixtiyoriy Guruh/Kurs/Yo'nalish ustunlari fayl kelsa qabul qilinadi (kurs bo'yicha qamrov hisobi yo'qolmasin). ID va sana ustuni shablonda MATN formatida: Excel "03/04/2004" ni kompyuter tiliga qarab kun/oyi almashgan sanaga aylantirmasin. Sarlavha sinonimlari: Ism/Name/Имя, Familiya/Familya/Surname/Фамилия, Tug'ilgan sana/Date of birth/Дата рождения | Egasi (2026-10-15): "shablonda muammo bor: talaba id, ism, familya, tug'ilgan kun/oy/yil". LH shabloni bitta F.I.Sh. ustuni va ortiqcha guruh/kurs/yo'nalish so'rardi, dekanat esa ism va familiyani alohida tutadi |
| **LL** | Botda shaxsiy ma'lumot tasdig'i. (1) Har savolda so'ralgan narsa qalin (`<b>`), ism va familiya savollari "faqat ismingizni (familiyangizsiz)" / "faqat familiyangizni (ismingizsiz)" + misol bilan. (2) Talaba ID'dan keyin darhol yangi qadam `identity_confirm` (ism, familiya, sana, ID alohida satrda): "Yo'q" — to'rt javob (va `registry_check`) tozalanib ismdan qaytadan; "Ha" — telefon va keyingilar. (3) Yakuniy tasdiqda "Yo'q" endi bandlikdan emas, ISMDAN boshlaydi (telefon, jins, hudud, yo'nalish, kurs javoblari qoladi); profil yaratilgan bo'lsa ham ism/ID qayta kiritiladi va `identity_confirm` dan so'ng talaba qatoriga yoziladi: web login yangi ID'ga ergashadi (band bo'lsa eskisi qoladi), reestr tasdig'i (reestrdan ham, xodim qo'lda bergani ham) yangi ma'lumot bo'yicha qaytadan hisoblanadi, jurnalga faqat o'zgargan maydon NOMLARI yoziladi. Xodim to'ldirsa savol berilmaydi | Egasi (2026-10-15): "Ism so'ralgan joyda ko'p talabalar adashib familyasini ham kiritmoqda ... ism so'ralganda urg'u berishimiz kerak ... tasdiqlash qismiga kelgach shu zahoti so'rashimiz kerak, agar yo'q desa ism familyadan qaytadan boshlanadi". Ikkala joyda ham so'rash tanlandi |
| **LM** | Eksport: hisobotlar (6 ta) `.xlsx` va `.pdf`, talabalar ro'yxati `.xlsx` — CSV yonida, CSV o'zgarishsiz. Ruxsat va sonlar CSV bilan BIR XIL (`ReportReader` / `CandidateReader`, dashboard funksiyalari); ustun nomlari va izoh so'rov tilida (`export.col.*`, `export.meta.*`, `export.title.*`), xlsx'da sarlavha qalin, son — son, qator muzlatilgan; talaba kiritgan `=...` matn formulaga aylanmaydi (katak MATN turida). PDF: DejaVu shrifti repo ichida (`app/assets/fonts`, kirill va o'zbek `o‘ g‘`), 5 dan ko'p ustun — gorizontal sahifa, sarlavha har sahifada. Audit: `report.export` / `student.export` + `format`. PDF faqat hisobotlar uchun (talabalar ro'yxati PDF emas) | Egasi (2026-10-15): "Excel va boshqa formatlarda eksport"; savolga: hisobotlar + talabalar ro'yxati Excel, hisobotlar uchun PDF ham. Oldin faqat CSV edi (Excel ochardi, lekin format, kirill va ko'p varaq yo'q) |
| **LN** | Eksport aniqlashtirildi (LM ni to'ldiradi). (1) Talabalar ro'yxati — FAQAT Excel (CSV talaba eksporti olib tashlandi), 9 ustun aynan: Talaba ID, Ism, Familiya, Jins, Yo'nalish, Kurs, Yosh (tug'ilgan sanadan to'liq yil, Toshkent kuni), Telefon, Hudud; butun ro'yxat (`GET /admin/students/export.xlsx` — sahifadagi qidiruv va filtrlar, sahifalarsiz, 20 000 gacha) va tanlanganlar (`POST` — shu 9 ustun). Filtrlar ro'yxat bilan BIR XIL bog'liqlik (`_student_filters`). (2) Arizalar bo'limi — `GET /admin/requests/export.xlsx`: bir ariza = bir qator, talabaning barcha ma'lumoti (ID, ism, familiya, sana, yosh, jins, telefon, pochta, yo'nalish, kurs, hudud, GPA, til, reestr, Telegram) + arizaning barcha maydoni (tur, holat, qiziqish, ish shakli, ma'qul hudud, boshlash sanasi, izoh, xodim javobi, ichki izoh, mas'ul, sanalar, yopish sababi) + oxirgi anketa javoblari (bandlik holati, ish joyi, lavozim, yordam, ulashish, izoh, taklif); qoralamalar chiqmaydi; filtr navbat bilan bir xil. Audit: `student.export` (`scope`: all/selected, filtr NOMLARI) va `request.export` | Egasi (2026-10-15): "talabalar ro'yxatini export qilish kerak excel faqat: talaba id, ism, familya, yo'nalish, kurs, yosh, telefon raqam, hudud" (+ keyin "jinsni ham qo'sh") va "arizalar bo'limida barcha ma'lumot ... talaba ma'lumoti va ariza ma'lumotlari barchasi bir rowda". Qidiruv matni shaxsiy ma'lumot bo'lishi mumkin — auditga qiymati emas, nomi yoziladi |
| **LO** | Majburiy amaliyot — alohida bo'lim (migratsiya 0029, faqat yangi jadvallar). Talaba STIR yuboradi (pullik KYB provayder, hozir `null` — topilmasa nom/manzil/telefon talabadan), ofis nuqtasini yuboradi, keyin Telegram jonli joylashuvi bo'yicha soat AVTOMATIK yoziladi: radius 150 m, sessiya kamida 60 daqiqa (qisqasi 0), kuniga ko'pi bilan 4 soat (0.5 shtat), kun Asia/Tashkent bo'yicha; grace 5 daq, signal uzilishi 15 daq. Xodim soatni, kompaniyani va ofis nuqtasini o'zgartira OLMAYDI — faqat normani belgilaydi (`PRACTICE_MANAGE`) va kuzatadi (`PRACTICE_READ`; officer + rahbar, texnik admin yo'q). Bot endpointlari faqat bot tokeni bilan; sweep xabarlari outbox orqali; anti-spoof belgilari faqat ko'rish uchun. Batafsil: `docs/majburiy-amaliyot.md` | Egasi (2026-10-30): "talaba amaliyot o'ta olishi kerak o'zi mustaqil ... xodim nazorat qilishi xato ... live location yoqib qo'yishi kerak va kompaniyaning ma'lum radiusidan chiqmasdan turishi kerak", "bu yangi bo'lim", "0.5 shtat bo'yicha, 150m". Eski `ttpu_crm` dagi `practice` modulidan ko'chirildi |

---

---

---

## 5. Bot-first ro'yxatdan o'tish — maqsad oqimi

```
/start (token yo'q, foydalanuvchi notanish)
  │
  ├─ til tanlash (UZ/RU/EN)
  │
  ├─ 1. pochta so'raladi          → @turin.uz tekshiriladi
  ├─ 2. pochtaga 6 xonali kod     → telegram_id HALI bog'lanmaydi  (qaror C)
  ├─ 3. talaba kodni botga yozadi
  ├─ 4. email_verified = TRUE  +  telegram_id bog'lanadi  (atomar)
  │
  ├─ 5. majburiy minimum (qarorlar J + M) — 7 savol:
  │       ism-familiya, talaba ID, yo'nalish (katalogdan), kurs/bitiruv yili,
  │       GPA, bandlik holati, ish izlash maqsadi
  │       (GPA majburiy: NULL bo'lsa saralash talabani jimgina chiqarib tashlaydi)
  │       └─ har qadamdan keyin qoralama DB'ga yoziladi (kamchilik #2)
  │
  ├─ 6. EmploymentSurvey avtomatik yaratiladi (qaror K, source="registration")
  │
  └─ asosiy menyu   |  profil to'liqligi: 45%

Keyin, ixtiyoriy va bosqichma-bosqich:
  GPA · tillar+darajalar · ko'nikmalar · joylashuv · ish rejimi ·
  boshlash imkoniyati · CV · portfolio · izoh
```

Parol o'rnatish / tiklash (qarorlar D, E, F):

```
WEB: pochtani kirit → har doim 202 (mavjudlikni oshkor qilmaydi)
  ├─ telegram_id bor  → BOT: "Parol o'rnatish so'rovi. Siz so'radingizmi? [Ha] [Yo'q]"
  │                      [Ha] → bot javobida havola: <web>/#/set-password?token=...
  └─ telegram_id yo'q → pochtaga havola (zaxira yo'l, qaror F)
       → WEB: yangi parol
```

`tokens.py` ga bitta yangi maqsad: `PURPOSE_PASSWORD_SET`. Polling kerak emas —
tasdiqdan keyin havolani bot o'zi beradi.

> **Diqqat (qaror D + mavjud himoya):** `auth.py:110` dagi izoh bo'yicha
> `POST /auth/register` mavjud qatorga hech qachon yozmaydi. Bu himoya bot orqali
> yaratilgan `password_hash IS NULL` qatorni ham qoplaydi — ya'ni begona odam uni
> "parolsiz" deb da'vo qila olmaydi. Parol o'rnatishning yagona yo'li — E oqimi.

---

## 6. Ma'lumotlar modeli — maqsad

Mantiqiy nomlar; amaldagi konvensiyaga moslashtiriladi.

| Obyekt | Holat | Izoh |
|---|---|---|
| `Company`, `CompanyContact` | **yangi** | `Job.company_name` matni FK bilan almashtiriladi (expand→backfill→constraint) |
| `EmploymentSurvey` | **yangi** | Append-only, `idempotency_key`, `source` (`registration`\|`survey`\|`placement`) |
| `EmploymentRequest` (ariza) | **yangi** | `type`, `status`, `assigned_to`, `submitted_at`, `due_at`, `closed_at`, `closure_reason`; qismli uniq: bir vaqtda bitta faol |
| `Application` → nomzodlik | **qisman** | Mavjud model kengaytiriladi (parallel jadval yaratilmaydi, reja §3). Biznes status va AI bahosi **ajratiladi** |
| `CandidateList`, `CandidateListMember` | **yangi** | uniq(`list`,`student`); qo'shish/olib tashlash tarixi |
| `ConsentRecord` | **yangi** | Talaba + korxona/vakansiya doirasi + ruxsat etilgan maydonlar + matn versiyasi + vaqt + bekor qilish |
| `StatusEvent` | **yangi** | `actor`, `timestamp`, `old_status`, `new_status`, `reason`, `source` — `AuditLog` bundan ajratiladi |
| `NotificationOutbox` | **yangi** | DB tranzaksiyasi bilan birga yoziladi, worker commitdan keyin yetkazadi |
| `FollowUpTask` | **yangi** | `SHARED` dan boshlanadi, sozlanadigan interval |
| `EmployerAccessLink` | **yangi** | Token + muddat + revoke + rotatsiya; xom token loglanmaydi |
| `StudentLanguage` | **yangi** | Qaror L — `Student.language_level` o'rnini bosadi |
| `Job` kengaytmasi | **qisman** | `company_id`, `visibility` (PUBLIC/PRIVATE), `owner_id`, `headcount`, `deadline` |
| `Student` kengaytmasi | **qisman** | `course_year`, joylashuv, ish rejimi, boshlash imkoniyati, `verified_by`/`verified_at`, `data_source` |
| `StudentRoster` | **qurilmaydi** | Qaror H — reyestr yo'q. Kelajakda kerak bo'lsa `data_source` allaqachon joyida |

---

## 7. Rollar va ruxsat matritsasi

Joriy: 3 rol. Reja §5 4 ta rol talab qiladi va **texnik adminning biznes vakolatini
avtomatik kengaytirishni taqiqlaydi**.

Bajarildi (Bosqich 1): `backend/app/core/permissions.py` — yagona haqiqat manbai.
Oq ro'yxat printsipi: matritsada yo'q rol **rad etiladi**.

| Ruxsat | STUDENT | OFFICER | HEAD | SUPER_ADMIN |
|---|:-:|:-:|:-:|:-:|
| `JOB_WRITE` | | ✅ | | |
| `JOB_READ_PRIVATE` | | ✅ | ✅ | |
| `CANDIDATE_READ` (PII bilan) | | ✅ | ✅ | |
| `SHORTLIST_RUN` | | ✅ | | |
| `CANDIDACY_OUTCOME` | | ✅ | | |
| `REQUEST_REVIEW` | | ✅ | | |
| `PROFILE_VERIFY` | | ✅ | | |
| `DOCUMENT_REVIEW` | | ✅ | | |
| `COMPANY_WRITE` | | ✅ | | |
| `LIST_MANAGE` | | ✅ | | |
| `LIST_SHARE` | | ✅ | | |
| `DOSSIER_EXPORT` | | ✅ | | |
| `REPORT_READ` | | ✅ | ✅ | |
| `CLOSURE_APPROVE` (rahbar tasdig'i, qaror KV) | | | ✅ | |
| `STAFF_TASK_ASSIGN` | | | ✅ | |
| `AUDIT_READ` | | | ✅ | ✅ |
| `USER_ADMIN` | | | | ✅ |
| `CATALOG_WRITE` | | | | ✅ |

**`STUDENT` da birorta ham xodim ruxsati yo'q** — talaba o'z ma'lumotiga **egalik**
tekshiruvi orqali kiradi (`student_id == user.student.id`), rol orqali emas.
Egalikni ruxsat bilan almashtirib bo'lmaydi: aks holda bir talaba boshqasining
arizasini ko'rardi.

**`SUPER_ADMIN` (texnik) biznes amallarini bajara olmaydi** — reja §5 talabi.
Seed uchta xodim hisobini yaratadi: `admin` (officer), `rahbar` (head),
`super` (texnik).

---

## 8. Holat o'tishlari

**Ariza** (`EmploymentRequest`) — nomzodlik statuslaridan **mustaqil**:

```
DRAFT → SUBMITTED → IN_REVIEW → NEEDS_INFO ⇄ IN_REVIEW
                             → ELIGIBLE_POOL
                             → CLOSED  (closure_reason MAJBURIY)
```

**Nomzodlik** (`Application` kengaytmasi):

```
INTERNAL → INVITED → CONSENTED → SHARED → INTERVIEW → OFFERED → STARTED
                   → DECLINED
terminal: REJECTED · WITHDRAWN · CANCELLED  (sabab majburiy)
```

Bosqichni o'tkazib yuborish mumkin, lekin **sabab + audit** talab qilinadi.

**Vakansiya**: lifecycle (`DRAFT`/`ACTIVE`/`CLOSED`/`ARCHIVED`) va ko'rinish
(`PUBLIC`/`PRIVATE`) — **ikki alohida maydon**.

---

## 9. Migratsiya yo'li

Ma'lumot saqlanadi. `expand → backfill → constraint`:

1. **Expand** — yangi jadvallar va nullable ustunlar qo'shiladi; eski ustunlar qoladi
2. **Backfill** — `Job.company_name` matnidan `Company` qatorlari yaratiladi va
   `company_id` to'ldiriladi; `Student.language_level` → `StudentLanguage`;
   mavjud `Application.status` yangi nomzodlik statuslariga xaritalanadi
3. **Constraint** — `NOT NULL`, unique va FK qo'yiladi; eski ustunlar keyingi
   relizda o'chiriladi

`AppStatus` xaritasi (backfill uchun taklif, Bosqich 1 da tasdiqlanadi):

| Eski | Yangi |
|---|---|
| `APPLIED` | `INTERNAL` |
| `SHORTLISTED` | `INTERNAL` |
| `RECOMMENDED` | `SHARED` |
| `ACCEPTED` | `OFFERED` |
| `REJECTED` | `REJECTED` |

> `ACCEPTED` → `OFFERED` (`STARTED` emas): eski ma'lumot ish boshlaganini
> tasdiqlamaydi. `STARTED` faqat xodim qo'lda qayd etganda qo'yiladi (reja §9).

Korxona/talaba o'chirilishi: kaskad **ishlatilmaydi** — arxivlash yoki cheklash,
audit yo'qolmasin (reja §5).

---

## 10. Ochiq savollar

| # | Savol | Kimga |
|---|---|---|
| 2 | ~~TTPU'da nechta yo'nalish bor?~~ **HAL QILINDI (2026-09-18):** foydalanuvchi bilmaydi, keyinchalik to'ldiriladi, har yili o'zgarishi mumkin. Katalogda hozir 4 ta o'rinbosar yozuv turadi; `POST /api/v1/catalog` bilan migratsiyasiz to'ldiriladi (migratsiya `0006`) | — |
| 3 | Bitiruvchi (alumni) `@turin.uz` pochtasi o'chiriladimi? Agar ha — qaror B/F ular uchun ishlamaydi | biznes |
| 4 | ~~Korxonaga ko'rsatiladigan maydonlar ro'yxati~~ **HAL QILINDI (2026-09-19, qaror V):** standart to'plam kodda (`DEFAULT_ALLOWED_FIELDS`), o'zgartirish uchun mexanizm tayyor | — |
| 5 | Follow-up intervallari: 2/5/7 kun boshlang'ich taklif. Tasdiqlanadimi? | biznes |
| 6 | Katalogga yo'nalish qo'shish huquqi kimda? Hozir `CATALOG_WRITE` = {`DEPARTMENT_HEAD`, `SUPER_ADMIN`}, ya'ni vakansiya yaratadigan `PLACEMENT_OFFICER` yangi yo'nalish qo'sha olmaydi | biznes |

---

**1-savol HAL QILINDI (2026-09-18):** katalog jadvali tanlandi (`catalog_items`,
`type` = PROGRAM/REGION/INDUSTRY). Sabab: 4 ta enum + har o'zgarishda migratsiya
yozishdan arzon, referens ham shu yo'ldan borgan.

**2-savol ham HAL QILINDI (2026-09-18):** foydalanuvchi yo'nalishlar ro'yxatini
bilmaydi, u **keyinchalik to'ldiriladi** va **har yili o'zgarishi mumkin**.

Shundan kelib chiqib: har yili o'zgaradigan ro'yxat PostgreSQL ENUM'da yashay
olmaydi (har yangi qiymat — migratsiya; `ALTER TYPE` dan qiymat o'chirib
bo'lmaydi). Shuning uchun `students.department` va `jobs.target_department`
katalog FK'siga ko'chiriladi (migratsiya `0006`) va administrator ro'yxatni
`POST/PATCH /api/v1/catalog` orqali migratsiyasiz to'ldiradi.

Enum **faqat** `cefr_level` uchun qoladi — saralash SQL'i uning TARTIBIGA
tayanadi (`language_level >= min_language_level`, `shortlisting_tasks.py:89`).
`department` esa faqat tenglik bilan solishtirilgani uchun (`:82`) ko'chirish
saralashga ta'sir qilmaydi.

---

## 11. Tekshiruv natijalari

`docs/implementation-progress.md` ga qarang.
