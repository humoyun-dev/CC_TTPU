# E2E sinov hisoboti — 2026-09-30

Tizim demo akkauntlar bilan **uchdan-uchga** brauzerda bosib chiqildi (Playwright):
talaba ilovasi, xodim ilovasi (koordinator, rahbar, texnik admin) va korxona havolasi.
Uch til (UZ / RU / EN) avtomatik skaner bilan tekshirildi.

## Qanday sinaldi

| Narsa | Qiymat |
|---|---|
| Backend | `backend/docker-compose.yml` — db, redis, minio, api, worker; **beat va bot YO'Q** |
| Tashqi xabarlar | `TELEGRAM_BOT_TOKEN` soxta, `SMTP_HOST` bo'sh — hech narsa tashqariga ketmadi |
| Bot qadamlari | API orqali simulyatsiya: `/auth/register/web/confirm`, `/auth/telegram/login/confirm` |
| API porti | 18000 (8000 ni ish loyihasi band qilgan) |
| Ilovalar | talaba `localhost:5173`, xodim `localhost:5174` (Vite dev) |
| AI | Gemini HAQIQIY: hujjat tekshiruvi, CV tahlili, saralash, maslahat |
| Reestr | Demo Excel (6 talaba) `scripts.import_registry` bilan |

## Bosib chiqilgan oqim

Reestr importi → web'da ro'yxatdan o'tish → bot tasdig'i → parol → profil
(ko'nikma, loyiha) → CV yuklash → AI tekshiruvi → CV tahlili → bandlik arizasi
(qoralama, yuborish) → vakansiya yaratish → AI saralash → nomzodlar ro'yxati →
rozilik (hujjat bilan) → korxonaga taqdim etish → korxona havolasi (ko'rish,
yuklab olish, fikr) → suhbat → taklif → ishni boshladi → rozilikni bekor qilish.
Qo'shimcha: Telegram orqali kirish, parol tiklash, hisobotlar (8 tab, 5 CSV),
Hujjat auditi, ro'yxatdan qo'lda tasdiqlash, katalog, tizim holati.

## Tuzatildi

### Xavfsizlik va ma'lumot yaxlitligi

1. **Web ro'yxatdan o'tish reestrni sanasiz tekshirardi.** `registry_service.lookup`
   sanani faqat berilganda solishtirardi; web formada sana yo'q edi — ID + ism
   (ikkisi ham oson topiladi) yetib qolardi, 0022 qoidasi chetlab o'tilardi.
   Endi reestrda sana bo'lsa u majburiy; web formaga tug'ilgan sana qo'shildi.
2. **Kelajakdagi suhbat "bo'ldi" deb qabul qilinardi** va nomzodlik "Suhbat bo'ldi"
   ga o'tib voronkani buzardi. Endi 422; erta o'tgan suhbat avval haqiqiy vaqtga
   ko'chiriladi (bitta so'rovda ham mumkin, "belgilandi" xabari ketmaydi).
3. **Pilot KPI "roziliksiz hujjat ochilishi" har doim 0 edi.** `record()` muvaffaqiyatni
   `"ok"` yozadi, hisobot `outcome IS NULL` qidirardi. Xatoni test yashirgan edi —
   u jurnal qatorini qo'lda `outcome=None` bilan yaratardi. Endi yagona
   `employer_link_service.SUCCEEDED` sharti; test ishlab chiqarish yo'lidan yozadi.

### Oqim to'xtaydigan joylar

4. **AI tasdiqlagan hujjat xodim navbatiga tushmasdi**, `is_shareable` esa xodim
   tasdig'ini talab qiladi — AI ishonch bilan tasdiqlagan CV **hech qachon**
   korxonaga ochilmasdi. Endi Hujjat auditi va ish joyi: `NEEDS_REVIEW` yoki
   `AI_VERIFIED` + xodim ko'rmagan (`document_service.AWAITING_STAFF`).
5. **Hisobotlar sahifasi tab almashganda qulardi** (oq ekran). `useApi` parametr
   o'zgargan birinchi renderda ESKI ma'lumotni qaytarardi. Endi natija o'z kaliti
   bilan saqlanadi (ikkala ilova).
6. **Telefondan PDF CV yuklab bo'lmasdi**: `capture="environment"` kamerani majburan ochardi.

### Vaqt mintaqasi

7. Bosh sahifa davr oynasi UTC sanasi edi — Toshkentda 00:00–05:00 orasida bugungi
   "ish boshladi" ko'rinmasdi (`localIsoDate`).
8. "Ishni boshladi" uchun "kelajak" tekshiruvi server (UTC) sanasi bilan edi.
9. Korxona sahifasida havola muddati UTC sanasi — admin 14.10, korxona 13.10.

### Til (i18n)

10. Backend `Accept-Language` ni e'tiborsiz qoldirardi — tilsiz `t()` doim o'zbekcha
    (ContextVar + sof ASGI middleware).
11. Talabaning "Keyingi qadamlar", "Tayyorlanish", "CV tahlili" matnlari profil
    tilida edi; endi web'da UI tili, botda profil tili (`request_language_or`).
12. Talabaga ko'rinadigan 24 ta backend xatosi qattiq o'zbekcha edi → 3 til, KS ohangi.
13. 31 joyda tarmoq xatosida xom `"error"` so'zi chiqardi → `errorText()`.
14. Xom kodlar: hujjat holati, nomzodlik holati, saralash natijasi (inglizcha),
    havola jurnali amallari va rad sabablari, outbox holatlari, rozilik kanali,
    korxona sahifasida `RESUME_CV` (fayl `RESUME_CV.bin` bo'lib yuklanardi).
15. "Ishni boshladi" xatosida xom maydon nomlari (`started_company_id`).

### UX va boshqalar

16. Vakansiya formasida ikki maydon bir xil "Korxona (reestrdan)" nomida edi.
17. Rozilikni bekor qilish oynasida "Bekor qilish" va "Rozilikni bekor qilish"
    yonma-yon edi — o'zbekchada bir xil fe'l. Endi "Roziligimni qoldiraman".
18. Hujjat auditida AI ma'lumoti xom JSON edi (ikki marta takror) → o'qiladigan
    maydonlar, holat tegi (AI shubha / xodim tasdig'ini kutmoqda).
19. `import_registry`: kichik varaqda sarlavha qatori kurs va sana ustunini yashirardi.
20. CSV metasarlavhasida Python lug'ati va `None` so'zi.
21. `<a><button>` ichma-ich (Nomzodlar, Hujjatni ochish) → `Button asChild`.
22. Korxonalar: "Arxivlangalarni" matn xatosi, keyingi qadam sanasi ISO formatda.
23. `test_m41` natijasi DB holatiga bog'liq edi (reestr bo'sh → 409, to'la → 403).

Har backend tuzatishining regressiya testi bor va eski kodda yiqilishi tekshirildi
(`tests/test_m42.py`, `test_m32`, `test_m30`, `test_m38`, `test_m15`).

## Qoldi (keyingi ish)

- Xodimga ko'rinadigan ~41 ta backend xatosi hali qattiq o'zbekcha
  (`candidate_list_service`, `admin`, `company_service`, `candidacy_service`, ...).
- Web orqali ro'yxatdan o'tgan talaba profilida botga mo'ljallangan matnlar
  ("Botda hali javob bermagan", "O'tkazib yuborilgan").
- Reestrda yo'q talabani qo'lda tasdiqlash — tasdiq oynasi va "nima tekshirildi" izohi yo'q.
- Rozilik kartasi qaysi hujjatga ruxsat berilganini ko'rsatmaydi.
- "Tayyorlanish" paneli ariza topshirilgandan keyin ham "ariza topshirishingiz mumkin" deydi.
- Korxona yaratilganda tasdiq xabari (toast) yo'q.
- Parol tiklash Telegram xabarini outbox'siz yuboradi (ataylab bo'lishi mumkin — tugma vaqtga sezgir).
- AI maslahatchi profilni hisobga olmaydi; CV tahlili 30–40 soniya, faqat "Yuklanmoqda...".

## Muhitga oid (kod xatosi emas)

- `TELEGRAM_BOT_USERNAME` bo'lmasa "Telegram botni ochish" havolasi bo'sh.
- Dev MinIO KMS kaliti eski volume bilan mos emas (ogohlantirish; yuklash ishlaydi).
- Dev `api` image'ida `openpyxl` yo'q edi — `docker compose build` tarmoqda osilib qoldi.
- GitGuardian PR #24 dagi "Generic Password" — `login.setPasswordAction` tugma matni, noto'g'ri signal.
