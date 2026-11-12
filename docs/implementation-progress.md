# Bandlik CRM — bajarilgan ish va keyingi qadam

> Reja: `docs/TTPU_AI_Agent_Ish_Rejasi.md` (bosqich 0–9) va `docs/12-haftalik-reja.md`
> · Spetsifikatsiya: `docs/employment-crm-spec.md`
>
> Qoida: **tekshirilmagan narsa "ishlaydi" deb yozilmaydi.** Har bandda qanday
> tekshirilgani va haqiqiy natija ko'rsatiladi.

---

## Holat jadvali

| Bosqich | Nomi | Holat |
|---|---|---|
| 0 | Joriy tizim auditi | ✅ bajarildi (2026-09-18) |
| 1 | Ma'lumotlar modeli, rollar, audit | ✅ bajarildi (2026-09-18) |
| 2 | Profil, so'rovnoma, ariza | ✅ bajarildi (2026-09-18) |
| 3 | Korxonalar va yopiq vakansiyalar | ✅ bajarildi (2026-09-18) |
| 4 | Nomzodlar ro'yxati va rozilik | ✅ bajarildi (2026-09-19) |
| 5 | Xabarnoma + qo'lda natija — **Reliz 1** | ✅ bajarildi (2026-09-19) |
| 6 | Korxona uchun maxsus havola | ✅ bajarildi (2026-09-20) |
| 7 | Avtomatik kuzatuv va xodim vazifalari | ✅ bajarildi (2026-09-20) |
| 8 | Hisobotlar va eksport | ✅ bajarildi (2026-09-20) |
| 9 | AI va operatsion mustahkamlash | ✅ bajarildi (2026-09-20) |

**12 haftalik reja** (`docs/12-haftalik-reja.md`):

| Bosqich | Nomi | Holat |
|---|---|---|
| 1 | Pilotga tayyorlash | ✅ bajarildi (2026-09-21, PR #12–#13) |
| 2 | Koordinator ish joyi | ✅ bajarildi (2026-09-24): ommaviy amallar va muddat eslatmasi (PR #15), korxonalar bilan aloqa tarixi (0018) |
| 3 | Muhandislik profili va izohli saralash | ✅ bajarildi (2026-09-24): katalog, afzal talablar, izohli moslik, xodim tuzatishi, sertifikatning 4 holati, loyihalar, AI baholash to'plami (0019) |
| 4 | Korxona bilan ishga olish jarayoni | ✅ bajarildi (2026-09-24): korxona fikri, suhbatlar va eslatmalar, rad sababi kodlari, taklif tafsiloti, yagona vaqt chizig'i (0020) |
| 5 | Talaba uchun karyera yordami | ✅ bajarildi (2026-09-24): keyingi qadamlar, vakansiyaga tayyorgarlik, CV tahlili, vakansiya bo'yicha sinov suhbati (web + bot) |
| 6 | Bandlik analitikasi va pilot bahosi | ✅ bajarildi (2026-09-24): pilot suratlari va maqsadlar bilan taqqoslash, raqamdan yozuvga, saralash bosqichlari, joylashish manbasi, fakultet kesimi (0021) |
| — | Parallel: AI rejimi (bulutli, xarajat cheklovlari), talabalar reestri | ✅ (2026-09-23) |
| — | Botda ro'yxatdan o'tish anketasi (egasi oqimi), AI yordamchi chegarasi | ✅ (2026-09-24, 0022) |

---

## Telegram Mini App kirishi — PR #47 (2026-11-11)

Migratsiya yo'q. Staging'da haqiqiy Telegram (web.telegram.org/a, @ttpu_career_center_bot)
orqali topildi va shu yerda tasdiqlandi.

| Qism | Qilingani |
|---|---|
| Nuqson | `core/security.verify_telegram_init_data` `signature` maydonini data-check-string'dan olib tashlardi; bot token HMAC'ida faqat `hash` chiqariladi (`signature` — faqat Ed25519 uchun). Yangi mijozlar `signature` yuboradi → Mini App'da har kirish 401, talaba jim login formasida qolardi |
| Veb | `lib/telegram.ts`; Mini App'da forma o'rniga "Telegram orqali kirilmoqda…", xato server matni bilan ko'rinadi; chiqqandan keyin initData bilan qayta kirib qolmaydi (sessionStorage); `ready()/expand()` |
| Bot | `TELEGRAM_MINI_APP_MENU=true` bo'lsa ishga tushganda global "Kabinet" menyu tugmasi (`PUBLIC_BASE_URL`, faqat https; xato botni to'xtatmaydi). Standart o'chiq |
| Testlar | `test_m66` (8): `signature` bilan haqiqiy mijoz holati (eski kodda yiqiladi), `signature` siz, `signature` hash qamrovida, begona token; menyu tugmasi 4 holat |
| Tekshiruv | Staging: `signature` li initData bilan `/auth/telegram` → 200, Mini App ichida kabinet ochildi. 2026-11-12: serverda `TELEGRAM_MINI_APP_MENU=true`, `getChatMenuButton` → `web_app "Kabinet"` |

## Majburiy amaliyot — talabaga progress — PR #46 (2026-11-10)

Migratsiya yo'q. Spec: `docs/majburiy-amaliyot.md` §3.1.

| Qism | Qilingani |
|---|---|
| Bot | hududga kirganda bitta progress xabari, o'zi yangilanadi (5 daq throttle), sessiya yopilganda "Sessiya yopildi"; menyuda oxirgi 5 kun, qolgan vaqt/kun, "kuniga qancha kerak" va limitdan oshsa ogohlantirish. Xato soat hisobiga ta'sir qilmaydi |
| API | `GET /my-practice` — talaba JWT, faqat o'qish; "qolgan" ochiq sessiyani ham hisobga oladi |
| Veb | "Majburiy amaliyot" sahifasi (faqat norma belgilangan talabaga menyuda); "0 soat 47 daq" o'rniga "47 daq"; bugungi qator ochiq sessiyani ham ko'rsatadi (PR #47) |
| Testlar | `test_m65` ga 5 test |
| Tekshiruv | Staging'da demo talabalar (DM249xx) bilan veb va bot ko'rinishi tekshirildi; demo ma'lumot 2026-11-12 da o'chirildi (oldidan `pg_dump`) |

## Majburiy amaliyot — qaror LO (2026-10-30)

Migratsiya 0029 (faqat yangi jadvallar: `practice_companies`, `practice_lookup_logs`,
`practice_requirements`, `student_practices`, `practice_sessions`, `practice_pings`).
Eski `ttpu_crm` dagi `practice` modulidan ko'chirildi. Spec: `docs/majburiy-amaliyot.md`.

| Qism | Qilingani |
|---|---|
| Dvigatel | `services/practice_engine.py` — ping → sessiya → daqiqa; min 60 daq, kuniga 4 soat, Toshkent kuni, grace, signal uzilishi, ish vaqti oynasi, anti-spoof belgilari |
| Ariza | `services/practice_service.py` — STIR qidiruvi (almashtiriladigan provayder, kesh, kunlik limit, jurnal), qo'lda kompaniya, ofis nuqtasi (bir marta o'zgartirish), geokod belgisi |
| API | `/practice/*` — faqat bot tokeni; `/admin/practice/*` — normalar CRUD, progress, sessiyalar, kompaniyalar, Excel |
| Worker | `practice_tasks.sweep` (beat, 60 s) — jim sessiyalarni yopadi, muddati o'tganini `failed`, xabar outbox orqali |
| Bot | menyuda "📍 Majburiy amaliyot"; rozilik → STIR → karta/qo'lda → ofis nuqtasi; `message` + `edited_message` jonli joylashuv; `edited_message` ga ham private filtr |
| Admin | "Majburiy amaliyot" sahifasi: Progress / Normalar / Kompaniyalar |
| Ko'rib chiqish | mustaqil review 7 nuqson topdi va tuzatildi: Excel formula injeksiyasi, 1-sentabrda kurs oshganda amaliyot yo'qolishi, kamaytirilgan normada FAILED, `requests` menyusi oqimdan chiqarmasligi, talaba kiritgan kompaniya hamma uchun qotishi, tasdiqlanmaganga har live yangilanishda xabar, sweep testlari umumiy bazani o'zgartirishi; har biriga regressiya testi (eski kodda yiqiladi) |
| Testlar | `test_m65` (28): radius chegarasi, 59/60 daqiqa, grace qaytish, signal uzilishi, 4 soatda kesish va minimumni kutish, ertasi kun, bajarildi, rad etishlar, yarim tun, ish vaqti, belgilar soatga ta'sir qilmaydi, sweep + outbox, failed; JWT bilan ping 403, to'liq bot oqimi, kesh/limit, admin ruxsatlari va eksport, bot matnlari 3 tilda |

Ochiq (F0): KYB provayder tanlanmagan (`null`), geocoder o'chiq, live location chastotasi
haqiqiy telefonlarda o'lchanmagan, radius chegarasida tebranish (chiqish buferi) hal
qilinmagan, staging'da haqiqiy norma hali yaratilmagan.

## Claude — Gemini zaxirasi — qaror LI (2026-10-15)

Spec: `docs/superpowers/specs/2026-10-15-claude-zaxira-design.md` · reja:
`docs/superpowers/plans/2026-10-15-claude-zaxira.md` · migratsiya yo'q.

| Qism | Qilingani |
|---|---|
| Provayder | `providers/anthropic.py` — Haiku/Sonnet, kuch `low`, harorat yo'q, `messages.create` + `output_config.format` (qo'lda tekshiriladi; sxemaga mos kelmagan javob ham sanaladi), `max_tokens`=16000; PDF → document, rasm → image; suhbat navbati normallashadi |
| Zanjir | `fallback.py` — Gemini → Haiku → Sonnet; `FatalAIError` to'xtatadi, `ProviderSkipped` o'tkazadi; embedding faqat Gemini; `factory.py` kalit bo'lsa quradi |
| Umumiy | `output_schemas.py` (javob sxemalari), `prompts.chat_system` / `resume_prompt` |
| Sarf | `budget.py`: Sonnet kunlik chegarasi (`take_slot`), javob bergan modellar, Claude tokenlari va ≈ $ → admin "Ops" |
| Baholash | `scripts.ai_eval --model claude-haiku-5-5` |
| Testlar | `test_m61` |

---

## Xodim reestrni shablon bilan yuklaydi — qaror LH (2026-10-14)

Spec: `docs/superpowers/specs/2026-10-14-reestr-yuklash-design.md` · reja:
`docs/superpowers/plans/2026-10-14-reestr-yuklash.md` · migratsiya yo'q. Egasining uch qismli
so'rovining 2-qismi.

| Qism | Qilingani |
|---|---|
| Ruxsat | `Perm.REGISTRY_IMPORT` → koordinator, rahbar; 2026-10-15 dan texnik admin ham (qaror LJ) |
| Shablon | 2026-10-15 dan: Talaba ID, Ism, Familiya, Tug'ilgan sana (kun/oy/yil); ID va sana ustuni matn formatida; eski F.I.Sh. va guruh/kurs/yo'nalish ustunlari qabul qilinadi (qaror LK) |
| Backend | `services/registry_import.py` (shablon, `parse`, `preview`, `lock`, `replace_snapshot`); `registry_service.match` — lookup va ko'rib chiqish uchun bitta qoida; `endpoints/registry.py` (`GET /admin/registry`, `/template`, `POST /preview`, `/import`) |
| CLI | `scripts/import_registry.py` mazmun bo'yicha o'qishda qoladi, yozish `replace_snapshot` orqali; ommaviy "kelib tasdiqlang" olib tashlandi |
| Admin | "Talabalar reestri" sahifasi (`#/registry`): holat, shablon, ko'rib chiqish (xatolar jadvali yoki kartalar), katta qisqarishda majburiy belgi, 409 da avtomatik qayta tekshiruv; jurnal toifasi `registry.` |
| Testlar | `test_m60`: moslash qoidasi, shablon aylanmasi, sarlavha tillari, Excel katak shakllari, xatolar, takrorlar, ko'rib chiqish = import, xabar faqat yangi tasdiqlanganga, tasdiq saqlanishi, CLI yo'li, ruxsatlar, token/qayta yuklash, katta qisqarish, xato va yarim yo'lda yiqilishda reestr o'zgarmasligi, 413 |

---

## Talabalar va arizalar eksporti — qaror LN (2026-10-15)

Migratsiya yo'q. LM ni aniqlashtiradi: talabalar ro'yxati faqat Excel (CSV olib tashlandi).

| Qism | Qilingani |
|---|---|
| Talabalar | 9 ustun (ID, ism, familiya, jins, yo'nalish, kurs, yosh, telefon, hudud); butun ro'yxat (filtr bo'yicha, sahifalarsiz) va tanlanganlar |
| Arizalar | `GET /admin/requests/export.xlsx` — bir ariza = bir qator: talaba + ariza + oxirgi anketa (36 ustun); filtr navbat bilan bir xil |
| Til | ustun nomi va qiymatlar (jins, kurs, tur, holat, ish shakli) so'rov tilida (`export.col.*`, `export.val.*`) |
| Testlar | `test_m64`: aynan 9 ustun va tartib, yosh, til; butun ro'yxat filtrga ergashadi; CSV yo'q; arizada talaba+ariza+anketa bir qatorda, qoralama chiqmaydi, ichki izoh bor, filtr, audit, ruxsat |

## Excel va PDF eksport — qaror LM (2026-10-15)

Migratsiya yo'q. Egasining uch qismli so'rovining 3-qismi ("Excel va boshqa formatlarda eksport").

| Qism | Qilingani |
|---|---|
| Hisobotlar | `GET /admin/reports/{name}.xlsx` va `.pdf` (summary, companies, students, staff, funnel, shortlisting); CSV va dashboard bilan bir xil ruxsat va sonlar |
| Talabalar | `POST /admin/students/export.xlsx` (tanlanganlar; jadval, profil menyusi); ruxsat va audit CSV bilan bir xil |
| Xlsx | qalin sarlavha, muzlatilgan qator, filtr, ustun kengligi, son — son; formula-matn katagi MATN turida |
| PDF | `app/services/export_service.py`, reportlab + DejaVu (kirill va o'zbek harflari), gorizontal sahifa, jadval sarlavhasi har sahifada |
| Til | ustun nomlari va izoh so'rov tilida; admin `Accept-Language` yuboradi |
| Testlar | `test_m63`: xlsx — izoh/sarlavha/son, formula himoyasi; pdf — kirill, ko'p sahifa sarlavhasi; endpoint — CSV bilan bir xil sonlar, til, ruxsat, 404, audit `format` |

## Xodim talabani tahrirlaydi — qaror LG (2026-10-08)

Spec: `docs/superpowers/specs/2026-10-08-talaba-tahrirlash-design.md` · reja:
`docs/superpowers/plans/2026-10-08-talaba-tahrirlash.md` · migratsiya yo'q. Egasining uch qismli
so'rovining 1-qismi (2 — reestrni shablon bilan yuklash, 3 — Excel va boshqa formatlarda eksport).

| Qism | Qilingani |
|---|---|
| Ruxsat | `STUDENT_EDIT` — koordinator va bo'lim rahbari; texnik admin va talaba 403 |
| Asosiy maydonlar | `PATCH /admin/students/{id}`: shaxs, aloqa, o'quv va boshqa maydonlar; `null` — bo'shatish (ism, ID, yo'nalish majburiy); `expected_version` (maydonlar barmoq izi) mos kelmasa 412; band ID (normallashtirilgan) va email — 409; arxivdagi talaba — 409; katalogda yo'q yo'nalish/hudud — 422 |
| Ro'yxatlar | Ko'nikma (katalog kanoni, `source=STAFF`, tasdiq belgisi), til (kod + CEFR), loyiha — qo'shish, o'zgartirish, o'chirish |
| Bandlik | Yangi `SURVEY` qatori, `recorded_by` = xodim, `answers.via = staff`; eskilari tarix |
| Yon ta'sirlar | Jurnal (`student.edit` — eski → yangi; ro'yxatlar uchun alohida amallar), vektor eskiradi, reestr qoidasi (tasdiqlangan qoladi va `registry_verified_by` = xodim; tasdiqlanmagani qayta solishtiriladi), talaba ID o'zgarsa web login ergashadi |
| Xabar | `notify.profile_edited` — bitta yig'ma xabar, 10 daqiqa kechiktiriladi; faqat maydon nomlari (talaba tilida), qiymatlar yo'q; yuborilgandan keyingi tahrir — yangi xabar |
| Admin UI | Talaba profilida joyida tahrirlash: qalam, Enter/✓, Esc/✕, xato maydon tagida; ko'nikma/til belgilari, loyihalar bo'limi, "Tarix" tabida bandlik formasi; saqlashda sahifa skeletonga o'tmaydi |

### Tekshiruv

- `test_m59` (18 test): yig'ma xabar va `render` ro'yxati, ruxsatlar (koordinator, rahbar 200; talaba, texnik admin 403), saqlash + jurnal + vektor + xabarda qiymat yo'qligi, o'zgarmagan qiymat (3.70 → 3.7) jurnalga tushmasligi, 422/409/412 holatlari va bo'shatish, reestr qoidasi va login, ro'yxatlar va bandlik.
- Jonli (dev, brauzer): telefon Enter bilan saqlandi; GPA = 7 — xato maydon tagida, sahifa yangilanmadi; ko'nikma (`STAFF`), loyiha, bandlik ("Ishlaydi — Uzauto") qo'shildi; jurnalda 4 amal; outbox'da BITTA kechiktirilgan `notify.profile_edited` (4 maydon).
- Yakuniy review (alohida reviewer) topilmalari tuzatildi va testlangan: xodim qo'ygan pochta `email_verified=false` bo'lgani uchun eski parolli talaba hisobi `/auth/register` orqali egallanishi mumkin edi (endi xodim kafolatlaydi, faqat `@turin.uz`); eskirganlik `updated_at` bilan tekshirilgani uchun worker vektor belgisini tozalagach (DB trigger) har tahrir soxta 412 olardi (endi maydonlar barmoq izi); o'zgarmagan qiymat ham qatorga yozilardi; korxonasiz "Ishlaydi" 500 berardi (endi 422); texnik admin jurnalda talaba telefon/pochtasini ko'rardi; kursi yo'q talabada kurs tanlovi 0 yuborardi. Jonli: bo'sh kursdan 1-kurs va darhol telefon — ikkalasi xatosiz.
- Review'ning qolgan kamchiliklari (alohida PR): loyiha `title`/`skills` = `null` 500 o'rniga 422, bo'sh nomlar va noto'g'ri til kodi rad etiladi; havolalar faqat `http(s)` (sxemasiz manzilga `https://` qo'shiladi, `javascript:` rad etiladi — talaba loyihalarida ham); tahrir reestr bo'yicha tasdiqlasa jurnal + botga `notify.registry_verified` (`registration_service.announce_verified`, qo'lda tasdiqlash bilan umumiy), tasdiqlangan talabaning reestr bog'lanishi yangi ID'ga o'tadi; login yo'q bo'lsa ham yangi ID'dan beriladi; yig'ma xabar ko'pi bilan 1 soat kutadi va yangi maydon qo'shilsa yana o'qilmagan bo'ladi; jurnal yozuvlarida IP; yangi amallar uchun `audit.*` yorliqlari; admin: 422 xatolari uch tilda tushunarli matn (`validationText`), GPA "3,5" qabul qilinadi, ikki marta bosishdan himoya, loyiha havolasi va ko'nikmalari tahrirlanadi, reestr izohi holatga qarab, so'rov ketayotganda Esc yo'q; `test_m58` keshi tufayli qayta ishga tushirishda yiqilmaydi. `test_m59` — 18 test; CI nusxasi 643 passed.

---

## Talaba xotirasi — qaror LF (2026-10-08)

Spec: `docs/superpowers/specs/2026-10-08-talaba-xotirasi-design.md` · reja:
`docs/superpowers/plans/2026-10-08-talaba-xotirasi.md` · migratsiya 0028.

| Qism | Qilingani |
|---|---|
| Xulosa | `student_memories`: 5 maydon (maqsadlar, qiziqishlar, xavotirlar, berilgan maslahatlar, keyingi qadamlar), ≤5 band × ≤160 belgi; to'liq suhbat saqlanmaydi — faqat xulosaga hali kirmagan ≤16 xabarlik tozalangan bufer |
| Yangilash | Har 3 career xabarida commit'dan keyin `memory_tasks.update_memory` (yengil zanjir): eski xulosa + oxirgi 8 xabar → JSON; `scrub_text`; buzuq JSON yoki AI xatosida eski xulosa qoladi |
| Chat | AI'siz anonim profil (yo'nalish, kurs, GPA, bandlik, ko'nikmalar, tillar, loyihalar, CV, ochiq arizalar, nomzodliklar) + xulosa; xulosa bor bo'lsa oyna 16 → 6 |
| Ko'rinish | Admin talaba profilida "Yordamchi xulosasi" (`CANDIDATE_READ`); talaba endpointlarida yo'q |
| Ogohlantirish | Botda "Karyera maslahati" ochilganda va web chatining bo'sh holatida, uch tilda |

### Tekshiruv

- `test_m58` (20 test): sxema va kaskad, tozalash va chegaralar, JSON tahlili, har 3-xabarda navbat, broker xatosi, birlashtirish va xatoda eski xulosa, profilning foydaliligi va anonimligi (ism, telefon, talaba ID, korxona nomi yo'q), oyna 16/6, faqat talabaning career xabarlari hisoblanadi, koordinator ko'radi va talaba ko'rmaydi, ogohlantirish uch tilda.
- Yakuniy review (alohida reviewer) topilmalari tuzatildi va testlangan: CV xulosasi va bio'dagi ism-familiya AI'ga ketardi (dev bazadagi haqiqiy CV'da tasdiqlangan; `strip_names`, `cv_review` ham); vakansiyali sinov suhbati xulosaga tushardi; suhbat oxiridagi xabarlar xulosaga kirmasdi va hisoblagich yangilanishdan oldin nolga tushardi (endi bufer + qisqa oyna faqat xulosa yangi bo'lsa); qisman JSON maydonlarni o'chirardi; sezgir mavzular (sog'liq, oila, din…) yozilishi taqiqlandi. Jonli: haqiqiy CV'da ism profilga tushmadi; 2 xabar bilan tugagan suhbatdagi maqsad keyingi suhbatdan keyin xulosaga kirdi.
- Jonli (dev, haqiqiy kalit): 4 xabarli suhbatdan keyin xulosa paydo bo'ldi (maqsad "backend dasturchi bo'lish" — talabaning o'z so'zi, telefon tozalangan); tarixsiz yangi suhbatda yordamchi oldingi maslahatlarni esladi. Birinchi urinishda topilgan ikki prompt kamchiligi (maqsadni umumlashtirish, javobda blok nomini manba kabi ko'rsatish) tuzatildi.

---

## Bilim bazasi (RAG) — qaror LE (2026-10-08)

Spec: `docs/superpowers/specs/2026-10-08-bilim-bazasi-rag-design.md` · reja:
`docs/superpowers/plans/2026-10-08-bilim-bazasi-rag.md` · migratsiya 0027.

| Qism | Qilingani |
|---|---|
| Manbalar | Xodim yuklagan PDF / .docx / .txt / .md (MinIO) va repodagi qo'llanma `app/knowledge/guide/{talaba,xodim}` (9 fayl, o'zbekcha) |
| Indekslash | Embedding worker tikida: matn ajratish (`pypdf`, DOCX — `zipfile`), ~1200 belgilik ustma-ust bo'laklar; o'zgarmagan bo'lak vektori qayta ishlatiladi; versiya tekshiruvi; qo'llanma har tikda xesh bilan sinxronlanadi |
| Qidiruv | Gibrid: pgvector kosinus (≥ 0.585) + `simple` tsvector (6 harfli prefiks), RRF, top 5; auditoriya SQL'da; savol vektori Redis'da 24 soat |
| Javob | Talaba yordamchisi (`career`): `MANBALAR` bloki, `[n]` iqtiboslari, manbada yo'q bo'lsa "ma'lumotim yo'q, Karyera markaziga murojaat qiling"; manbalar web va botda |
| Xodim | Admin "Bilim bazasi" sahifasi (hujjatlar, savol-javob); ruxsatlar `KNOWLEDGE_MANAGE`, `KNOWLEDGE_ASK` |
| Himoya | `scripts/prune.py` bilim bazasi fayllarini yetim deb o'chirmaydi; bo'laklar soniga chegara; DOCX zip-bomba chegarasi |

### Tekshiruv

- `test_m57` (33 test): sxema, ajratish va bo'laklash, indekslash va vektorni qayta ishlatish, xatolar, qo'llanma sinxroni, tik, gibrid qidiruv (tillararo, RRF, chegara, embedding'siz), `STAFF` hujjati talabaga chiqmasligi, yordamchi va bot, admin API, ruxsatlar, prune.
- Jonli (dev, haqiqiy kalit): qo'llanma 9 hujjat vektorlandi. Kalibrlash: mos savollar 0.588–0.812, mos emaslari 0.543–0.583 → chegara 0.585 (oraliq tor — haqiqiy hujjatlar yuklangach qayta o'lchash kerak; ruscha savol o'zbekcha qo'llanmaga eng zaif). Talaba savoli `[1]` bilan javob oldi, "yotoqxona" — "ma'lumotim yo'q"; xodim savoliga xodim qo'llanmasidan javob.
- Brauzer (admin): yuklash → MinIO → indekslash → savol-javob yuklangan hujjatdan `[1]` bilan; manba bosilganda bo'lak matni; o'chirishda MinIO obyekti ham ketdi.

### Keyingi qadam

Talaba xotirasi (egasi so'ragan ikkinchi qism) — alohida spec.

---

## Bosqich 0 — auditi (2026-09-18)

Branch: `feature/employment-crm` (`main` dan ajratilgan; `main` ga yozilmadi).

### Bajarilgan ish

- `CC_TTPU` modellari, endpointlari, bot oqimlari, migratsiyalari va UI'si o'qildi;
  natija `docs/employment-crm-spec.md` §2 da xaritalandi.
- Referens repo `ttpu_crm` (lokalda `~/projects/personal/ttpu_crm`) o'qildi:
  `docs/korxona-va-lead-spec.md`, `server/bot2/models.py`, `server/crm/models.py`,
  `server/vacancies/models.py`, `server/internships/models.py`,
  `server/employers/models.py`, `bot2_service/src/bot2_service/states.py`,
  `induction_handlers.py`. Natija — spec §3: qayta ishlatiladigan 8 yechim va
  **reja referensni rad etadigan 7 joy**.
- Ro'yxatdan o'tish oqimi uchidan-uchiga kuzatildi (web + bot) va 9 ta kamchilik
  qayd etildi (spec §2.4).
- Muhokama natijasida **12 ta yangi qaror** qotirildi (spec §4.2, A–L).
- Bot-first ro'yxatdan o'tish va parol o'rnatish/tiklash oqimlari loyihalandi
  (spec §5).
- Maqsad ma'lumotlar modeli, rol matritsasi, holat o'tishlari va migratsiya yo'li
  yozildi (spec §6–§9), `AppStatus` backfill xaritasi taklif qilindi.

### Baseline tekshiruvi — haqiqiy natijalar

Muhit: `backend/docker-compose.yml` (db + redis + minio + api).
Redis host porti bog'lanmadi — 6379 ni boshqa (ish) stack egallagan; testlar
compose tarmog'i ichida `redis:6379` orqali boradi. Override fayl scratchpad'da,
repoga qo'shilmadi.

| Tekshiruv | Buyruq | Natija |
|---|---|---|
| Migratsiyalar | `docker compose run --rm api alembic upgrade head` | ✅ `0001 → 0004` toza o'tdi |
| Backend testlar | `docker compose run --rm api pytest -q` | ✅ **65 passed in 4.66s** |
| Talaba frontend | `cd student && npm run build` (`tsc --noEmit && vite build`) | ✅ 1634 modul, 820ms |
| Admin frontend | `cd admin && npm run build` (`tsc --noEmit && vite build`) | ✅ 1632 modul, 798ms |

**Oldindan mavjud xato topilmadi.** Baseline toza — Bosqich 1 dagi har qanday
regressiya shu bosqichda kiritilgan bo'ladi.

### Bajarilmagan / ataylab qoldirilgan

- To'liq ruxsat matritsasi (obyekt × amal × rol) — Bosqich 1 da spec §7 ga qo'shiladi.
- Referensdagi `dashboard/` (Next.js) UI o'qilmadi: kod ko'chirilmaydi, biznes
  qoidalari esa `docs/` va modellardan olindi.
- Bot va nginx konteynerlari ko'tarilmadi — baseline uchun kerak emas edi.

### Bloklovchi sabab

Yo'q.

---

## Bosqich 1 — ma'lumotlar modeli, rollar, audit (2026-09-18)

Migratsiya: `0005_employment_crm`. Branch: `feature/employment-crm`.

### Yangi jadvallar (14)

`catalog_items`, `companies`, `company_contacts`, `student_languages`,
`employment_surveys`, `employment_requests`, `candidate_lists`,
`candidate_list_members`, `consent_records`, `followup_tasks`,
`employer_access_links`, `employer_access_logs`, `status_events`,
`notification_outbox`.

Modellar 4 ta yangi faylda (har obyektga alohida fayl ochilmadi):
`catalog.py` (1), `company.py` (4), `placement.py` (6), `event.py` (2) — 13 sinf.
14-jadval `StudentLanguage` mavjud `student.py` ga qo'shildi.

### Kengaytirilgan jadvallar

- **`students`**: `program_id` (katalog FK), `course_year`, `region_id`,
  `work_mode`, `available_from`, `portfolio_url`, `data_source`, `verified_by`,
  `verified_at`, `archived_at`
- **`jobs`**: `company_id`, `owner_id`, `visibility`, `headcount`, `deadline`,
  `region_id`, `work_mode`
- **`applications`**: `candidacy_status`, `status_reason`, `ai_shortlisted_at`,
  `invited_at`, `shared_at`, `started_on`, `started_company_id`,
  `started_position`, `outcome_source`, `outcome_recorded_by`,
  `outcome_recorded_at`

### Rollar

`UserRole` ga `DEPARTMENT_HEAD` qo'shildi. Ruxsat matritsasi —
`app/core/permissions.py` (18 ruxsat × 4 rol, oq ro'yxat printsipi). Seed uchta
xodim hisobini yaratadi: `admin` (officer), `rahbar` (head), `super` (texnik).

### O'zgartirilgan xatti-harakat (reja §5 talabiga ko'ra hujjatlashtirilgan)

| # | Nima o'zgardi | Nega |
|---|---|---|
| 1 | `applications.status` (`app_status_enum`) olib tashlandi → `candidacy_status` | Eski enum AI natijasini (SHORTLISTED/RECOMMENDED) biznes natijasi (ACCEPTED/REJECTED) bilan aralashtirardi. AI tomoni endi `ai_shortlisted_at` da (reja §5) |
| 2 | `SUPER_ADMIN` biznes amallarini bajara olmaydi | Reja §5: "Texnik adminning biznes vakolatini avtomatik kengaytirma" |
| 3 | Dosye eksporti nomzodlik holatini **o'zgartirmaydi** (ilgari SHORTLISTED → RECOMMENDED qilardi) | PDF yaratilishi "korxonaga taqdim etildi" degani emas. Taqdim etish rozilikni serverda tekshirishi shart (reja §8) — mexanizm Bosqich 4 da |
| 4 | `applications` → `jobs`/`students` FK: CASCADE → **RESTRICT** | Talaba yoki vakansiyani o'chirish joylashish tarixini yo'q qilardi (reja §5). O'chirish o'rniga `archived_at` |
| 5 | Talabaning "arizalarim" ro'yxati `invited_at IS NULL` nomzodlikni **ko'rsatmaydi** | AI ichki saralashi yaratgan nomzodlikni talaba ilgari ko'rib qolardi (reja §3, §8) |
| 6 | `list_active` (talaba lentasi) `visibility = PUBLIC` bilan filtrlanadi | PRIVATE vakansiya sizib chiqmasin (reja §7). Qolgan yo'llar — Bosqich 3 |
| 7 | `auth.telegram_not_linked` matni yangilandi | Eskisi "OTP orqali kiring" deb turgan edi, OTP esa olib tashlangan |

Invariant: **`invited_at IS NOT NULL` ⟺ talaba bu nomzodlikdan xabardor.**
Talaba o'zi ariza topshirsa vaqt darhol qo'yiladi; AI saralashi esa `INTERNAL` +
`invited_at = NULL` qoldiradi.

### Tekshiruv — haqiqiy natijalar

| Tekshiruv | Buyruq | Natija |
|---|---|---|
| Migratsiya (toza baza) | `alembic upgrade head` | ✅ `0001 → 0005` |
| Downgrade → upgrade aylanishi | `alembic downgrade 0004 && alembic upgrade head` | ✅ |
| **Eski ma'lumotli migratsiya** | `pytest tests/test_m9.py::test_migration_preserves_old_data` | ✅ backfill tekshirildi |
| Backend testlar | `pytest -q` | ✅ **72 passed** (65 baseline + 7 yangi) |
| Ruxsat self-check | `python -m app.core.permissions` | ✅ |
| OpenAPI | `python -c "from main import app; app.openapi()"` | ✅ 28 yo'l |
| Talaba frontend | `npm run build` | ✅ |
| Admin frontend | `npm run build` | ✅ |
| Seed | `python scripts/seed.py` | ✅ 6 hisob, 3 rol |

`tests/test_m9.py` (7 test) reja §5 qabul mezonlarini qoplaydi:

1. **Eski ma'lumotli migratsiya** — 0004 ga tushirib, o'sha davr qatorlari
   yoziladi, so'ng 0005 ga chiqariladi va tekshiriladi: korxona backfill
   (registr + bo'sh joy farqi bitta qatorga yig'ilishi), `program_id`,
   `student_languages`, beshta status xaritasi, `ACCEPTED → OFFERED` (STARTED
   emas), eski ustun olib tashlangani, turi esa qolgani.
2. **Ruxsatlar** — texnik adminda biznes vakolati yo'qligi, talabada hech
   qanday xodim ruxsati yo'qligi, rahbarning doirasi.
3. **DB cheklovlari** — bir turga bitta faol ariza, CLOSED uchun majburiy sabab,
   rozilik doirasining majburiyligi, RESTRICT o'chirishni to'xtatishi.
4. **INTERNAL yashirinligi** va **PRIVATE vakansiya lentaga chiqmasligi**.

### Migratsiya testi topgan xato

Birinchi yozilishida backfill faqat `btrim` ishlatgani uchun `"EPAM Systems"` va
`"EPAM  Systems"` (ichida ikki probel) **ikki** korxona yaratgan. Endi nom
`regexp_replace(btrim(x), '\s+', ' ', 'g')` bilan normallashtiriladi. Test shu
holatni ataylab tekshiradi.

### Bajarilmagan / ataylab qoldirilgan

- `students.department` va `jobs.target_department` ENUM ustunlari **ko'chirilmadi**
  (Bosqich 1 doirasida). `program_id` yonida turadi va backfill qilingan.

  > **TUZATISH (2026-09-18):** bu bandning dastlabki sababi noto'g'ri yozilgan edi
  > — "saralash SQL'i `department` enum tartibiga tayanadi" degan da'vo xato.
  > Tartibga tayanadigan yagona joy — `cefr_level`
  > (`shortlisting_tasks.py:89`). `department` faqat **tenglik** bilan
  > solishtiriladi (`:82`), ya'ni katalog FK'siga o'tkazish arzon va xavfsiz.
  > Foydalanuvchi yo'nalishlar **har yili o'zgarishi mumkin** deganidan keyin
  > ko'chirish 0006 da bajarilmoqda: PG enumda yashaydigan ro'yxat har yangi
  > qiymat uchun migratsiya talab qilardi.
- `Job.visibility` ni xodim **UI/API orqali qo'ya olmaydi** — `JobCreate`/`JobUpdate`
  sxemalariga kirmadi (Bosqich 3). Model va filtr tayyor, mavjud qatorlar `PUBLIC`.
- `StaffTask` alohida jadval qilinmadi. Reja §5 uni sanamaydi; `FollowUpTask` da
  `assigned_to` + `due_at` + `flag_reason` bor va §11 talabini qoplaydi. Kerak
  bo'lsa Bosqich 7 da alohida jadval qo'shiladi.
- `ConsentRecord.allowed_document_ids` — JSONB massiv, junction jadval emas. FK yo'q,
  shuning uchun **o'qish paytidagi tekshiruv majburiy** (kodda izohlangan).
- `catalog_items` da faqat PROGRAM qatorlari bor (enumdan ko'chirilgan). REGION va
  INDUSTRY ro'yxatlari bo'sh — ularni to'ldirish biznes ma'lumotiga bog'liq (§10, 2-savol).

### Bosqich 1 da HAL QILINMAGAN xavf

Dosye PDF'i talabaning to'liq PII'sini (ism, talaba ID, GPA, til darajasi) o'z
ichiga oladi va **hech qanday rozilik tekshirilmaydi**. `export.py` docstring'ida
yozilgan. Bu Bosqich 4 (rozilik) va Bosqich 6 (havola) vazifasi. 0005 holatni
yomonlashtirmadi, lekin yaxshilamadi ham.

### Bloklovchi sabab

Yo'q.

---

## 0006 — yo'nalish ENUM dan katalogga (2026-09-18)

Foydalanuvchi: *"ma'lumotlarni bilmayman, o'rnini qoldir keyinchalik to'ldiriladi,
har yili o'zgarishi mumkin yo'nalishlar."*

To'ldirib bo'ladigan o'rin uchun enum ko'chishini tugatish kerak edi: har yili
o'zgaradigan ro'yxat PostgreSQL ENUM'da yashay olmaydi (har yangi qiymat —
migratsiya, `ALTER TYPE` dan qiymat o'chirib bo'lmaydi), va `students.department`
`NOT NULL` enum bo'lib turganda yangi yo'nalish qo'shilsa **talaba uni tanlay
olmasdi**.

### Bosqich 1 hisobotidagi TUZATISH

O'sha hisobotda "M3 saralash SQL'i `department` enum tartibiga tayanadi" deb
yozilgan — **bu xato edi**. Tartibga tayanadigan yagona joy `cefr_level`
(`language_level >= min_language_level`, `shortlisting_tasks.py:90`).
`department` faqat **tenglik** bilan solishtirilgan (`:83`), ya'ni ko'chirish
arzon va saralashga ta'sir qilmaydi.

### Doira: 169 joy, 41 fayl

O'zgarish ko'p joyga tarqagani uchun avval **to'liq sanoq** o'tkazildi (4 ta
mustaqil qidiruv + qarshi tekshiruvchi). Sanoq va tanqidchi topgan narsalar:

| Topilma | Nima bo'lardi |
|---|---|
| `shortlisting_tasks.py:83` | `department` yozilishi to'xtasa SQL'da `NULL = NULL` → NULL, filtr **nol qator** qaytaradi va saralash **xatosiz, logsiz** bo'sh natija beradi |
| `_profile_text` / `_job_text` | Eski vektorlar enum KODIdan qurilgan; nomga o'tsak eski va yangi vektorlar aralashib semantik ball **jimgina** siljiydi |
| `dossier_service.py:78, :94` | `str(None)` → korxonaga ketadigan **rasmiy PDF**da "None" yozuvi (istisno emas, xato natija) |
| 4 ta Pydantic maydoni | `department: DepartmentType` non-Optional → NULL ustun javob validatsiyasida **500** beradi (frontend emas, backend yiqiladi) |
| `idx_students_department_gpa`, `idx_jobs_status_dept` | ORM `__table_args__` da e'lon qilinmagan (0001 xom SQL) → `--autogenerate` ularni o'chirishni taklif qilardi; qo'lda yozilganda esa ishlatilmaydigan ustunda qolib ketardi |
| `prompts/assistant.py:9` | 4 ta yo'nalish AI tizim promptida **o'zbek prozasida qotirilgan** — model talabaga universitetda faqat shu 4 yo'nalish bor deb aytib turardi |
| `pii_masker.py:56` | `None` jimgina `"department": null` bo'lib **tashqi modelga** ketardi — nomzod yo'nalish kontekstisiz baholanardi |
| `StudentProfileUpdate` | Yo'nalish umuman o'zgarmas edi: xato tanlagan talaba tuzata olmasdi, xodimda ham yo'l yo'q edi |
| `test_m0.py:63` | Paritet testi **faqat** backend lokallarini qoplardi; 6 ta frontend lokal fayli qoplanmagan, `fallbackLng: "uz"` esa yetishmagan kalitni jimgina o'zbekcha ko'rsatardi |
| `admin.py:68` | `model_dump()` auditga xom UUID yozardi — jurnal o'qilmas bo'lib qolardi |

Tanqidchi sanoqning **7 ta da'vosini rad etdi** (masalan `pii_masker` istisno
bermaydi; TSX qatorlari buzilmaydi — 500 backendda chiqadi; `StudentPublicCard`
va `PG_ENUM_NAMES` o'lik kod). Ular bo'yicha ortiqcha "tuzatish" qilinmadi.

### O'zgargan narsalar

- **Migratsiya `0006`**: `jobs.target_program_id` (FK, backfill, NOT NULL),
  `students.program_id` NOT NULL; `department` va `target_department`
  **NULLABLE** muzlatilgan snapshot; indekslar `program_id` ga ko'chdi.
  NOT NULL dan oldin **qo'riqchi** `DO` bloki — xom `NotNullViolation` o'rniga
  nima qilish kerakligi yozilgan xabar.
- **`catalog_items` CRUD**: `GET /catalog/{type}/options` (har qanday
  foydalanuvchi, tilga mos nom), `GET /catalog/{type}` + `POST` + `PATCH`
  (`CATALOG_WRITE`). **DELETE yo'q** — faqat `is_active=false`.
- **`CatalogRef`** (uchta nom) ichki joylash uchun, **`CatalogOption`**
  (bitta `label`) tanlov endpointi uchun. `CatalogItem.label` — metod, atribut
  emas, ya'ni `from_attributes` bilan bitta sxema yetmasdi.
- **`scripts/reembed.py`** — embeddinglarni katalog nomi bilan qayta quradi.
  Migratsiyadan keyin ishga tushirish **shart** (migratsiya tashqi AI xizmatini
  chaqira olmaydi).
- **Talaba yo'nalishni tuzatadi**, lekin faqat `data_source = SELF_REPORTED`
  bo'lganda; `STAFF_VERIFIED` dan keyin 409 (qaror I).
- **Seed** katalog kodlariga tayanadi va topilmasa mavjud kodlarni ko'rsatib
  to'xtaydi (`.get()` → `None` → xom `NotNullViolation` yo'li yopildi).
- **Frontendlar**: qattiq `DEPARTMENTS` massivi olib tashlandi, yo'nalish
  `GET /catalog/PROGRAM/options` dan keladi; ro'yxat bo'sh bo'lsa tugma o'chadi.
  i18n kaliti `*.department` → `*.program` (+ `programEmpty`).
- **Lokal paritet tekshiruvi** `npm run build` ichiga qo'shildi
  (`scripts/check-locales.mjs`). **Pytest'ga qo'yilmadi**: frontend lokallari
  backend test konteyneriga mount qilinmagan (`.:/app`), ya'ni u hech qachon
  ishlamaydigan test bo'lardi — bu yo'q qoplamadan yomonroq.

### Tekshiruv — haqiqiy natijalar

| Tekshiruv | Natija |
|---|---|
| `python -m compileall app tests scripts alembic` | ✅ |
| `ruff check` (app, tests, scripts, 0005, 0006) | ✅ toza |
| `alembic upgrade head` (0001→0006) | ✅ |
| `alembic downgrade 0005 && upgrade head` | ✅ |
| `pytest -q` | ✅ **79 passed** (65 baseline + 14 yangi) |
| `python -m app.core.permissions` | ✅ |
| `python scripts/seed.py` | ✅ 6 hisob; `department` NULL, `program_id` to'lgan |
| `scripts/reembed.py --dry-run` | ✅ |
| OpenAPI | ✅ 32 yo'l (28 + 4 katalog) |
| `student` / `admin` build (+ lokal paritet) | ✅ |
| Lokal paritet buzilganda | ✅ `EXIT=1` bilan yiqiladi (qo'lda sinaldi) |

Yangi testlar: 0006 backfill tekshiruvlari (FK, NOT NULL/NULLABLE holati,
indeks almashinuvi, snapshot saqlangani), `list_candidates` (**ilgari umuman
qoplanmagan** — ORM obyektini ichki sxemaga validatsiya va eager loading),
yo'nalishni tuzatish/qulflash, bot til zaxirasi, seed'ning baland ovozda
to'xtashi, `skill_gap_prompt` "None" yozmasligi.

### Yo'l-yo'lakay tuzatilgan xatolar

1. **Backfill faqat `btrim` ishlatgani uchun** `"EPAM Systems"` va
   `"EPAM  Systems"` ikki korxona yaratardi → `regexp_replace` bilan
   normallashtirildi (0005 migratsiya testi topdi).
2. **`seed.py` da f-string ichida teskari chiziq** — Python 3.11'da sintaksis
   xatosi. **Ruff buni tutmadi** (u yangi grammatika bilan parse qiladi) va
   mening birinchi yakuniy tekshiruvim `2>/dev/null` bilan yashirdi. Shu sababli
   tekshiruv ro'yxatiga `compileall` qo'shildi.
3. **Admin `<Select>`** birinchi variantni ko'rsatib, holatni bo'sh qoldirardi
   (tugma o'chib turardi) → avtomatik tanlash effekti.

### Bajarilmagan / ataylab qoldirilgan

- `students.department`, `jobs.target_department` ustunlari va
  `TYPE department_type` **o'chirilmadi** — muzlatilgan snapshot, 0007 ishi.
  `DepartmentType` va `PG_ENUM_NAMES` yozuvi ham shu sababli qoldi
  (`PG_ENUM_NAMES` ni hech kim o'qimaydi — o'lik hujjat).
- `catalog_items` da faqat PROGRAM qatorlari (enumdan ko'chirilgan 4 ta,
  **to'liq ro'yxat emas**). REGION/INDUSTRY bo'sh.
- Katalog boshqaruvi uchun **admin UI ekrani yo'q** — faqat API. Ro'yxatni
  hozircha `POST /api/v1/catalog` orqali to'ldirish kerak.
- `CATALOG_WRITE` faqat `SUPER_ADMIN` da. Vakansiya yaratadigan
  `PLACEMENT_OFFICER` yo'nalish qo'sha olmaydi — tanqidchi buni ta'kidladi;
  biznes qarori kerak (spec §10 ga qo'shildi).
- Dosye PDF'idagi rozilik bo'shlig'i o'zgarmadi (Bosqich 4/6).

## Bosqich 2 — boshlandi (2026-09-18)

Kod yozishdan OLDIN integratsiya nuqtalari va xavflari xaritalandi (4 mustaqil
qidiruv + qarshi tekshiruvchi). Tekshiruvchi **8 blocker** va **11 e'tibordan
chetda qolgan xavf** topdi, hamda sanoqning **9 da'vosini rad etdi**. Natijada
12 qadamli tartib chiqdi; qadamlar 0–3 bajarildi.

### Tasdiqlangan mavjud nuqsonlar (uchtasini o'zim tekshirdim)

| Nuqson | Holat |
|---|---|
| `POST /auth/telegram` `email_verified` ni **tekshirmaydi** (`/login` esa "barcha rollar uchun" deb tekshiradi) | ✅ tuzatildi. Bugun ekspluatatsiya qilinmaydi (bog'lash faqat JWT orqali), lekin bot orqali ro'yxatdan o'tish **ikkinchi bog'lash yo'lini** qo'shadi |
| `student_service.onboard` `Student(**payload.model_dump())` — sxemaga Student ustuni bo'lmagan maydon qo'shilsa `TypeError` (bot oqimining OXIRGI qadamida 500) | ⏳ qaror K bilan bir commitda tuzatiladi (6/7-qadam) |
| `students.current_gpa` `NOT NULL`, lekin spec §5 GPA'ni majburiy minimumga kiritmagan | ✅ hal qilindi — qaror **M**: 7 savol, GPA kiradi. `NULL` bo'lsa `current_gpa >= min_gpa` filtri talabani **jimgina** chiqarib tashlardi |

### Qotirilgan yangi qarorlar (spec §4.3, M–S)

`M` 7 majburiy savol (GPA ham) · `N` bot mavjud qatorga yozmaydi va javob
o'zgarmaydi (orakul yo'q) · `O` kod (pochta + telegram_id) juftligiga bog'lanadi
· `P` limit kutayotgan kodni o'chirmaydi (teskari DoS) · `Q` confirm
`telegram_id` mosligini tekshiradi · `R` officer o'ziga oladi, boshqaga tayinlash
rahbarda · `S` `PLATFORM` kanali bu bosqich doirasidan tashqarida.

### Bajarilgan qadamlar

**0. Qarorlar spec'ga yozildi** (§4.3 jadvali — har qaror qaysi xavfni yopishi bilan).

**1. `tokens.py` — 6 xonali kod primitivi.** Yangi: `PURPOSE_EMAIL_CODE`,
`PURPOSE_PASSWORD_SET`, `issue_code`, `verify_code`, `drop_code`,
`peek_code_attempts`, `peek`. Sozlamalar: `EMAIL_CODE_TTL_SECONDS=600`,
`EMAIL_CODE_MAX_ATTEMPTS=5`, `CODE_RESEND_COOLDOWN_SECONDS=60`,
`PASSWORD_SET_TTL_SECONDS=900` — **login lockout'idan ataylab alohida**
(`LOGIN_MAX_ATTEMPTS=10` ni qayta ishlatish biri ikkinchisini jimgina
o'zgartirardi).

Uch dizayn qarori kod ichida izohlangan:
- kalit `code:{purpose}:{subject}` va **kod qiymatda** → `compare_digest`, hamda
  bitta subyektda bir vaqtda bitta kod. Uzun tokenlar (`tok:`) bilan bo'shliq
  **aralashmaydi**: aralashsa hujumchi 10⁶ ni sinab kutayotgan **istalgan** kodga
  tushardi va o'zi mo'ljallamagan subyektni olardi.
- `verify_code` kodni **o'chirmaydi** (GETDEL emas) — DB yozuvi yiqilsa talaba
  oqim o'rtasida, kodsiz va cooldown tufayli yangisini olmasdan qolardi.
- urinish hisoblagichi ham juftlikda → hujumchining xatolari **o'z** juftligiga
  yoziladi, qurbon bloklanmaydi.

**2. `_bind_telegram` ajratildi.** Poyga (TOCTOU) mantig'i endi bitta joyda —
ikki chaqiruvchi bo'lgani uchun nusxalanib, biri tuzatilmay qolmasin.
`email_verified` presharti shu yerda. `/auth/telegram` dagi bo'shliq ham yopildi.

**3. Auth endpointlari + lokal kalitlar + mailer + notifications.**
`POST /auth/bot/register/start`, `/bot/register/verify`, `/password/reset`,
`/password/confirm`, `/set-password`; `MeOut.has_password`;
`mailer.send_code`/`send_password_set`; `notifications.send_message` ga
`reply_markup`. 15 yangi lokal kalit × 3 til.

Bitta nozik joy: `/set-password` **login lockout'ini tozalaydi** — 10 marta xato
parol kiritib o'zini qulflagan talaba parolni tiklagandan keyin ham 429 olardi va
yangi parol ishlamayapti deb o'ylardi.

**Qo'shimcha:** so'rovnoma servisi (`survey_service` + `schemas/survey.py`) —
append-only, idempotent, `is_job_seeking` **hosil qilinadi** (denormallashtirilgan
ustun qo'yilmadi: append-only jadvalda u darhol eskirardi).

### Tekshiruv

| Tekshiruv | Natija |
|---|---|
| `compileall` + `ruff` | ✅ |
| `alembic upgrade head` | ✅ 0001→0006 |
| `pytest -q` | ✅ **102 passed** (mavjudlari; 8–11 qadam testlari 12-qadamda) |
| OpenAPI | ✅ 46 yo'l |
| Celery | ✅ `drain-outbox` beat + task ro'yxatda |
| Bot routerlari | ✅ `['registration', 'auth', 'requests', 'actions']` |
| Ikkala frontend build + lokal paritet | ✅ |
| Bot dispetcheri | ✅ `['registration', 'auth', 'actions']`, `RedisStorage` |
| seed, ruxsat self-check, ikkala frontend build | ✅ |

`tests/test_m10.py` — kod primitivining har bir xavfsizlik xossasi (subyektga
bog'lanish, limit, teskari DoS yo'qligi, bo'shliq ajratilgani), bog'lash
invarianti, va HTTP darajasida: **orakul yo'qligi** (band va bo'sh pochta uchun
javob bayt-baytiga bir xil), parolsiz tasdiqlangan hisob yaratilishi, boshqa
`telegram_id` tasdiqlay olmasligi, tokenning bir martaligi, parol o'rnatilgandan
keyin kirish ishlashi.

### Qadamlar 5–7 (bajarildi)

**5. Bot shassisi.** Bitta commitda, chunki har biri ikkinchisini ko'rinmas
qiladi:

| O'zgarish | Nima jimgina buzilardi |
|---|---|
| `RedisStorage` **alohida Redis DB'da** (`BOT_FSM_REDIS_DB=3`) | `Dispatcher()` standart `MemoryStorage` bilan ishlardi — bot restartida yarim to'ldirilgan har bir oqim yo'qolardi. DB 0 da Celery brokeri va `tok:`/`code:` bo'shliqlari yashaydi |
| `registration` routeri **birinchi** | `auth.router` dagi `CommandStart()` har qanday `/start` ni o'ziga oladi — keyin ulangan router kirish nuqtasini **umuman ko'rmasdi** |
| Private filtr **dispetcher darajasida**, `message` va `callback_query` ga | Ilgari filtr har routerda alohida va faqat `message` da edi → inline tugmalar **guruhda** ham javob berardi. Endi yangi router uni unutib qo'ya olmaydi |
| Deep-link prefiksi (`lk_`) | Har qanday `/start <arg>` bog'lash tokeni deb qabul qilinardi, ya'ni yangi turdagi havola "yaroqsiz" bo'lib o'lardi. Prefikssiz eski havolalar ishlashda davom etadi |
| `_request` da xato chegarasi | (a) `httpx.ConnectError` handlerdan ko'tarilib ketardi va talaba **hech qanday** javob olmasdi; (b) FastAPI 422 `detail` — pydantic lug'atlari ro'yxati, `str()` bo'lsa Telegramga xom Python repr tushardi |
| Menyu **uch tilda** (`menu_btn` filtri) | `F.text == "💼 Vakansiyalar"` faqat o'zbekcha ishlardi: tilini RU/EN qilgan talaba tugmani bosganda bot javob bermasdi va xato ham chiqmasdi |

Bot matnlari uchun ikkinchi katalog ochilmadi — backend `i18n` ishlatiladi, ya'ni
mavjud paritet testi ularni ham qoplaydi (74 kalit × 3 til).

**6. Ro'yxatdan o'tish FSM'i** (`handlers/registration.py`): til → pochta → kod →
hisob → 7 majburiy savol → profil → menyu. Xato bo'lganda FSM **saqlanadi** —
talaba oxirgi savolga qayta javob berib davom etadi.

**7. So'rovnoma avtomatik yaratiladi** (qaror K) — `onboard` ichida, **shu
tranzaksiyada**, `idempotency_key = "{student_id}:reg"`. Shu bilan birga
`Student(**payload.model_dump())` splat xatosi tuzatildi: sxemada endi `Student`
ustuni bo'lmagan 4 ta maydon bor (bandlik javoblari) va splat ularni
konstruktorga uzatib `TypeError` berardi — bot oqimining **oxirgi** qadamida 500.
Konstruktor endi aniq sanab yoziladi, va test sxemadagi ustun bo'lmagan
maydonlar ro'yxatini qulflaydi.

### Qadamlar 8–11 (bajarildi)

**9. `audit.status_event`** — `record()` yonida, bir xil "commit qilmaslik"
shartnomasi bilan. Terminal holatga (`CLOSED`/`REJECTED`/`WITHDRAWN`/
`CANCELLED`/`DECLINED`) sababsiz o'tish `ValueError` beradi. Bu DB CHECK'dan
oldingi qatlam: `ck_requests_closed_needs_reason` faqat arizalarni qoplaydi.

**8. Ariza servisi + endpointlari** (`request_service`, `endpoints/requests.py`,
`schemas/request.py`). To'rtta nozik qaror:

| Qaror | Nega |
|---|---|
| `get_or_create_draft` (har safar yangi emas) | `uq_active_request_per_student_type` qismli indeksi bitta talabada har tur bo'yicha bitta yopilmagan arizaga ruxsat beradi, va `DRAFT` ham "ochiq". "Yangi yarat" mantig'i web'da ariza ochilganda botdagi qoralama tufayli `IntegrityError` berardi |
| `draft_data` uchun **yangi lug'at** (`{**eski, **patch}`) | SQLAlchemy JSONB ustunining ICHKI o'zgarishini kuzatmaydi: `req.draft_data["x"] = 1` UPDATE ham yaratmaydi, `updated_at` triggeri ham ishlamaydi — xato ham, log ham yo'q. Ma'lumot jimgina yo'qolardi |
| `next_field` **serverda** | Bot FSM'i faqat kursorni saqlaydi, ya'ni web'da to'ldirilgan maydon botda qayta so'ralmaydi (reja §6) |
| `idempotency_key` **serverda** quriladi (`{student_id}:{type}`) | Ustun butun jadval bo'yicha UNIQUE — umumiy mijoz kodi bir xil kalit yuborsa ikkinchi talabaning arizasi 500 bilan rad etilardi |

Talaba va xodim javoblari **alohida sxemalar** (meros olmaydi):
`EmploymentRequest` ga yangi ichki maydon qo'shilishi bilan u talaba javobiga
ham chiqib ketardi va buni hech narsa to'xtatmasdi. `FORBIDDEN_FOR_STUDENT`
ro'yxati qo'riqchi sifatida turadi.

`close()` yagona: status + sabab + `closed_at` **birga**. CHECK flush paytida
ishlaydi, ya'ni statusni bir joyda, sababni boshqa joyda qo'yadigan kod
portlaydi; CHECK `closed_at` ni talab qilmaydi, uni unutgan yo'l esa hisobotlarda
arizani abadiy "yopilmagan" deb sanardi. Kalit ham bo'shatiladi — aks holda
yopilgan ariza talabaga shu turda yangi ariza yuborishga to'sqinlik qilardi.

**10. Outbox** — `outbox_service.enqueue` (biznes tranzaksiyasining ICHIDA,
commit qilmaydi), `notification_tasks.drain_outbox`, Celery beat va
`[program:beat]`. Uch qo'riqchi:

- `ON CONFLICT DO NOTHING` — oddiy INSERT `IntegrityError` berib **chaqiruvchining
  butun tranzaksiyasini** bekor qilardi: takroriy bildirishnoma talabaning
  arizasini ham yo'q qilib yuborardi.
- `FOR UPDATE SKIP LOCKED` — ikkinchi worker qulflangan qatorni o'tkazib
  yuboradi, ya'ni talaba xabarni ikki marta olmaydi.
- **Tarjima kaliti topilmasa `SENT` QILINMAYDI.** `t()` kalit topilmasa kalitning
  o'zini qaytaradi va u formatlanadi ham — talaba `"request.submitted"` degan
  matn olib, qator yopilib ketardi.

**11. Xodim navbati** (`/admin/requests`): filtrlangan navbat (qoralamalar
chiqmaydi), `claim` (o'ziga olish — `assigned_to` majburan chaqiruvchi),
`assign` (boshqaga — faqat rahbar, qaror R), `review` (holat + tashqi javob +
ichki izoh + muddat). `assign` maqsadli xodimda `REQUEST_REVIEW` borligini
tekshiradi: ko'ra olmaydigan odamga biriktirilgan ish jimgina yo'qolardi.

### Uchidan-uchiga smoke (testlar emas, qo'lda tekshiruv)

Ariza oqimi 9 qadamda tekshirildi va **haqiqiy xato topildi**: takroriy submit
409 berardi. `submit()` ichidagi idempotency tarmog'i **o'lik kod** edi —
`get_or_create_draft` undan oldin "tahrirlab bo'lmaydi" deb 409 ko'tarardi.
Tarmoq uzilib mijoz qayta yuborsa, arizasi o'tgan bo'lsa ham talaba xato
ko'rardi. Tuzatildi: idempotency tekshiruvi `get_or_create_draft` DAN OLDIN.

Smoke natijasi: qoralama botda → web'da **o'sha ariza** davom etadi → yuborish →
takroriy submit **1 ta qator, xatosiz** → outbox + `status_event(source="bot")`
→ `NEEDS_INFO` + tashqi javob → sababsiz yopish **rad etiladi** → sabab bilan
yopiladi (status+sabab+vaqt birga, kalit bo'shaydi) → yopilgandan keyin yangi
ariza ochiladi.

Outbox drenaji alohida tekshirildi: takroriy `dedup_key` dublikat yaratmadi va
tranzaksiyani buzmadi; `PLATFORM` → `SKIPPED`; **yo'q tarjima kaliti `SENT`
bo'lmadi**.

### Bot oqimi va UI (qadamlar 8–11 ustiga)

**Botda ariza oqimi** (`bot/handlers/requests.py`). Bot hech qanday biznes
qarorini o'zi qabul qilmaydi:

- keyingi savolni **server** aytadi (`next_field`) — bot savol tartibini
  bilmaydi, aks holda web'da to'ldirilgan maydonni qayta so'rardi;
- majburiy maydonlar ro'yxati ham serverdan (`missing`);
- har javob **darhol DB'ga** yoziladi, FSM'da faqat kursor turadi.

Shu yerda ikki nuqson topildi va tuzatildi:

1. **`submit` qoralamadagi qiymatlarni o'chirib yuborardi.** Payload'da yo'q
   maydon `None` bo'lib ustunni tozalardi — bot bosqichma-bosqich to'ldirib,
   keyin qisman payload bilan yuborsa, talaba javob bergan maydonlar arizada
   bo'sh turardi. Endi payload ustun, unda yo'q maydon **qoralamadan** olinadi
   (JSONB'dagi matnlar qaytarib o'giriladi).
2. **O'tkazib yuborilgan savol cheksiz qayta so'ralardi.** `next_field` bo'sh
   qiymatni "javob berilmagan" deb sanardi. Endi "so'ralganmi" = **kalit
   bormi**; bo'sh qiymat "so'raldi va o'tkazib yuborildi" degani. Majburiylikni
   `missing_required` alohida tekshiradi.

**Talaba UI** (`student/src/pages/Requests.tsx`): forma ochilganda
`POST /requests/me/draft/{type}` chaqiriladi, ya'ni **botda boshlangan ariza
web'da to'ldirilgan holda ochiladi**. `internal_notes` tipda ham yo'q — backend
uni talaba javobiga qo'ymaydi, qo'shsak UI bo'sh joy ko'rsatib turardi.

**Parol o'rnatish sahifasi** (`#/set-password?token=...`) va Login'da
"parolni tiklash" — bu **bloklovchi** edi: bot orqali ro'yxatdan o'tgan
talabada parol yo'q va u web'ga umuman kira olmasdi.

**Admin UI** (`admin/src/pages/Requests.tsx`): filtrlangan navbat, o'ziga olish,
ko'rib chiqish. `internal_notes` faqat shu ekranda; forma talabaga ko'rinadigan
va ko'rinmaydigan maydonni aniq ajratib yozadi. `CLOSED` da sabab bo'lmasa tugma
o'chadi.

Menyuda ikki yangi yozuv, uch tilda (102 backend + 98 talaba + 64 admin kalit).

### 12-qadam: qabul testlari (bajarildi)

`tests/test_m11.py` — reja §6 ning uchala qabul mezoni va jim ishdan
chiqishlarga qarshi qo'riqchilar:

| Test | Nimani qulflaydi |
|---|---|
| `bot_draft_continues_on_web` | Mezon 1: ikki kanal bitta qatorni davom ettiradi |
| `draft_patch_actually_persists` | Patch **commitdan keyin** yangi sessiyada o'qiladi — JSONB ichki o'zgarishi kuzatilmasligi tufayli ma'lumot jimgina yo'qolmasin |
| `skipped_field_is_not_asked_again` | O'tkazib yuborilgan savol qayta so'ralmaydi (bot bir savolda aylanib qolmaydi) |
| `double_submit_creates_one_request_and_one_outbox_row` | Mezon 2: bitta ariza + **bitta outbox** + bitta holat hodisasi |
| `other_students_request_is_404_not_403` | Mezon 3 / IDOR: 403 mavjudligini oshkor qilardi |
| `internal_fields_are_absent_from_student_schema` | Sxemalar bir-biridan meros olmasligi + `FORBIDDEN_FOR_STUDENT` |
| `internal_notes_never_reach_outbox_payload` | Ichki izoh bildirishnoma payload'iga ham tushmaydi |
| `close_sets_reason_and_timestamp_together` | `closed_at` unutilsa ariza abadiy "yopilmagan" sanalardi |
| `status_event_requires_reason_for_terminal_status` | Terminal holatga sababsiz o'tish `ValueError` |
| `staff_queue_excludes_drafts_and_claim_forces_self` | Qoralama navbatda chiqmaydi; `claim` chaqiruvchini majburlaydi |
| `permission_matrix_separates_claim_from_assign` | Qaror R: matritsa jimgina kengaytirilmasin |
| `outbox_drain_task_is_registered_with_beat` | Task ro'yxatda + beat jadvalida (busiz `.delay()` jimgina yo'qoladi) |
| `duplicate_dedup_key_does_not_abort_caller_transaction` | Takroriy xabar talabaning **arizasini** yo'q qilmasin |
| `drain_does_not_mark_sent_when_template_key_is_missing` | Talaba `"notify.xyz"` matnini olib, qator `SENT` bo'lmasin |
| `platform_channel_is_skipped_not_retried_forever` | Qaror S: o'quvchisiz kanal abadiy qayta urinmasin |

**Testlar yana ikkita haqiqiy xato topdi:**

1. **`_notify_student` da lazy load.** `request.student` atributiga murojaat
   munosabat yuklanmagan bo'lsa `MissingGreenlet` berardi — ya'ni ariza
   yuborish 500 bo'lardi. Mening `if student is None` fallback'im foydasiz edi:
   istisno AYNI atribut o'qishda ko'tariladi. Endi `db.get` ishlatiladi
   (identity map'dan oladi, qo'shimcha so'rov qilmaydi).
2. **`updated_at` ni dedup kalitida o'qish.** U `onupdate=func.now()` ustuni —
   flushdan keyin SQLAlchemy uni **eskirgan** deb belgilaydi va o'qish
   qo'shimcha SELECT chaqiradi (yana `MissingGreenlet`). Dedup kaliti endi
   holat hodisalari ketma-ketligidan olinadi.

**Yon ta'sir topildi va yopildi:** `test_m9` dagi migratsiya testi sxemani 0004
ga tushirib `employment_surveys` va boshqa 0005/0006 jadvallarini **o'chiradi**.
Seed qilingan bazada testlar ishlatilsa, talabalar so'rovnomasiz qolib, hech
qaysi "ish izlovchi" filtriga tushmasdi — va seed ularni "o'tkazib yuborgani"
uchun bu abadiy qolardi. Endi seed yetishmagan so'rovnomani **tiklaydi** va test
faylida yon ta'sir hujjatlashtirilgan (prod bazada bu testni ishlatish mumkin
emas).

### Bosqich 2 — yakuniy tekshiruv

| Tekshiruv | Natija |
|---|---|
| `compileall` | ✅ |
| `ruff check app tests scripts` | ✅ toza |
| `alembic upgrade head` | ✅ 0001→0006 |
| `downgrade 0005 && upgrade head` | ✅ |
| `pytest -q` | ✅ **117 passed** (102 + 15) |
| `seed` | ✅ 6 hisob + 3 so'rovnoma; qayta ishga tushirishda tuzatadi |
| Ruxsat self-check | ✅ |
| Bot dispetcheri | ✅ `['registration','auth','requests','actions']`, `RedisStorage` |
| Celery beat | ✅ `drain-outbox` |
| OpenAPI | ✅ 46 yo'l |
| Ikkala frontend build + lokal paritet | ✅ |

### Hali sinalmagan (tashqi hisob kerak)

- **Haqiqiy Telegram bilan bot oqimi** — `TELEGRAM_BOT_TOKEN` kerak. Testlar
  kodni Redis va DB orqali tekshiradi, Telegram API chaqirilmaydi.
- **Pochta yuborish** — `SMTP_HOST` kerak. Kod `send()` ning `bool` natijasini
  tekshiradi, lekin haqiqiy yetkazish sinalmagan.
- **Outbox worker + beat jonli** — `_drain_once()` to'g'ridan-to'g'ri
  chaqirilib tekshirilgan; Celery beat jadvali bo'yicha ishlashi sinalmagan.

### Eski qolgan qadam (12) — bajarildi

12. Test to'plami: bot qoralamasi web'da davom etishi, ikki marta submit → bitta
    qator + bitta outbox, boshqa talabaning arizasi 404 (403 emas),
    `internal_notes` talaba sxemasida va outbox payload'ida yo'qligi, har bot
    routerida ikkala private filtr, `celery_app.tasks` ichida drenaj taski.

    Foydalanuvchi qarori bo'yicha testlar oxirida bir yig'iladi — shu sababli
    8–11 qadamlar hozircha **faqat smoke bilan** tekshirilgan.

---

## Bosqich 3 — boshlandi (2026-09-18)

Reja §7 ning qabul mezoni "to'g'ridan-to'g'ri ID bilan so'rovda ham" deydi, ya'ni
bu ko'p yo'lli sizish muammosi. Shu sababli avval **barcha yo'llar sanab
chiqildi** (4 mustaqil qidiruv + qarshi tekshiruvchi): 52 yo'l, **17 tasi
sizadi**, tekshiruvchi yana 7 ta topdi.

### Ildiz: bitta filtrsiz yordamchi

`job_service.get_or_404` ko'rinishni tekshirmasdi va uni ham XODIM, ham TALABA
yo'llari chaqirardi. Ya'ni bitta yordamchi orqali beshta yo'l sizardi:

| Yo'l | Nima sizardi |
|---|---|
| `POST /assistant/skill-gap` | **Eng xavflisi.** Bitta UUID bilan yopiq vakansiyaning nomi, kompaniyasi, talablari va **to'liq tavsifi** tashqi AI'ga yuborilib, javobda talabaga qaytarilardi. Hech qanday ruxsat tekshirilmasdi |
| `POST /jobs/{id}/apply` | Talaba yopiq vakansiyaga ariza topshirib, o'ziga `invited_at` **yozib olardi** — ya'ni ko'rish huquqini o'ziga o'zi yaratardi |
| `GET /applications/me` | Yuqoridagi arizadan keyin yopiq vakansiya nomi va kompaniyasi ko'rinardi |
| Javob kodlari | 404 / 409 / 201 farqi istalgan ID uchun vakansiya bor-yo'qligini va holatini tasdiqlardi (orakul) |
| `export.py` | `get_or_404` ni chetlab o'tib **o'z `select(Job)`** ini yozgan edi |

### Yechim: yagona qo'riqchi

`job_service.visible_jobs(viewer, student)` — barcha vakansiya so'rovi shundan
boshlanadi. Nega marshrut darajasida emas:

- `jobs` jadvaliga **oltita** so'rov bor, **to'rt modulda**. Har biriga alohida
  `WHERE` yozish — yettinchi so'rov qo'shilganda unutiladigan naqsh, va
  `export.py` buni allaqachon ko'rsatgan.
- FastAPI bog'liqligi ham yaramaydi: so'rovlarning uchtasi HTTP kontekstida
  emas (`shortlisting_tasks` Celery taski o'z sessiyasini ochadi).

`get_or_404(db, job_id, *, viewer, student=None)` — `viewer` **kalit so'zli va
standart qiymatsiz**, ya'ni uni tushirib qoldirgan kod `TypeError` bilan darhol
yiqiladi. Bu darhol ishladi: mavjud test signaturani yangilamagani uchun
yiqildi, jimgina himoyasiz ishlamadi.

**Tartib majburiy edi:** "taklif qilingan talaba yopiq vakansiyani ko'radi"
istisnosini `apply` yopilmaguncha qo'yib bo'lmaydi — aks holda talaba o'ziga
taklif "yasab" olardi. Shuning uchun avval `apply` yopiq vakansiyaga o'tmaydigan
qilindi, keyin istisno qo'shildi.

**404, hech qachon 403 va boshqacha matn ham emas:** yopiq vakansiya va mavjud
bo'lmagan ID **bayt-baytiga bir xil** javob beradi. Farq o'z-o'zidan orakul.

### Tekshiruvchi topgan ikkita MENING xatom

1. **Bot 500 berardi.** `actions.py:96` `a['status']` o'qiydi, sxema esa 0005 dan
   keyin `candidacy_status` yuboradi. Bosqich 1 da maydonni qayta nomlaganda bu
   o'quvchini o'tkazib yuborganman — "Arizalarim" tugmasi `KeyError` bilan
   yiqilardi.
2. **Audit orqali sizish.** `meta=payload.model_dump()` vakansiya nomi va
   tavsifini `audit_log` ga yozardi, `GET /admin/audit` esa `AUDIT_READ`
   ({HEAD, SUPER_ADMIN}) bilan qo'riqlanadi, `JOB_READ_PRIVATE` esa
   {OFFICER, HEAD} da. Ya'ni **texnik admin yopiq vakansiya mazmunini audit
   jurnalidan o'qiy olardi** va buni hech qanday vakansiya filtri to'xtatmasdi.
   Endi auditga faqat maydon **nomlari** yoziladi.

### Qo'shilgan narsalar

- **Korxonalar** (`company_service`, `endpoints/companies.py`, 6 yo'l): reestr,
  kontaktlar, hamkorlik holati, ichki izoh. **O'chirish yo'q** — arxivlash, va
  faol vakansiyasi bo'lsa 409. Kontakt AYNAN shu korxonaga tegishliligi
  tekshiriladi (IDOR).
- `CompanyOut` / `CompanyPublicOut` — **meros olmaydi**: Bosqich 6 da korxonaga
  o'z kartochkasi ko'rsatiladi va modelga qo'shilgan ichki maydon u yerga chiqib
  ketmasligi kerak.
- **Vakansiya maydonlari ochildi**: `visibility`, `headcount`, `deadline`,
  `company_id`, `owner_id`, `region_id`, `work_mode`. Korxona va viloyat
  havolalari tekshiriladi (arxivlangan korxonaga yangi vakansiya biriktirilmaydi).
- `JobOut` / `JobStaffOut` — **meros olmaydi**, va `visibility` faqat xodim
  sxemasida: talaba lentasida bo'lsa, talaba o'ziga ko'rsatilgan vakansiya yopiq
  ekanini bilib olardi.
- **Admin UI**: korxonalar reestri (qidiruv, arxiv, kontaktlar, ichki izoh).

### Xodim vakansiyalarini ko'rish — men jo'natayotgan regressiya

Qo'riqchi qo'yilgandan keyin admin UI **yiqilishga yaqin** edi va buni test
tutmasdi: `admin/src/lib/api.ts` dagi `jobs()` `GET /jobs` ga borardi, ya'ni
**talaba lentasiga** — u esa `ACTIVE` + `PUBLIC` bo'yicha filtrlaydi. Ya'ni
`visibility` yozuvchi maydonga aylangan zahoti **xodim o'zi yaratgan yopiq
vakansiyani ro'yxatda ko'rmay qolardi**. Xodim uchun alohida yo'l kerak edi:

- `job_service.staff_list(db, viewer, *, status, visibility, company_id, ...)` —
  `visible_jobs()` ustiga qurilgan, ya'ni ruxsati yo'q xodim shu yo'l bilan ham
  yopiqni ko'rmaydi.
- `GET /admin/jobs` (`CandidateReader`) → `JobStaffOut`, `status` / `visibility`
  / `company_id` filtrlari bilan.
- Admin klienti shu yo'lga qayta ulandi.

### Saralashda vakansiya holati

`shortlisting_tasks.run_shortlist` vakansiya **holatini** tekshirmasdi:
`CLOSED` yoki `ARCHIVED` vakansiya ham saralanardi va natijalar hech kim
ko'rmaydigan joyga tushardi. Endi `{"error": "job_not_open", "status": ...}`
qaytadi, endpoint esa 409 beradi. **Ko'rinish filtri bu yerda ataylab yo'q** —
yopiq vakansiyaga nomzod saralash aynan kerakli xatti-harakat; kodda izoh
qoldirilgan, keyingi o'quvchi "unutilgan filtr" deb qo'shib qo'ymasin.

### Admin formasi

`visibility` (PRIVATE tanlanganda ogohlantirish satri), korxona tanlovi
(`company_id` va `company_name` suratini birga yozadi), `headcount`, `deadline`;
ro'yxatda holat/ko'rinish filtri va PRIVATE nishoni. 13 yangi kalit × 3 til.

### Tekshiruv

| Tekshiruv | Natija |
|---|---|
| `compileall` | ✅ `EXIT=0` |
| `ruff check` | ✅ toza, `EXIT=0` |
| `alembic upgrade head` | ✅ `0006 (head)` |
| `pytest -q` | ✅ **134 passed** (117 + 10 yopiq vakansiya + 7 AI siyosati/erishiladiganlik) |
| OpenAPI | ✅ 53 yo'l |
| ruxsat matritsasi | ✅ `permissions: OK` |
| seed | ✅ (3 ta so'rovnoma o'zini tuzatdi) |
| student / admin build | ✅ ikkalasi |
| til kalitlari | ✅ admin 103×3, backend 102×3, to'liq mos |

`tests/test_m12.py` (10 test): yopiq vakansiya va mavjud bo'lmagan ID **bir xil
javob** berishi; ruxsatli xodim ko'rishi va **texnik admin ko'rmasligi**; ariza
yo'li yopiq vakansiyaga o'tmasligi va qator yaratmasligi; skill-gap 404 berishi;
lentada chiqmasligi **lekin taklif qilingan talaba ID bilan o'qiy olishi**;
eksport umumiy qo'riqchini ishlatishi; `viewer` kalit so'zi standart qiymatsizligi;
audit faqat maydon nomlarini yozishi; va oxirgisi — **HTTP darajasida** javoblar
bayt-baytiga bir xil bo'lishi (servis qatlamidagi `detail` solishtiruvi yetarli
emas: talaba status kodini ham ko'radi).

Qo'lda o'tkazilgan HTTP smoke (9 tekshiruv, hammasi o'tdi) shu testga ko'chirildi
— qo'lda tekshiruv regressiyani tutmaydi.

### Tashqi AI siyosati (reja §9) — qaror T

Bu Bosqich 3 ning **qaror kutayotgan** bandi edi. Kodni o'qib chiqqach ma'lum
bo'ldi: siyosat mavjud, lekin **asimmetrik** qo'llangan.

| Yo'l | Talaba tomoni | Vakansiya tomoni (ILGARI) |
|---|---|---|
| `embed_text` | `_profile_text` — ism/telefon YO'Q | `_job_text` — **korxona nomi + to'liq tavsif** |
| `score_candidate` | `mask_student_profile` + anon token | `_job_context` — **niqobsiz** |
| `chat` (skill-gap) | yo'nalish + tasdiqlangan ko'nikma | `company=` va `job_description=` **to'g'ridan-to'g'ri** |

Ya'ni talabani anonimlashtirish uchun alohida qatlam yozilgan, vakansiya esa
uchala yo'ldan ham o'z holicha chiqib ketardi. **Yopiq vakansiya qo'riqchisi
buni qoplamaydi** va shu muhim: qo'riqchi *kimga ko'rsatishni* hal qiladi,
*tashqariga nima ketishini* emas — ochiq vakansiyaning korxona nomi ham
Gemini'ga borardi.

**Qaror:** tashqi modelga **MAZMUN** ketadi, **ATRIBUTSIYA** ketmaydi.
`pii_masker.mask_job_context` — talaba niqobi turgan joyda, chunki qoida bitta
va uni uchta chaqiruv joyi ishlatadi:

- `company` maydoni neytral belgiga (`Ish beruvchi korxona`) almashadi;
- sarlavha va tavsif ichidagi korxona nomi ham almashadi — registrga sezgir
  emas, bo'shliqqa bardoshli (`EPAM  Systems` ↔ `epam systems`);
- tavsifdagi aloqa ma'lumotlari `scrub_text` bilan redaktsiya qilinadi
  (rekruter pochtasi/telefoni tavsifda uchraydi).

**Nega "yopiq vakansiya embeddingi hisoblanmasin" EMAS.** Yopiq vakansiya —
markazning asosiy ishi (korxona ochiq e'lon bermaydi, nomzod so'raydi); AI
saralashni o'sha yerda o'chirish funksiyani eng kerakli joyda o'ldiradi.
Ikkinchi va texnik sabab: ochiq/yopiq uchun ikki xil matn retsepti bitta
pgvector indeksida **taqqoslanmaydigan ikki vektor to'plamini** berardi — ball
xatosiz, logsiz siljirdi. Shu sababli `mask_job_context` ko'rinishga QARAMAYDI.

**Qolgan xavf, ochiq yozilgan:** niqob to'liq nomni tutadi, lekin xodim
tavsifda korxonani qisqartma yoki brend bilan atasa matn chiqadi. Bo'lakli
evristika **ataylab yo'q**: "Data Group" korxonasida `data` so'zini qirqish
embeddingdan eng muhim kasbiy atamani o'chirardi. Chegara
`test_m13.py::test_mask_company_does_not_scrub_partial_tokens` bilan qulflangan.

**Operatsion talab:** `_job_text` o'zgardi → deploydan keyin
`python scripts/reembed.py` **SHART** (skript docstringiga ikkinchi sabab
sifatida yozildi). Aks holda eski va yangi vektorlar aralashadi — 0006 dagi
bilan bir xil xato sinfi.

**Eski siyosatni qulflab qo'ygan test topildi:** `test_m1::test_job_text_composition`
`"UzAuto" in txt` ni talab qilardi. U yangi invariantga o'tkazildi (nom YO'Q,
ko'nikma/yo'nalish/chegara BOR) — o'chirilmadi, teskarisiga aylantirildi.

Tekshiruv: niqob vaqtincha o'chirilib, `test_m13` ning **uchala** yo'l testi
ham yiqilishi tasdiqlandi (`AssertionError: korxona nomi tashqi AI'ga ketdi`),
keyin qaytarilgach o'tdi — ya'ni testlar haqiqatan qulflaydi.

### Ruxsat ERISHILADIGANLIGI — katalog ekranini qo'shishda chiqqan ikki teshik

Katalog ekranini yozishga kirishganda ma'lum bo'ldi: `CATALOG_WRITE` =
{`DEPARTMENT_HEAD`, `SUPER_ADMIN`}, lekin admin qobig'i rollarni **qo'lda
sanardi** (`role !== "PLACEMENT_OFFICER" && role !== "SUPER_ADMIN"`) — ya'ni
katalogni to'ldirishi kerak bo'lgan rol **tizimga umuman kira olmasdi**.
Ekranni shu holatda qo'shish `App.tsx` ning o'z izohi ogohlantirgan holatni
berardi: panel ochiladi, har so'rov 403.

Ildizni qidirganda **ikkinchi** shunday teshik chiqdi: rahbarda
`STAFF_TASK_ASSIGN` bor (qaror R), lekin `GET /admin/requests` faqat
`REQUEST_REVIEW` bilan qo'riqlanardi. Ya'ni rahbar arizani tayinlay olardi,
lekin navbatni ko'rmaganidan **ariza ID'sini qaydan olishini bilmasdi** —
endpoint UI orqali erishib bo'lmaydigan holatda turardi.

Ikkalasining ildizi bitta: **UI matritsani takrorlagan**. Yechim ham bitta —
matritsani yagona manba qilib qoldirish:

| O'zgarish | Nima beradi |
|---|---|
| `permissions.perms_for(role)` | rolning barcha ruxsatlari, matritsadan hosil |
| `MeOut.permissions` → `/auth/me` | UI rolni emas, **imkoniyatni** tekshiradi |
| `App.tsx`: `if (!me.permissions.length)` | eshik ruxsat bo'yicha; talabada ro'yxat bo'sh, ya'ni avvalgidek kiritilmaydi |
| `useNavItems()` — har bandda `perm` | rahbar menyuda ishlamaydigan band ko'rmaydi; `perm` qiymati o'sha sahifaning **backend qo'riqchisidan** olingan, taxmin emas |
| Standart yo'l `items[0]?.to` | qattiq `/pipeline` qoldirilsa, `REPORT_READ` yo'q texnik admin bo'sh 403 ekran bilan ochilardi |
| `require_any_perm(...)` + `RequestQueueReader` | navbatni ko'rib chiquvchi **yoki** tayinlovchi o'qiydi. Ruxsat KENGAYTIRILMADI — mavjud huquq erishiladigan qilindi; `claim` va `review` avvalgidek faqat `REQUEST_REVIEW` da |

`permissions.py` self-check'iga yangi invariant: har bir xodim rolida kamida
bitta ruxsat bor (bo'sh bo'lsa u UI'ga kira olmaydi), talabada — hech biri.

**Yo'l-yo'lakay o'zimni tuzatdim:** self-check'ka `assert has_perm(role, X) or
has_perm(role, X)` yozib qo'ygandim — `if has_perm(role, X)` ichida, ya'ni har
doim rost, soxta tekshiruv. Bu invariant matritsaning ichki xossasi emas
(matritsa ↔ endpoint qo'riqchisi bog'liqligi), shuning uchun u o'chirildi va
o'rniga HTTP testi yozildi: `test_head_can_reach_request_queue_and_catalog`.

### Katalog boshqaruvi ekrani

`admin/src/pages/Catalog.tsx` — PROGRAM / REGION / INDUSTRY yorliqlari, 3 tilda
nom, kod, tartib, nofaollarni ko'rsatish, satr ichida tahrirlash.
**O'chirish tugmasi yo'q** — faqat `is_active` almashtirish (yozuvga talaba va
vakansiya havola qiladi, DB'da RESTRICT). 20 yangi kalit × 3 til (122 ta).

Nega kerak edi: yo'nalishlar ro'yxati loyiha boshida **ma'lum emas** va har yili
o'zgaradi (shu sababli 0006 da ENUM'dan katalogga ko'chirildi). Ekran bo'lmasa
"keyinchalik to'ldiriladi" amalda qo'lda `curl` degani edi. Seedda `rahbar`
hisobi bor, ya'ni darhol sinab ko'rish mumkin.

### Taklif qilingan yopiq vakansiya — o'lik ruxsat tiriltirildi

`visible_jobs()` taklif qilingan talabaga (`invited_at IS NOT NULL`) yopiq
vakansiyani o'qishga ruxsat beradi va buni `test_m12` servis darajasida
tekshiradi — lekin **`GET /jobs/{job_id}` yo'li umuman yo'q edi**. Ya'ni ruxsat
amalda o'lik edi: talaba "arizalarim"da taklifni ko'rardi (lavozim + korxona
nomi), lekin **nima talab qilinayotganini bila olmasdi** va taklifga javob
berishga asos yo'q edi.

- `GET /jobs/{job_id}` → `JobOut`, `visible_jobs()` qo'riqchisidan o'tadi.
  Ruxsat yo'q bo'lsa javob mavjud bo'lmagan ID bilan **bir xil**; `JobOut` da
  `visibility` maydoni yo'q, ya'ni talaba vakansiya yopiq ekanini bilib olmaydi.
- Talaba UI: "Arizalarim"da **Tafsilotlar** tugmasi, bosilganda yuklanadi
  (har qator uchun oldindan so'rov yuborish bekorchi ish). 404 yashirilmaydi —
  vakansiya yopilgan bo'lsa xato ko'rsatiladi, aks holda bo'sh blok ochilardi.

### Qolgan ish (Bosqich 3)

- **Kanalga publish** kodi bu repoda **umuman yo'q** — reja §7 yopiq vakansiyani
  Telegram kanalga chiqarishni taqiqlaydi. Qurilganda qo'riqchi bilan birga
  kelishi kerak (keyin qo'shilgan filtr — unutilgan filtr).
- ~~**Qaror kerak:** embedding matni yopiq vakansiya tavsifini tashqi AI'ga
  yuboradi.~~ **HAL QILINDI (qaror T, yuqorida):** atributsiya niqoblanadi,
  mazmun ketadi; uchala yo'l `mask_job_context` dan o'tadi.
- ~~Katalog boshqaruvi uchun admin ekrani yo'q.~~ **BAJARILDI** (yuqorida).
  `catalog_items` da hali faqat 4 ta **o'rin egallovchi** PROGRAM qatori va
  bo'sh REGION / INDUSTRY turadi — bu ma'lumot kiritish vazifasi, kod emas;
  endi ekran orqali kiritiladi.
- ~~Taklif qilingan yopiq vakansiyani talabaga ko'rsatadigan UI yo'q.~~
  **BAJARILDI** (yuqorida): `GET /jobs/{job_id}` + "Arizalarim"da tafsilot.

---

## Bosqich 4 — nomzodlar ro'yxati va rozilik (2026-09-19)

Reja §8. Bu bosqichning asosiy vazifasi — **hal qilinmagan** deb belgilab
kelingan bo'shliqni yopish.

### Yopilgan bo'shliq: dosye PII'ni roziliksiz chiqarardi

`export.py` dagi nomzod tanlash sharti shunday edi:

```python
or_(Application.ai_shortlisted_at.is_not(None),
    Application.candidacy_status.in_(_ELIGIBLE_STATUSES))
```

Ya'ni **AI saralagani yetarli** edi. `ai_shortlisted_at` esa `INTERNAL`
nomzodda ham to'ladi — talabaga hech narsa aytilmagan, rozilik so'ralmagan
odam to'liq ismi, talaba ID'si, GPA va til darajasi bilan korxonaga
beriladigan RASMIY hujjatga tushardi. Hech qanday rozilik tekshiruvi yo'q edi.

Endi: dosyega faqat **kuchda rozilik** bergan nomzod kiradi, va har
nomzodning maydonlari o'sha roziligining `allowed_fields` i bilan cheklanadi.

### PDF quruvchisi rozilik boshqaradigan qilib qayta yozildi

Bu shunchaki filtr qo'shish emas edi. `build_pdf` maydonlarni `c['name']`,
`c['program']`, `c['current_gpa']` deb o'qirdi — rozilik maydonni chiqarsa
`KeyError` bilan **500** berardi. Ikkinchi tomoni: `c.get("match_score")` bor
edi va u endi har doim `None` — ya'ni hujjatda abadiy "—" chop etadigan o'lik
qator.

- Maydonlar `_CANDIDATE_FIELDS` jadvalidan quriladi, YO'Q kalit uchun qator
  **umuman qo'shilmaydi**. "—" yozib qo'yish korxonaga "bu ma'lumot yo'q"
  degan yolg'on signal berardi (aslida bor, lekin ulashishga rozilik yo'q).
- Ism rozilikda bo'lmasa sarlavha `Nomzod #N` bo'ladi (anonim taqdim etish —
  haqiqiy holat, `KeyError` emas).
- `match_score` / `ai_reasoning` bloklari **o'chirildi** (qaror V).

### Yig'ilgan qism

| Narsa | Izoh |
|---|---|
| `consent_service` | doira qoidasi (qaror U), `active_for` / `active_for_many` (N+1 emas), idempotent `grant`, `revoke`, `filter_for_employer` |
| `candidate_list_service` | ro'yxat CRUD, a'zolik (olib tashlash = `removed_at`, sabab majburiy), `request_consent`, `share`, `close`, `other_active_processes` |
| `GET /admin/students` | reja §8 filtrlari: ism/ID, yo'nalish, kurs, bitiruv yili, bandlik holati, **til (shu daraja VA yuqori)**, min GPA, ko'nikma. Busiz xodim faqat AI saralagan nomzodlar orasidan tanlardi, ya'ni AI ko'rmagan talaba hech qachon ro'yxatga tushmasdi |
| 11 yangi endpoint | `/lists` (8) + `/consents` (3) |
| Talaba UI | "Arizalarim"da rozilik tugmalari + alohida "Roziliklarim" sahifasi (bekor qilish, tarix) |
| Bot | taklifga javob tugmalari (inline), "Roziliklarim" menyusi, bekor qilish |
| Admin UI | ro'yxatlar ekrani: tuzish, talaba qidiruvi bilan a'zo qo'shish, rozilik so'rash, taqdim etish, yopish, "boshqa korxonalardagi faol jarayonlar" |

### Rozilikni faqat talabaning O'ZI beradi

Xodim uchun rozilik yozish endpointi **yo'q** va bu ataylab: dalil talabaning
o'z amali bo'lishi kerak. Kanal va IP saqlanadi — smoke testda rozilik
**botdan** berildi va dalilga `channel=bot` yozildi, holat hodisasi ham
`source=bot` bilan tushdi.

### Yo'l-yo'lakay topilgan va tuzatilgan uchta xato (MENING)

1. **`model_validate(obj, update=...)` YO'Q.** `update` — `model_copy` ning
   parametri (pydantic v2). Imzoni tekshirib ko'rdim: `['obj', 'strict',
   'from_attributes', 'context']`. Bu `TypeError` bilan 500 berardi.
2. **Eskirgan to'plam (`populate_existing`).** `get_or_404` bitta sessiyada
   ikkinchi marta chaqirilganda SQLAlchemy identity map'dagi obyektni
   qaytarib, allaqachon yuklangan `members` to'plamini QAYTA YOZMAYDI. Ya'ni
   "o'qi → a'zo qo'sh → qayta o'qi" ketma-ketligida javob **a'zosiz** ro'yxat
   ko'rsatardi — xatosiz, logsiz. Test buni tutdi.
3. **`MissingGreenlet` yana ikki joyda:** (a) `add_member` javobida yangi
   qatorning `member.student` munosabati yuklanmagan edi — endpoint to'liq
   ro'yxatni qaytaradigan qilindi; (b) `student_respond` javobida
   `updated_at` (`onupdate=func.now()`) flushdan keyin expire bo'lib, javob
   sxemasi uni o'qiyotganda lazy load chaqirilardi — aniq `refresh`.

Bundan tashqari o'zimning `add_member` endpointida
`member.student if member.candidacy_id or True else None` degan ma'nosiz
satr qolgan edi (har doim `member.student`) — olib tashlandi.

### Vakansiyasiz ro'yxatda rozilik so'rash bloklandi (qaror Z)

Birinchi yozganimda vakansiyasiz ro'yxat uchun ham xabar yuborardim. Lekin
nomzodlik bo'lmasa talabaning **javob beradigan joyi yo'q**: xabar keladi,
"roziman" tugmasi esa "Arizalarim"da paydo bo'lmaydi. Bu Bosqich 3 da
tuzatgan "erishib bo'lmaydigan ruxsat" xatosining aynan o'zi, shuning uchun
409 qo'ydim: ro'yxat rejalashtirish uchun vakansiyasiz turishi mumkin, lekin
rozilik so'rashdan oldin vakansiya belgilanadi.

### Tekshiruv

| Tekshiruv | Natija |
|---|---|
| `compileall` / `ruff` | ✅ `EXIT=0` |
| `pytest -q` | ✅ **150 passed** (134 + 16 yangi) |
| OpenAPI | ✅ 65 yo'l (53 → 65) |
| ruxsat matritsasi | ✅ `permissions: OK` |
| student / admin build | ✅ |
| til kalitlari | ✅ backend 119×3, student 121×3, admin 162×3 |

`tests/test_m14.py` (16 test): roziliksiz dosye 409; rozilik berilgach 200;
bekor qilingach yana 409; vakansiya doirasi boshqa vakansiyani qoplamasligi;
korxona doirasi barchasini qoplashi; `grant` idempotentligi; doirasiz rozilik
rad etilishi; AI maydonlari chiqmasligi; tor rozilik hurmat qilinishi; PDF
qisman maydonlar bilan yiqilmasligi; **to'liq oqim** (INTERNAL jim → INVITED →
DECLINED/CONSENTED → SHARED); a'zolik o'zi huquq bermasligi; ikki ro'yxat bir
nomzodlik yaratishi; olib tashlashda sabab majburiyligi va tarix saqlanishi;
vakansiyasiz ro'yxatda rozilik so'rash bloklanishi.

Uchidan-uchiga HTTP smoke (13 tekshiruv, hammasi o'tdi) — muhim natijalar:

```
3) ROZILIKSIZ taqdim etish: 409
6) BOTDAN rozilik: 200 nomzodlik=CONSENTED
7) dalil: kanal=bot doira=Smoke muhandis / SmokeKorxona v=v1
8) taqdim etish: 200 {'shared': 1, 'blocked': []}
9) dosye: 200 b'%PDF' chiqarilgan=0
11) bekordan keyin dosye: 409
12) nomzodlik hodisalari: [('INTERNAL','INVITED','web'), ('INVITED','CONSENTED','bot'), ('CONSENTED','SHARED','web')]
13) xabarlar: ['notify.consent_requested', 'notify.shared_with_employer']
```

13-satr muhim: xabarlar ANIQ ikkita va tartibda — `INTERNAL` bosqichda
talabaga hech narsa ketmagan (reja §8 qabul mezoni), "yuborildi" xabari esa
`shared_at` bilan bir paytda ketgan, bir soniya oldin emas.

### Qolgan ish (Bosqich 4)

- `followup_tasks` (kuzatuv savollari navbati) — jadval 0005 da bor, servis
  yo'q. Reja §11 bo'yicha `SHARED` hodisasidan boshlanadi.
- `employer_access_links` / `employer_access_logs` — **Bosqich 6** vazifasi
  (korxona uchun maxsus havola), jadvallar tayyor turibdi.
- Rozilik matni (`text_version = "v1"`) hozir kod ichidagi kalitlar bilan
  ko'rsatiladi. Yuridik matn kelsa yangi versiya kiritiladi va eski rozilik
  yangi matnni qoplamaydi — mexanizm shunga tayyor.

---

## Bosqich 5 — ishonchli xabarnoma va qo'lda natija qaydi (2026-09-19)

Reja §9. **Reliz 1 shu bosqich yakunida.**

Bu bosqich ko'p qismi allaqachon qurilgan infratuzilma ustiga tushdi, shuning
uchun avval **sanoq** o'tkazildi (4 mustaqil o'quvchi: outbox, natija qaydi,
kuzatuv, semantika). Sanoq 31 ta yetishmayotgan narsa va **18 ta nuqson**
topdi — ulardan ikkitasi shu sessiyada men yozgan kodda edi.

### Reja §9 ning 6 maydoni: beshtasi bor edi, bittasi o'lik

| Maydon | Holat |
|---|---|
| `dedup_key` | ✅ `UNIQUE` + `ON CONFLICT DO NOTHING` |
| retry/backoff | ✅ 1/2/4/8/16 daqiqa (izoh "32" deb yozilgan edi — tuzatildi: oltinchi urinishdan keyin `FAILED`, ya'ni oltinchi kechikish qo'llanmaydi) |
| `attempts` | ✅ |
| **`provider_message_id`** | ❌ **ustun bor edi, hech qachon yozilmasdi** |
| `last_error` | ⚠️ bor, lekin umumiy matn ("Telegram API rad etdi") |
| `sent_at` | ✅ |

`send_message` va `mailer.send` `bool` qaytarardi, ya'ni Telegramning
`result.message_id` si va provayderning haqiqiy xato sababi TASHLANARDI.
Yechim — `app/core/delivery.py` dagi `SendResult`:

- `message_id` saqlanadi;
- `error` — Telegramning `description` maydoni (umumiy matn emas);
- `ambiguous` — **timeout/uzilish**, ya'ni yuborilgan-yubormagani BILINMAYDI;
- `__bool__` ATAYLAB aniqlangan: dataclass o'zi har doim rost bo'lardi va
  mavjud `if not sent:` chaqiruvlari jimgina teskari ishlardi.

### Drenajdagi uchta nosozlik (eng og'iri)

**1. Docstring yolg'on gapirardi.** "Har birini ALOHIDA commit qiladi"
deyilgan, kodda esa commit BITTA — 50 qatorlik tsikldan keyin. Falokat
sahnasi haqiqiy: SMTP javob bermasa (15s timeout) 30 qator 450s oladi,
Celery `task_time_limit=300` da taskni **o'ldiradi**, commit bajarilmaydi →
muvaffaqiyatli yetkazilgan xabarlarning qaydi rollback bo'ladi va `attempts`
ham saqlanmaydi. Keyingi tikda xuddi shu qatorlar qaytadan olinadi: **talaba
xabarni har tikda qayta oladi**, qator hech qachon `FAILED` bo'lmaydi.
Endi qatorlar BITTADAN olinadi va har biri alohida commit qilinadi.

**2. Zaharli qator butun navbatni bloklardi.** `_deliver` ning birinchi amali
`t(template_key, **payload)`, u esa `str.format` chaqiradi: shablonda
`{company}` bor-u payload'da yo'q bo'lsa `KeyError`. Tsiklda `try/except`
yo'q edi, ya'ni istisno tashqariga chiqib commitni bajarilmas qilardi va
zaharli qator `created_at` bo'yicha HAR SAFAR birinchi bo'lib olinardi —
bitta nosoz qator tufayli **hech kim hech qanday xabar olmasdi**. Endi har
qator `try/except` ichida, xato qatorga yoziladi.

**3. Celery vaqt limiti.** `_TIME_BUDGET_SECONDS = 180` — task
`task_soft_time_limit` (240s) dan oldin O'ZI to'xtaydi.

### Telegram bog'lanmagan holat: xato emas, kanal yo'qligi

`OutboxStatus.SKIPPED` aynan shu uchun yaratilgan, lekin drenaj undan
foydalanmasdi: `telegram_id` yo'qligi oddiy provayder xatosi kabi 6 marta
qayta urinilib ~31 daqiqadan keyin `FAILED` bo'lardi. Monitoringda "provayder
ishlamadi" bilan "kanal mavjud emas" aralashardi.

Endi qoida BITTA joyda — `_unavailable_channel(row, user)`. U ikki holatni
ham qoplaydi (PLATFORM va bog'lanmagan Telegram) va `attempts` ni
OSHIRMAYDI: `attempts` HAQIQIY yuborish urinishlarini sanaydi. Ilgari PLATFORM
`attempts=0` bilan skip bo'lardi, Telegram esa `attempts` ni oshirardi — bir
xil hodisa, ikki xil hisob.

### Qo'lda natija qaydi

`applications` da natija ustunlari 0005 dan beri BOR edi (`started_on`,
`started_company_id`, `started_position`, `outcome_source`,
`outcome_recorded_by/at`) — lekin **yozadigan kod yo'q edi**, ya'ni
`INTERVIEW`/`OFFERED`/`STARTED` holatlariga hech qanday yo'l bilan yetib
borilmasdi. Pipeline ekrani `STARTED` ustunini ko'rsatardi, u ustunga
o'tkazish tugmasi esa yo'q edi.

`candidacy_service` qo'shildi va u ikki narsani birlashtiradi:

- **Ruxsat etilgan o'tishlar jadvali** (`NORMAL`). Ilgari ketma-ketlik
  hech qayerda yozilmagan edi: uchta o'tish uchta funksiyada uchta boshqa
  shaklda tekshirilardi, to'rtinchi joy (`job_service.apply`) esa hech narsa
  tekshirmasdi — `DECLINED` dan `SHARED` ga o'tib ketish mumkin edi.
- **Bosqich o'tkazib yuborish** taqiqlanmaydi (korxona to'g'ridan-to'g'ri ish
  taklif qilishi mumkin), lekin **sabab majburiy** va auditga
  `skipped_stage: true` yoziladi (reja §8).

`STARTED` uchun korxona, lavozim va sana MAJBURIY. Kelajakdagi sana rad
etiladi — "boshlaydi" va "boshladi" boshqa narsalar. Yakunlangan nomzodlik
o'zgartirilmaydi (409), aks holda "talaba rad etdi" dan keyin xodim uni
qaytarib qo'yishi mumkin bo'lardi.

**IDEMPOTENT:** bir xil holat qayta yuborilsa yangi `status_event` yozilmaydi
(reja §9 qabul mezoni) — aks holda "necha marta suhbatga chaqirildi" hisoboti
xodim tugmani ikki marta bosgani uchun yolg'on chiqardi.

### Ish boshlash → bandlik holati snapshot'i

`SurveySource.PLACEMENT` enumi "STARTED nomzodlikdan avtomatik" deb izohlangan
edi, lekin chaqiruvchi kod yo'q edi. Natijada ish boshlagan talaba
so'rovnomasida `SEEKING` bo'lib qolardi va **xodim uni yangi ro'yxatlarga
qo'shib yurardi**. Endi `STARTED` qaydi `EmploymentSurvey(status=EMPLOYED,
source=PLACEMENT, recorded_by=<xodim>)` yozadi — reja §12 dagi "o'zi bildirgan
/ markaz tasdiqlagan" ajratmasi shu bilan ta'minlanadi.

Smoke testda tasdiqlandi: qayddan keyin talaba `SEEKING` qidiruvidan chiqib
`EMPLOYED` qidiruviga o'tdi.

### Migratsiya 0007 — natija butunligi

`applications` jadvalida **birorta CHECK yo'q** edi. Uchtasi qo'shildi:

- `ck_applications_shared_needs_time` — taqdim etilgan nomzodlikda vaqt
  bo'lishi shart. `candidate_lists` da ekvivalenti bor edi, `applications` da
  yo'q — va aynan shu sababli quyidagi nuqson jimgina o'tib ketgan.
- `ck_applications_started_needs_details` — yarim to'ldirilgan "ish boshladi"
  qatori hisobotda son bo'lib turadi-yu, korxona kesimida ko'rsatilmaydi.
- `ck_applications_outcome_source` — `STAFF`/`STUDENT`/`EMPLOYER`. Ustun
  `VARCHAR(20)` bo'lib qoladi (PG enum emas: Bosqich 6 da `EMPLOYER` havolasi
  qiymat qo'shadi va har safar `ALTER TYPE` yozishdan CHECK arzon).

Backfill CHECKdan OLDIN: mavjud nomuvofiq qatorlar tuzatiladi, aks holda
`ADD CONSTRAINT` yiqilib migratsiya yarim yo'lda to'xtardi. To'ldirib
bo'lmaydigan `STARTED` qatorlar `OFFERED` ga qaytariladi va sabab ustunga
yoziladi — "taklif berilgan" fakti saqlanadi, tasdiqlanmagan "boshladi"
da'vosi olib tashlanadi.

Cheklovlar ORM `__table_args__` da ham e'lon qilindi: 0006 dagi dars —
e'lon qilinmagan cheklovni `alembic --autogenerate` "ortiqcha" deb o'chirishni
taklif qiladi.

### Sanoq topgan boshqa nuqsonlar (hammasi tuzatildi)

| Nuqson | Oqibati |
|---|---|
| `share()` `applications.shared_at` ni YOZMASDI | Holat `SHARED`, vaqt `NULL`. `idx_applications_shared` indeksi shu ustunga qurilgan, 0005 eski qatorlarga backfill qilgan, kuzatuv (reja §11) shundan boshlanadi — ya'ni "taqdim etilgan nomzodlar" hisoboti YANGI qatorlarni umuman ko'rmasdi |
| Dosye `ai_shortlisted_at` ni yetarli deb bilardi | AI saralagan, lekin talabaga hech narsa aytilmagan `INTERNAL` nomzod PDF'ga tushardi. Korxona doirasidagi roziligi bor talaba BOSHQA vakansiya bo'yicha ham eksport qilinardi, va eksport `status_event` yozmaydi, xabar yubormaydi — ya'ni ma'lumot korxonaga ketardi-yu, tizimda izi ham, talabada xabari ham bo'lmasdi. Endi dosye = TAQDIM ETILGAN ro'yxatning rasmiy ko'rinishi |
| `status_reason` ustuni hech qachon yozilmasdi | "Nega rad etildi" savoliga javob ustunda emas, boshqa jadvalda edi; kartochka uni o'qisa har doim bo'sh chiqardi |
| `NotificationChannel` izohi "PLATFORM har doim ishlaydi" deb yozardi | KODGA TESKARI. Shunga ishongan dasturchi zaxira kanal sifatida PLATFORM ishlatardi va xabar jimgina tashlanardi |
| `ambiguous` faqat YOZILARDI, o'qilmasdi (**mening bir soat oldingi kodim**) | `delivery.py` izohi "operator `last_error` da ko'radi" deb da'vo qilardi, lekin pochta yo'lida matn "SMTP: Connection reset" bo'lib oddiy yetkazilmaslikdan farq qilmasdi. Endi `NOANIQ (dublikat bo'lishi mumkin)` prefiksi matnga qo'shiladi |
| Botda rozilik ogohlantirishi YO'Q edi | Spec (qaror Y) "botda ham ko'rsatiladi" deb da'vo qilardi. Bot — birlamchi kanal, ya'ni web'ga kirmagan talaba "bekor qilsam yuklab olingan nusxa qaytarib olinmaydi" ogohlantirishini umuman ko'rmasdi, keyin esa "o'chirildi" deb o'ylardi. Yuridik nizoda `text_version="v1"` uning ko'rganini tasdiqlagan bo'lardi |
| UI "Rozilik so'raldi: 10 ta" deb YETKAZILGANINI tasdiqlardi | O'sha paytda qatorlar hali `PENDING`. Matn "navbatga qo'yildi" ga o'zgartirildi va fon yetkazishi haqida eslatma qo'shildi |
| Talabaga XOM enum ko'rsatilardi ("SHARED") | Talaba buni "korxona ko'rdi" deb tushunishi mumkin — aslida faqat yuborilgan. Reja §9 aynan shu aralashtirishni taqiqlaydi. 11 holat × 3 til, web va botda |
| `outcome_source` izohi kichik harfda yozilgan edi | "staff" va "STAFF" ikki xil qiymat bo'lib, reja §12 ajratmasi buzilardi |

### Tekshiruv

| Tekshiruv | Natija |
|---|---|
| `compileall` / `ruff` / ruxsat matritsasi | ✅ `EXIT=0` |
| `alembic upgrade head` | ✅ `0007 (head)`, downgrade→upgrade aylanishi ham |
| `pytest -q` | ✅ **166 passed** (150 + 16 yangi) |
| OpenAPI | ✅ 66 yo'l |
| seed | ✅ |
| student / admin build | ✅ |
| til kalitlari | ✅ admin 182×3, student 132×3, backend 130×3 |

`tests/test_m15.py` (15 test): `SendResult.__bool__` xatoda yolg'on bo'lishi;
`message_id` o'qilishi; Telegramning haqiqiy `description` saqlanishi; timeout
`ambiguous` deb belgilanishi; o'qilmaydigan 200 javob YUBORILGAN deb
hisoblanishi (aks holda dublikat); drenaj `provider_message_id` ni yozishi;
xato matni saqlanib qator retry'ga tushishi; Telegram bog'lanmagan holat
`attempts` ni sarflamasdan `SKIPPED` bo'lishi; noaniqlik `last_error` da
ko'rinishi; oddiy o'tish va IDEMPOTENTLIK; bosqich o'tkazishda sabab
majburiyligi; `STARTED` uchun uch maydon va kelajak sanasi rad etilishi;
`PLACEMENT` snapshot yaratilishi; yakunlangan nomzodlik qayta ochilmasligi;
DB CHECK xom SQL bilan yozilgan yarim `STARTED` qatorni to'sishi.

Uchidan-uchiga HTTP smoke (10 tekshiruv, hammasi o'tdi):

```
3) bosqich o'tkazib + maydonsiz: 422 -> "SABAB majburiy"
5) ish boshlash: 200 -> STARTED | Backend muhandis | manba=EMPLOYER
6) yakunlangandan keyin: 409
7) SEEKING qidiruvda: []   EMPLOYED qidiruvda: ['Kamola Tursunova']
9) hodisalar: [('SHARED','INTERVIEW','-'), ('INTERVIEW','OFFERED','sabab'), ('OFFERED','STARTED','-')]
10) so'rovnomalar: [('SEEKING','REGISTRATION'), ('EMPLOYED','PLACEMENT','O5 Korxona')]
```

### Qolgan ish

- **`PLATFORM` kanali** — reja §9 uni talab qiladi, spec (qaror S) esa ataylab
  doiradan chiqargan. Bu **bilib qabul qilingan qarz**: yoki in-app
  bildirishnoma o'quvchisi qo'shiladi, yoki qaror S reja bilan kelishtiriladi.
  Hozircha kod izohlari ikkalasini ham aniq yozadi.
- **Outbox holatini ko'rsatadigan ekran yo'q.** `FAILED`/`SKIPPED` qatorlarni
  faqat worker logida ko'rish mumkin, ya'ni xodim "xabar yetmadi" ni bilmaydi.
  Reja §13 (Bosqich 9) "muvaffaqiyatsiz xabarlar ko'rinishi" deb shuni
  talab qiladi — Bosqich 5 doirasidan tashqarida, lekin UI matnlari endi
  "navbatga qo'yildi" deb HALOL yozadi.
- **`followup_tasks`** — reja §11, ya'ni **Bosqich 7**. Model to'liq, lekin
  o'lik: servis, worker, bot callback va interval sozlamalari yo'q. Oldingi
  hisobotda buni Bosqich 4/5 qoldig'i deb yozganman — **xato**, u Bosqich 7.
  Sanoq shuni ham topdi: `FollowUpStage.OFFER/START` va
  `CandidacyStatus.OFFERED/STARTED` bir xil bosqichni IKKI XIL nom bilan
  ataydi (`'OFFER'` vs `'OFFERED'`), ya'ni `CandidacyStatus(task.stage.value)`
  `ValueError` beradi — Bosqich 7 da aniq xaritalash yozilishi kerak.
- Kuzatuv savoli tugmali bo'lishi kerak, lekin `NotificationOutbox` da
  `reply_markup` maydoni yo'q — Bosqich 7 da outbox kengaytiriladi yoki
  kuzatuv uni chetlab o'tadi (chetlab o'tsa reja §9 kafolatlari yo'qoladi).

---

## Bosqich 6 — korxona uchun maxsus havola (2026-09-20)

Reja §10. Jadvallar (`employer_access_links`, `employer_access_logs`) 0005 da
tayyor edi va yaxshi loyihalangan — token xeshi, prefiks, muddat, bekor
qilish, rotatsiya zanjiri va **bloklangan urinishlarni ham yozadigan**
append-only jurnal. Migratsiya kerak bo'lmadi.

### Asosiy qoida: parolsiz ≠ tekshiruvsiz

Korxona uchun akkaunt tizimi birinchi relizga kirmaydi (reja §3), kirish
kaliti — havoladagi token. Butun modul shu farq ustiga qurilgan: **har bir
amal** (ko'rish, yuklab olish, qiziqish bildirish) to'rt narsani QAYTADAN
tekshiradi:

1. havola (mavjud, muddati o'tmagan, bekor qilinmagan);
2. nomzodning ro'yxatdagi a'zoligi (olib tashlanmagan);
3. nomzodlikning TAQDIM ETILGAN holati;
4. talabaning **HOZIRGI** roziligi.

Uchtasi (a'zolik + holat + rozilik) `candidate_access()` da — bitta joyda.
Ilgari uni uchta yo'lga alohida yozib qo'yganimda to'rtinchi yo'l
qo'shilganda biri unutilishi aniq edi.

### Presigned URL RAD ETILDI

MinIO `presigned_get_url` beradi va bu oson yo'l bo'lardi. Lekin bir marta
berilgan presigned havola **rozilik bekor qilingandan keyin ham** 15 daqiqa
ishlab turadi — bu reja §10 ning "har amal joriy rozilikni qayta tekshirsin"
talabini buzadi, va "fayllar public storage orqali chetlab o'tilmasin"
bandiga ham to'g'ri kelmaydi. Shuning uchun hujjat **ilova orqali oqib
o'tadi**: `Cache-Control: no-store` va `Content-Disposition: attachment`.

### Hujjatlar: birinchi relizda ochilmaydi va bu ATAYLAB

Reja §10: "Birinchi relizda roziliksiz asl CV'ni ochma". v1 rozilik matni
faqat profil maydonlarini qoplaydi (`DEFAULT_ALLOWED_FIELDS`), ya'ni
`allowed_document_ids` odatda **bo'sh** bo'ladi va hujjat ro'yxati bo'sh
chiqadi. Mexanizm esa tirik va sinalgan: rozilikka hujjat ID'si yozilsa
ochiladi.

Hujjat uchun uchta shart: rozilikda **aniq sanab o'tilgan**, AYNAN shu
talabaga tegishli, va **xodim tasdiqlagan** (`status = AI_VERIFIED` VA
`verified_by IS NOT NULL`). Oxirgisi qat'iyroq: AI avtomatik tasdiqlaganda
`verified_by` bo'sh qoladi, qaror I esa korxonaga faqat xodim tasdiqlagan
ma'lumot borishini talab qiladi.

Korxonaga sabab AYTILMAYDI — hammasi bir xil 404. Aniq sabab faqat jurnalda
(`document_not_in_consent`, `document_not_staff_verified`,
`document_belongs_to_another_student`, `not_a_member`, ...), ya'ni markaz
ko'radi, korxona esa qaysi tekshiruv ishlaganini bilmaydi.

### Token

`secrets.token_urlsafe(32)` — 256 bit. Bazada faqat SHA-256 xeshi; xom token
**faqat yaratish/rotatsiya javobida**, bir marta. Auditga havola ID'si va
12-belgili prefiks yoziladi, token XOM KO'RINISHDA YOZILMAYDI (reja §10).
Admin UI bu blokni ataylab ko'zga tashlanadigan qilib ko'rsatadi: "hozir
nusxa oling, qayta ko'rsatilmaydi".

Faol havolalar soni cheklangan (`EMPLOYER_LINK_MAX_ACTIVE = 3`) — cheksiz
bo'lsa rotatsiyaning ma'nosi qolmaydi, eskilari ham ishlab turardi.

Muddati o'tgan/bekor qilingan havola uchun **410**, mavjud bo'lmagani uchun
**404**. Farqdan xavf yo'q: tokenni ko'rgan odam uni allaqachon biladi, ya'ni
"bu token bir vaqtda ishlagan" degan ma'lumot unga yangilik emas. Buning
o'rniga korxona nima qilishini aniq biladi — yangi havola so'rash.

### Korxona sahifasi: HTML, yangi bog'liqliksiz

Uchinchi Vite ilovasi bitta sahifa uchun ortiqcha, Jinja2 ham bitta sahifa
uchun yangi bog'liqlik. Sahifa `html.escape` bilan qo'lda yozilgan — dosye
PDF'idagi bilan bir xil naqsh, va u YAGONA himoya bo'lgani uchun test bilan
qulflangan: korxona nomiga `<img src=x onerror=...>`, talaba ismiga
`<script>` yozib tekshirildi.

Kontent muzokarasi: brauzer `text/html` so'raydi → sahifa; `*/*` (curl,
testlar) → JSON. Standart javob mashina o'qiydigan bo'lib qoladi.

Sahifada `X-Robots-Tag: noindex, nofollow` va `Cache-Control: no-store` —
havola ortidagi ma'lumot PII.

### Noto'g'ri talqinning oldi olindi

Reja §10 ikki narsani aniq ogohlantiradi va ikkisi ham **majburiy maydon**
qilib qo'yilgan:

- `EmployerViewOut.disclaimer` — javobdan olib tashlab bo'lmaydi. Matn:
  havola KIRISH KALITI, korxonani **autentifikatsiya qilmaydi**; jurnal
  havola ochilganini qayd etadi, aniq shaxsning ko'rganini tasdiqlamaydi.
- Admin UI jurnal ustida aynan shu matnni ko'rsatadi — hisobot yozadigan
  odam "falonchi HR ko'rdi" deb talqin qilmasligi uchun.

Qiziqish bildirish **holatni o'zgartirmaydi**: nomzodlik bosqichini faqat
xodim qo'lda qayd etadi (reja §9). Qiziqish — signal, qaror emas; aks holda
tashqi tomon tizimning biznes holatini boshqarib ketardi. Ro'yxat egasiga
outbox orqali xabar ketadi, `dedup_key` esa takroriy bosishda yangi xabar
yaratmaydi.

### Yo'l-yo'lakay tuzatilgan narsalar

- **`MissingGreenlet` (8 test)**: `resolve()` da ro'yxatning korxona va
  vakansiya munosabatlari, `visible_candidates()` da talabaning yo'nalish va
  ko'nikmalari eager yuklanmagan edi. Sessiya `expire_on_commit=False` bilan
  ishlaydi, ya'ni commit aybdor emas — faqat eager load yetishmagan.
- **Smoke skriptimda soxta ijobiy**: "xom token javobda bormi" tekshiruvi
  `"token" in k` deb yozilgan va `token_prefix` kalitiga mos kelib "bor"
  degan. Endi test aniq: `"token" not in rows[0]` va `token not in str(rows)`.
- **Docker compose override**: hostdagi 6379 portni ISH loyihasining
  `savdochi_redis` konteyneri band qilgan. `ports: []` yetmaydi — compose
  ro'yxatlarni QO'SHIB birlashtiradi; `ports: !override []` kerak. Ish
  konteyneriga tegilmadi.

### Tekshiruv

| Tekshiruv | Natija |
|---|---|
| `compileall` / `ruff` / ruxsat matritsasi | ✅ `EXIT=0` |
| `pytest -q` | ✅ **185 passed** (166 + 19 yangi) |
| OpenAPI | ✅ 73 yo'l (66 → 73) |
| student / admin build | ✅ |
| til kalitlari | ✅ admin 195×3, student 132×3, backend 133×3 |

`tests/test_m16.py` (19 test) — reja §10 qabul mezonining har bir bandi:
muddati o'tgan havola (410 + jurnal), bekor qilingan havola (410 + jurnal),
noma'lum token (404), rotatsiya eskisini o'ldirishi, **roziligi bekor
qilingan nomzod ro'yxatdan tushishi**, olib tashlangan a'zo ko'rinmasligi,
`CONSENTED` (taqdim etilmagan) nomzod ko'rinmasligi, **tasdiqlanmagan fayl
bloklanishi**, rozilikda yo'q hujjat bloklanishi, **document ID almashtirish**
bloklanishi (boshqa talabaning hujjati rozilikka yozilgan bo'lsa ham),
**boshqa ro'yxat nomzodi** bloklanishi, xom token bazada/auditda/javobda
bo'lmasligi, faol havola chegarasi, taqdim etilmagan ro'yxatga havola
berilmasligi, talaba havolani boshqara olmasligi, qiziqish qayd etilishi va
takroriy bosishda yangi xabar yaratilmasligi, HTML escaping, JSON standart
bo'lib qolishi.

Uchidan-uchiga smoke (9 tekshiruv):

```
1) havola: 201 token uzunligi=43 prefiks=Czsfgc_XIjlm
3) korxona JSON: nomzod=1, hujjatlar=[] (v1 rozilik hujjatni qoplamaydi)
4) korxona HTML: 200 text/html cache=no-store
6) jurnal: [('INTEREST','ok'), ('VIEW','ok'), ('VIEW','ok')]
7) rozilik bekor qilingach: nomzod=0
8) rotatsiya: eski havola 410, yangi 200
```

### Qolgan ish (Bosqich 6)

- **Tezlikni cheklash yo'q.** Token 256 bit, ya'ni topib olish amalda
  mumkin emas, lekin qo'lga tushgan havola bo'yicha cheksiz so'rov yuborish
  mumkin. Reja §10 buni talab qilmaydi; reja §13 (Bosqich 9,
  "operatsion mustahkamlash") doirasiga kiradi.
- **CV ichidagi kontaktlar** uchun haqiqiy redaksiya yo'q. Hozir hujjat
  umuman ochilmaydi (v1 rozilik qoplamaydi), ya'ni reja §10 talabi
  buzilmaydi. Hujjat ulashish yoqilganda redaksiya YOKI hujjat darajasidagi
  alohida rozilik matni kerak bo'ladi.
- Korxona sahifasi faqat o'zbek tilida (`Accept-Language` faqat ogohlantirish
  matniga ta'sir qiladi). Maydon yorliqlari kodda o'zbekcha.

---

## Bosqich 8 — hisobotlar va eksport (2026-09-20)

Reja §12. Beshta hisobot oilasi + noyob sanoq + CSV eksport. Migratsiya
kerak bo'lmadi — barcha ma'lumot mavjud jadvallarda.

### Eng muhim qaror: konversiya manbai — `status_events`, joriy holat EMAS

Joriy holatni tartib bo'yicha solishtirish oson yo'l bo'lardi: "holati
`OFFERED` bo'lsa, demak `INTERVIEW` dan o'tgan". Lekin Bosqich 5 da bosqichni
**o'tkazib yuborish** joriy qilingan (korxona suhbatsiz taklif qilishi
mumkin, sabab majburiy). Ya'ni `OFFERED` nomzodda suhbat **bo'lmagan** bo'lishi
mumkin, va tartib bo'yicha sanoq suhbat konversiyasini SOXTA oshirardi.

Endi har bosqich `status_events` da o'sha `new_status` bilan yozuv
BORLIGIGA qarab sanaladi. Test buni aniq qulflaydi: namunadagi 6-nomzod
suhbatsiz taklif olgan va `INTERVIEW` sanog'iga KIRMAYDI.

**Qolgan chegara, javobda ochiq yozilgan:** 0005 migratsiyasi eski
nomzodliklar uchun `status_events` yozmagan (jadval shu migratsiyada
yaratilgan). Ular "taklif qilingan, keyingi bosqichga yetmagan" bo'lib
ko'rinadi. `caveat` maydoni buni aytadi.

### Ikkinchi qaror: KOGORTA usuli

Konversiya denominatori — shu oraliqda **taklif qilingan** nomzodliklar
(`invited_at`). Keyingi bosqichlar AYNAN SHU to'plam bo'yicha sanaladi,
sanadan qat'i nazar.

Muqobil usul ("har bosqichni o'z sanasi bilan sanash") foizlarni ma'nosiz
qilardi: yanvarda taklif qilingan 100 kishi va martda ishni boshlagan 5 kishi
BOSHQA odamlar — ularning nisbati konversiya emas. Reja §12 qabul mezoni
("o'n nomzoddan ikki talaba ish boshlagan namunada natija ikki") ham kogorta
usuliga mos.

`INTERNAL` nomzodliklar kogortada YO'Q: `invited_at` bo'sh, ya'ni talabaga
hech narsa aytilmagan (reja §8 — ichki tayyorlash jim).

### Uchinchi qaror: tushuntirish PAYLOADDA, hujjatda emas

Reja §12: "Sana filtrida qaysi hodisa sanasi ishlatilishini va foizlar
denominatorini hujjatlashtir." Har javob `date_field` va `denominator`
maydonlarini QAYTARADI, admin UI ularni har hisobot ostida ko'rsatadi, va
CSV faylning boshida ikki ustunli metama'lumot qatorlari turadi.

Sabab: sonlarni ko'rgan odam hujjatni o'qimaydi. Fayl esa dashboarddan
ajralib, pochta orqali sayohat qiladi — tushuntirish u bilan birga ketishi
kerak.

**Korxonalar hisobotida har ustun O'Z sanasini ishlatadi** va bu ham javobda
yozilgan: martda taqdim etilgan nomzod may oyida ishni boshlashi mumkin,
bitta sana bilan filtrlasak "may hisobotida ish boshlagan 0" chiqardi.
Shuning uchun `denominator` matni ustunlarni foiz sifatida solishtirmaslikni
ANIQ aytadi.

### To'rtinchi qaror: bo'sh denominator `null`, 0 EMAS

Nol denominatorli foiz aniqlanmagan. `0%` deb ko'rsatish "konversiya nol"
degan YOLG'ON o'qiladi — aslida o'lchash uchun ma'lumot yo'q. UI `—`
ko'rsatadi. `_pct(5, 0) is None` alohida test bilan qulflangan.

### Noyob sanoq (reja §12 qabul mezoni)

Uchta o'lcham ALOHIDA qaytadi va ularning bir xil emasligi `denominator`
matnida yozilgan:

| O'lcham | Ma'nosi |
|---|---|
| `list_memberships` | ro'yxat a'zoliklari (bir talaba bir necha ro'yxatda) |
| `unique_students_in_lists` | NOYOB talaba |
| `candidacies` | nomzodliklar |
| `unique_students_invited` | noyob taklif qilingan talaba |
| `start_events` | ish boshlash hodisalari |
| `unique_students_started` | noyob ish boshlagan talaba |

Test: bir talaba ikki ro'yxatda → `list_memberships = 2`,
`unique_students_in_lists = 1`.

### Manba ajratmasi (reja §12)

Bandlik hisobotida `employed_confirmed` (markaz tasdiqlagan,
`SurveySource.PLACEMENT` — Bosqich 5 da qo'shilgan snapshot) va
`employed_self_reported` (talabaning o'zi bildirgani, TEKSHIRILMAGAN)
alohida ustunlar. Ikkisi bir xil ishonchga ega emas va hisobotda
aralashmasligi kerak.

Bu hisobotda **sana filtri YO'Q** va bu ataylab: u HOLAT kesimi ("hozir
nechta talaba band"), hodisa oqimi emas. `date_field: null` qaytadi va UI
"sana filtri yo'q (holat kesimi)" deb yozadi.

### Eksport

CSV (UTF-8 **BOM** bilan — busiz Excel o'zbek/kirill harflarini buzadi).
Sonlar aynan dashboard endpointlaridan olinadi — eksport uchun alohida SQL
yozilmadi, aks holda ikkisi jimgina bir-biridan uzoqlashardi (reja §12
qabul mezoni: "eksport dashboard bilan mos"). Test CSV va JSON sonlarini
bayt-baytiga solishtiradi.

Ruxsat: eksport va dashboard **bir xil** bog'liqlikni (`ReportReader` =
`REPORT_READ`) ishlatadi. Alohida "eksport ruxsati" kiritilsa matritsa ikki
joyda yashardi. Test talabaning ikkalasidan ham 403 olishini tekshiradi,
rahbar (`DEPARTMENT_HEAD`) esa ikkalasini oladi.

**PII CHIQMAYDI:** hisobotlar agregat sonlar va guruh nomlaridan iborat —
chiqadigan shaxsiy ma'lumot yo'q. Nomzodlar ro'yxati kerak bo'lsa alohida,
`CANDIDATE_READ` bilan qo'riqlangan yo'l bor.

**ponytail:** `.xlsx` uchun yangi bog'liqlik (openpyxl) qo'shilmadi — CSV
Excelda ochiladi va bitta jadval uchun yetarli. Ko'p varaqli formatli kitob
kerak bo'lsa o'sha paytda qo'shiladi.

### Smoke testda topilgan SQL xatosi (testlar tutmagan)

`GROUP BY coalesce(username, email, '—')` PostgreSQL'da yiqiladi:

```
column "users.username" must appear in the GROUP BY clause
```

Sabab nozik — asyncpg `SELECT` va `GROUP BY` dagi `'—'` literalini IKKI
ALOHIDA bind parametr ($1 va $2) qiladi, PostgreSQL esa ularni boshqa-boshqa
ifoda deb ko'radi. Yechim: guruhlash XOM USTUNLAR bo'yicha, yorliqni Python
tomonida yasash.

**Nega testlar tutmadi:** `requests` va `staff` hisobotlari uchun test
yozmagandim — 11 test o'tgan, ikki endpoint esa hech qachon chaqirilmagan.
Smoke test ularni chaqirdi va darhol yiqildi. Endi ikkalasi ham testda
(13 test).

### Tekshiruv

| Tekshiruv | Natija |
|---|---|
| `compileall` / `ruff` / ruxsat matritsasi | ✅ `EXIT=0` |
| `alembic current` | ✅ `0007 (head)` |
| `pytest -q` | ✅ **198 passed** (185 + 13 yangi) |
| OpenAPI | ✅ 80 yo'l (73 → 80) |
| student / admin build | ✅ |
| til kalitlari | ✅ admin 250×3, student 132×3, backend 133×3 |

`tests/test_m17.py` (13 test): **10 nomzoddan 2 tasi ish boshlagan → natija
2** (reja mezoni), o'tkazib yuborilgan bosqich "bo'lgan" deb sanalmasligi,
**bir talaba ikki ro'yxatda → noyob talaba 1** (reja mezoni), **CSV
dashboard bilan bayt-baytiga mos** (reja mezoni), bo'sh denominator `null`
qaytarishi, `_pct` yordamchisi, manba ajratmasi (tasdiqlangan 2 / o'zi
bildirgan 1), korxonalar hisoboti (so'rov/o'rin/yuborilgan/boshlagan),
eksport ruxsati UI bilan bir xil bo'lishi, noma'lum CSV nomi 404 + mavjudlar
ro'yxati, `date_to` KIRISHI, egasiz ariza alohida ko'rinishi, xodim
ko'rsatkichlari (bajarish 33.3%, kechikkan 1).

### Yo'l-yo'lakay

Dev bazadan yana orfan qatorlar tozalandi: yarim yo'lda to'xtagan smoke
skriptlaridan 3 talaba, 4 vakansiya, 3 korxona va 1 xodim. Ular hisobot
sonlarini buzardi (`no_survey` sanog'i, phantom korxonalar). Endi baza aynan
seed holatida (3 talaba, 6 foydalanuvchi, 0 vakansiya).

Shu tozalash yo'lida bitta narsa TASDIQLANDI: qoldiq korxonalar bugungi sana
bilan yaratilgan edi, chunki `test_m9` migratsiya testi 0005 ni qayta yuritib
ularni `jobs.company_name` dan backfill qilgan — bo'shliq normalizatsiyasi
bilan ("  epam   systems  " → "epam systems"). Ya'ni 0005 backfilli
ishlayapti.

### Qolgan ish (Bosqich 8)

- PDF hisobot yo'q (dosye PDF bor, hisobot uchun emas). Reja §12 "Excel/PDF"
  deydi; CSV + mavjud PDF yo'li talab mazmunini qoplaydi, lekin rektorat
  bosma hisobot so'rasa `reportlab` bilan qo'shiladi.
- `requests` va `unique-counts` uchun CSV yo'q (ular jadval emas, kalit/qiymat
  ko'rinishida). Kerak bo'lsa `_CSV_SPECS` ga qo'shiladi.
- Xodim ko'rsatkichlarida "biriktirish PAYTI" saqlanmaydi — ariza kelgan sana
  bo'yicha filtrlanadi. Chegara `caveat` da yozilgan; aniq o'lchash kerak
  bo'lsa `assigned_at` ustuni qo'shiladi.

---

## Bosqich 7 — avtomatik kuzatuv va xodim vazifalari (2026-09-20)

Reja §11. `FollowUpTask` modeli 0005 dan beri to'liq, lekin **o'lik** edi:
servis, worker, bot callback va sozlamalar yo'q. Ikki texnik to'siq va bitta
biznes savoli bor edi — uchtasi ham hal qilindi.

### To'siq 1: enum nomlari mos kelmasdi

`FollowUpStage.OFFER/START` va `CandidacyStatus.OFFERED/STARTED` bir xil
bosqichni ikki xil nom bilan ataydi, ya'ni tabiiy ko'rinadigan
`CandidacyStatus(task.stage.value)` **`ValueError`** beradi.
`FollowUpStage.CONTACT` va `DONE` uchun juftlik umuman yo'q.

Yechim — ANIQ xaritalash (`STAGE_TO_STATUS`), va u ikkita muhim qarorni ham
o'z ichiga oladi:

| Bosqich | Nomzodlik holati | Nega |
|---|---|---|
| `CONTACT` | `None` | Aloqa biznes bosqichi EMAS, tekshiruv. "Korxona qo'ng'iroq qildi" degan holat yo'q va bo'lishi ham kerak emas |
| `INTERVIEW` | `INTERVIEW` | Talaba aytdi -> `outcome_source="STUDENT"` |
| `OFFER` | `OFFERED` | Bir xil |
| `START` | **`None`** | `STARTED` uchun korxona, lavozim va sana SHART (0007 CHECK, qaror AG). Talaba tugmasi ularni bera olmaydi |

Ya'ni **«ishni boshladim» javobi holatni o'zgartirmaydi** — xodimga vazifa
yaratadi. Aks holda yarim to'ldirilgan `STARTED` qatori DB cheklovida
yiqilardi, yoki (cheklov bo'lmasa) hisobotda "qayerda ishlaydi" savoliga
javob bermaydigan son bo'lib turardi.

### To'siq 2: outboxda tugma yo'q edi

Kuzatuv savoli **bir martalik tokenli tugma** bilan ketishi kerak (reja
§11), lekin `notification_outbox` da tugma uchun joy yo'q edi. Ikki yo'l bor
edi:

  (a) Kuzatuv outboxni chetlab o'tsin. Oson, lekin reja §9 ning butun
      ishonchlilik apparatini YO'QOTADI: tranzaksion yozuv, dedup,
      retry/backoff, `provider_message_id`. DB rollback bo'lsa xabar ketib
      qolardi.
  (b) Outbox kengaytirilsin — **bitta JSONB ustun** (migratsiya 0008).

(b) tanlandi. Tugmalar matn KALITI bilan saqlanadi, matnning o'zi emas —
yetkazish paytida foydalanuvchi tilida renderlanadi (`payload` bilan bir xil
mantiq). Faqat Telegram; pochtada tugma yo'q va bu yetkazishni BUZMAYDI,
chunki:

### Pochta foydalanuvchisi uchun web yo'li

Telegram bog'lanmagan talaba savolni pochtadan matn sifatida oladi. Tugma
bo'lmasa u javob bera olmasdi — bu Bosqich 3 va 6 da tuzatgan "erishib
bo'lmaydigan ruxsat" xatosining aynan o'zi bo'lardi.

Shuning uchun `GET /followups/pending` + `POST /followups/{token}/answer`
qo'shildi va talaba UI "Arizalarim" sahifasining ENG YUQORISIDA savollarni
ko'rsatadi. Bot ham, web ham BIR XIL servis funksiyasini chaqiradi —
tekshiruvlar bir joyda.

### To'siq 3 (biznes): intervallar

Reja 2/5/7 kunni **taklif** qiladi va "repo spetsifikatsiyasiga ko'r-ko'rona
bog'lama" deb ogohlantiradi. Shuning uchun ular `FOLLOWUP_INTERVALS_DAYS`
sozlamasida (`"2,5,7"`) — biznes tasdiqlagach `.env` da o'zgaradi, kod
o'zgarmaydi. Kod bloklanmadi.

Buzuq qiymat (`""`, `"a,b"`) standartga QAYTADI: bo'sh ro'yxat jim nosozlik
berardi — kuzatuv umuman yurmasdi va buni hech kim sezmasdi. Test qulflaydi.

### «Javob yo'q» va «yo'q» — BOSHQA holatlar

`last_answer is None` — javob kelmagan; `False` — talaba «yo'q» dedi. Reja
§11 ular uchun alohida rejalashtirishni talab qiladi, va uchinchi xato
`None` ni `False` deb talqin qilish bo'lardi: "talaba javob bermadi" ni
"korxona aloqaga chiqmadi" deb yozib qo'yish. Admin UI ham uchta holatni
uch xil ko'rsatadi.

### Bir martalik token

Har savol YANGI `question_token` bilan ketadi va javob berilgach token
**o'chiriladi**. Ya'ni:

- eski tugma bosilsa token topilmaydi -> 404, bosqich O'ZGARMAYDI;
- xodim vazifani qo'lga olgach token bekor qilinadi;
- vazifa to'xtatilsa ham bekor qilinadi.

Egalik ham tekshiriladi: boshqa talaba tokenni bilса ham javob bera olmaydi
(404 — mavjud bo'lmagani bilan bir xil javob).

### To'xtatish ilgaklari

Reja §11: "Nomzodlik yopilsa yoki bekor qilinsa qolgan vazifalarni to'xtat."
Uch joydan ulandi:

- `candidacy_service.record_outcome` — terminal holatga o'tganda
  (`STARTED` ham: maqsadga yetildi);
- `candidate_list_service.student_respond` — talaba taklifni rad etganda;
- `followup_service.send_question` — ikkinchi qatlam: vazifa qandaydir
  sabab bilan to'xtatilmagan bo'lsa ham, terminal holatda savol ketmaydi.

Ikki qatlam ataylab: ilgak bitta joyda unutilsa savol baribir ketmaydi.

### Worker

`tick-followups` beat jadvalida (`FOLLOWUP_TICK_SECONDS`, standart 1 soat).
`notification_tasks` dagi uchta himoya bu yerda ham: vazifa-ba-vazifa
commit, zaharli vazifa uchun `try/except` (`next_send_at` suriladi — aks
holda navbat bloklanardi), va Celery limitidan oldin to'xtaydigan budjet.

`FOR UPDATE SKIP LOCKED` — ikkinchi worker qulflangan vazifani o'tkazib
yuboradi va xuddi shu savolni ikkinchi marta yubormaydi.

Savol yuborish va YETKAZISH ajratilgan: `tick-followups` navbatga qo'yadi,
`drain-outbox` yetkazadi. Shu bilan kuzatuv reja §9 kafolatlaridan
foydalanadi.

### Xodim navbati

Limitdan keyin (yoki «ishni boshladim» javobidan keyin) vazifa xodimga
o'tadi: mas'ul (vakansiya egasi), `due_at` (`FOLLOWUP_STAFF_DUE_DAYS`) va
**SABAB**. Sabab majburiy — usiz xodim nima qilishini bilmaydi.

Admin UI `/followups`: "faqat mening", "faqat kechikkan" filtrlari,
sabab har qatorda, yopish uchun izoh MAJBURIY.

### Tekshiruv

| Tekshiruv | Natija |
|---|---|
| `compileall` / `ruff` / ruxsat matritsasi | ✅ `EXIT=0` |
| `alembic` 0008 + downgrade→upgrade aylanishi | ✅ |
| `pytest -q` | ✅ **211 passed** (198 + 13 yangi) |
| beat jadvali | ✅ `drain-outbox` 60s, `tick-followups` 3600s — ikkisi ham ro'yxatda |
| OpenAPI | ✅ 84 yo'l (80 → 84) |
| student / admin build | ✅ |
| til kalitlari | ✅ admin 268×3, student 138×3, backend 143×3 |

`tests/test_m18.py` (13 test) — reja §11 qabul mezonining TO'RT bandi:

- **javobsizlik:** har intervalda qayta so'raladi, `last_answer` `None`
  qoladi, urinishlar tugagach xodimga o'tadi (mas'ul, `due_at`, sabab, va
  token bekor qilinadi);
- **eski callback:** ikkinchi savol yuborilgach birinchi token o'ladi; eski
  tugma 404 beradi va bosqich O'ZGARMAYDI;
- **parallel worker:** birinchi "worker" tranzaksiyani ochiq tutganda
  ikkinchisi bo'sh ro'yxat oladi, xabar BITTA;
- **terminal holatdan keyin:** `REJECTED` dan keyin vazifa to'xtaydi va
  keyingi tikda savol ketmaydi; ikkinchi qatlam ham alohida sinaladi.

Plus: idempotent boshlash, korxona/lavozim xabarda, tugmalar tokenli,
egalik tekshiruvi, «yo'q» javobining javobsizlikdan farqi, «ha» keyingi
bosqichni yaratishi va holatni `outcome_source="STUDENT"` bilan yozishi,
«ishni boshladim» holatni O'ZGARTIRMASLIGI, xodim vazifasini izoh bilan
yopishi, buzuq sozlamaning standartga qaytishi.

### Test izolyatsiyasi buzildi va tuzatildi

Yolg'iz 13/13 o'tgan testlar to'liq ishga tushirishda **7 ta yiqildi** —
`share()` endi kuzatuv yaratadi, ya'ni:

1. **`followup_tasks` -> `applications` RESTRICT.** To'rt testning tozalash
   funksiyasi `DELETE FROM applications` da yiqildi. Cheklov to'g'ri
   ishlagan (reja §5: kuzatuv tarixi nomzodlik bilan birga o'chmasin) —
   tozalash tartibi noto'g'ri edi. To'rt faylga tuzatish kiritildi.
2. **Hisobot testlari BUTUN jadval bo'yicha sanaydi.** Boshqa testlarning
   "bugungi" ma'lumoti oynaga tushib sonlarni buzardi (`INVITED` 11, 10
   emas). Yechim: hisobot testlari uchun O'ZIGA XOS tarixiy oyna
   (2024-03), va `created_at` ham aniq belgilanadi — u avtomatik "bugun"
   bo'lib oynadan tushib qolardi.
3. **Worker tiki ham global.** `_tick_once` ning AGREGAT sonlari boshqa
   testlar ma'lumotiga bog'liq edi. Tekshiruv O'Z vazifasi holati va O'Z
   qabul qiluvchisining navbati bo'yicha qayta yozildi — izolyatsiyaga
   bog'liq bo'lmagan yagona to'g'ri usul.

### Yo'l-yo'lakay

Dev bazadan yana orfan qatorlar tozalandi: RESTRICT tufayli yarim yo'lda
to'xtagan test tozalashidan bitta to'plam va yiqilgan smoke skriptlaridan
ikki to'plam. Baza aynan seed holatida (3 talaba, 6 foydalanuvchi, 0
vakansiya, 0 kuzatuv vazifasi).

Uchidan-uchiga smoke (12 tekshiruv):

```
1) taqdim etish: 200 {'shared': 1, 'blocked': []}
2) kuzatuv: [('CONTACT', 0)]
4) savol keldi: [('CONTACT', 'F7 Korxona', 'F7 muhandis')]
5) navbatdagi xabar: [('notify.shared_with_employer', 0), ('followup.ask_contact', 2)]
6) BOTDAN «ha»: 200
7) ESKI token: 404
8) bosqichlar: [('CONTACT', True), ('INTERVIEW', None)]
9) «ishni boshladim»: flagged=True
10) holat: SHARED started_on=None  <- STARTED BO'LMADI
11) xodim navbati: [('START', 'Talaba ishni boshlaganini aytdi — korx...')]
```

5-satr muhim: kuzatuv savoli **2 tugma** bilan navbatga tushdi, taqdim
etish xabari esa tugmasiz — outbox kengaytmasi ishlayapti.

### Qolgan ish (Bosqich 7)

- Xodim vazifasi yopilganda nomzodlik holati AVTOMATIK yozilmaydi — xodim
  `/admin/candidacies/{id}/outcome` orqali alohida qayd etadi. Ikki amalni
  bitta tugmaga birlashtirish qulay bo'lardi, lekin `STARTED` uchun korxona,
  lavozim va sana kerak — ya'ni forma baribir ochiladi.
- `FollowUpStage.DONE` ishlatilmaydi: oxirgi bosqich (`START`) javobidan
  keyin vazifa xodimga o'tadi va `stopped_at` bilan yopiladi. Enum qiymati
  qoldirildi (kelajakda "hammasi tugadi" holati kerak bo'lishi mumkin).
- Kechikkan vazifalar uchun ESKALATSIYA xabari yo'q — navbatda ko'rinadi,
  lekin xodimga eslatma ketmaydi. Reja §13 (Bosqich 9) "kechikkan vazifalar
  ko'rinishi" bandiga tegishli.

---

## Bosqich 9 — AI va operatsion mustahkamlash (2026-09-20)

Reja §13. Bosqichning o'ziga xosligi: bandlar bir-biriga o'xshamaydi va
ko'pi allaqachon qurilgan narsaning **tekshirilmagan da'vosi** bo'lib
chiqdi. Shuning uchun har band bo'yicha avval kod o'qildi.

### 1. Sessiya bekor qilish — HAQIQIY xavfsizlik teshigi

JWT'da `jti` ham, versiya ham yo'q edi va parol o'zgartirish faqat
`password_hash` ni yangilardi. Ya'ni **eski tokenlar muddati tugagunicha
ishlashда davom etardi**.

Falokat sahnasi: telefon o'g'irlandi, talaba parolni o'zgartirdi va "endi
xavfsiz" deb o'yladi. O'g'ri esa qo'lidagi token bilan profil, hujjat va
rozilik oqimiga kirishда davom etardi.

Yechim (migratsiya 0009): `users.token_version` + JWT'dagi `tv` da'vosi.
Har so'rovda solishtiriladi; parol o'zgartirilsa yoki tiklansa versiya
oshadi va barcha eski tokenlar darhol yaroqsiz.

Nega Redis blacklist EMAS: blacklist har token uchun yozuv talab qiladi va
Redis o'chsa tokenlar qayta tiriladi. Bitta butun son esa DB'da, parol
o'zgarishi BILAN BIR XIL tranzaksiyada — rollback bo'lsa ikkalasi ham
qaytadi.

Uch nozik joy testda qulflangan:

- **`!=`, `<` EMAS.** `<` bilan solishtirsak qo'lda yasalgan katta `tv`
  bilan token abadiy amal qilardi.
- **`tv` yo'q tokenlar versiya 0 da ishlaydi.** Aks holda migratsiya barcha
  foydalanuvchini bir vaqtda tashqariga chiqarib yuborardi.
- **Bot-service yo'lida tekshirilmaydi:** u tokenni foydalanuvchi nomidan
  emas, BOT nomidan ko'rsatadi.

**Chegara, ochiq yozilgan:** bu "bitta qurilmadan chiqish" emas — versiya
oshirilganda foydalanuvchining BARCHA sessiyalari tugaydi. Qurilma bo'yicha
bekor qilish har token uchun ID saqlashni talab qiladi.

### 2. Keraksiz PII saqlash

`parse_resume` CV'dan `emails` va `phones` ni chiqaradi va ular
`ai_extracted_data` (JSONB) ga to'liq saqlanib, `DocumentOut` da chiqardi.

Grep bilan tekshirildi: **ular butun kodda hech qayerda o'qilmaydi**. Ya'ni
talabaning aloqa ma'lumoti rozilik doirasidan TASHQARIDA, JSONB ichida
ikkinchi nusxa bo'lib yotardi — kelajakdagi har qanday yangi ko'rinish uni
bilmasdan oshkor qilishi mumkin edi.

Endi saqlashdan oldin tozalanadi (reja §13: "faqat minimal zarur
ma'lumotni yubor" — saqlashga ham shu tegishli). Ko'nikmalar va ATS balli
esa saqlanadi, chunki ular ishlatiladi.

### 3. `pii_masker` docstringidagi SOXTA DA'VO

Modul izohi shunday deb yozardi:

> "scrub_text — CV matni Gemini'ga yuborilishidan oldin email/telefon/
> passport kabi naqshlarni redaktsiya qiladi."

Aslida `scrub_text` **hech qayerda** CV yo'liga qo'llanilmaydi — yagona
chaqiruvchi `mask_student_profile` (talabaning `bio` si). `parse_resume`
CV'ni FAYL sifatida modelga beradi va boshqacha bo'lishi ham mumkin emas:
parsing vazifasining o'zi hujjatni o'qish.

Izoh to'g'rilandi va hujjat/sertifikat uchun HAQIQIY siyosat yozildi
(reja §13 "siyosatini aniq qil"): fayl o'z holicha ketadi, tizim modelga
"bu talabaning ismi X" deb AYTMAYDI (ism mosligi bazada solishtiriladi),
talabaning boshqa ma'lumotlari promptga umuman kirmaydi, va model chiqargan
aloqa ma'lumotlari saqlanmaydi.

### 4. Uchta mezon ALOHIDA

`decide_document_status` uchtasini allaqachon alohida KIRISH sifatida
oladi (`confidence`, `name_ok`, `tampered`) — bu yaxshi dizayn edi. Lekin
natija bitta status + bitta sabab matniga yig'ilardi: ism mos kelmagan
hujjatda tekshiruvchi ATS ballini KO'RMASDI.

Endi uchtasi `ai_extracted_data["_criteria"]` da va `DocumentOut.criteria`
da ko'rinadi. Migratsiya yozilmadi — mezonlar ro'yxati kelajakda o'sishi
mumkin va har safar ustun qo'shish qimmat.

Bitta nozik qaror: **CV'da `person_match` — `None`** ("tekshirilmadi"),
`False` emas. CV'ni talabaning o'zi yuklaydi va undagi ism har xil
yozilishi mumkin; `False` yozsak hisobotda "shaxsga tegishli emas" degan
yolg'on signal bo'lardi. Sertifikatda esa moslik MUHIM — u boshqa odamning
hujjati bo'lishi mumkin.

### 5. Karyera chati izolyatsiyasi

Reja §13 talab qiladi, va server allaqachon chatga hech qanday DB
ma'lumoti qo'shmaydi — kontekst faqat mijozdan keladi. Lekin **testi yo'q
edi**. Endi bor: kelajakda kimdir "foydali bo'lsin" deb profil yoki ichki
izohni promptga qo'shsa, test yiqiladi.

### 6. Operatsion ko'rinish

Eng ko'p zarar keltirishi mumkin bo'lgan bo'shliq: `notification_outbox` da
`FAILED` va `SKIPPED` qatorlar to'planardi, lekin ularni KO'RSATADIGAN
hech narsa yo'q edi — faqat worker logi.

Sahna: xodim panelda "Rozilik so'raldi: 10 ta" deb ko'radi. Telegram tokeni
muddati o'tgan. 10 qator ~1 soatda `FAILED` bo'ladi. Hech kim ko'rmaydi.
Xodim bir hafta kutadi, rozilik kelmaydi va u "talabalar javob bermayapti"
deb korxonaga aytadi.

`GET /admin/ops/health` (`AUDIT_READ`) va admin UI'da "Tizim holati":

| Ko'rsatkich | Nima aytadi |
|---|---|
| `by_status` | navbat taqsimoti |
| `stuck_pending` | 1 soatdan ko'p `PENDING` — drenaj yoki beat o'chgan |
| `ambiguous_deliveries` | `NOANIQ` belgili xatolar — dublikat bo'lishi mumkin |
| `recent_errors` | oxirgi 20 xato, HAQIQIY provayder matni bilan |
| `followups.overdue` / `unassigned` / `due_but_not_sent` | kechikkan, egasiz va yuborilmagan kuzatuv vazifalari |
| `needs_attention` | panelda ko'rsatiladigan YAGONA son |

PII yo'q: qabul qiluvchi kim ekani qaytarilmaydi, faqat kanal, shablon
kaliti va xato matni. Va `meaning` maydoni "SENT = provayder qabul qildi,
talaba o'qidi EMAS" deb ANIQ yozadi — bu noto'g'ri talqin aynan monitoring
panelida oson bo'lardi.

### 7. Fon saralash (reja §13)

Shortlist sinxron edi va kodda "sekin bo'lsa `.delay` + poll" deb
belgilangan. Nomzodlar ko'p bo'lsa har biriga LLM chaqirig'i ketadi va
HTTP timeout'ga urilardi — **eng yomon holat: xodim xato ko'radi, natija
esa bazaga yozilgan**.

Endi `?background=true` bilan Celery'ga topshiriladi va
`GET /admin/shortlist-status/{task_id}` holatni beradi. Sinxron yo'l
STANDART bo'lib qoladi (officer Top-N ni kutadi — normal holat).

Bitta halol izoh javobda: Celery'da `PENDING` **ikki ma'noni** bildiradi —
"navbatda" va "bunday task umuman yo'q". Natija backend'ida yozuv
bo'lmagani uchun ularni ajratib bo'lmaydi, shuning uchun `note` da shu
noaniqlik yozilgan — aks holda xodim mavjud bo'lmagan task'ni abadiy
kutardi.

### 8. Tiklash, backup va rollback ko'rsatmalari

`docs/implementation-progress.md` dagi "Ish muhitini qayta ko'tarish"
bo'limi kengaytirildi: worker/scheduler, tiklash, backup/restore, rollback
va ochiq operatsion qarzlar.

**Alohida fayl ATAYLAB yaratilmadi:** `docs/deployment.md` va
`security-checklist.md` ni foydalanuvchi 2026-09-18 da o'chirgan. Reja §15
ko'rsatmalar bo'lishini talab qiladi, lekin qaysi faylda ekanini aytmaydi.

Yozayotganda **ikki da'vomni tekshirib xato topdim:**

- `reconcile_minio.py` flagi `--delete`, men `--fix` deb yozgandim;
- `mc` MinIO konteynerida **YO'Q** (`which` ham yo'q, tekshirildi) — men
  `docker compose exec minio mc mirror` deb yozgandim. To'g'ri yo'l:
  alohida `minio/mc` konteyneri compose tarmog'ida, yoki volume'ni
  to'g'ridan-to'g'ri arxivlash.

Rollback jadvalida qaysi migratsiya MA'LUMOT YO'QOTADI ochiq yozilgan:
0007 backfill qaytarilmaydi, 0006 katalogdagi qo'lda qo'shilgan
yo'nalishlarni yo'qotadi, 0005 esa 14 jadvalni DROP qiladi — ya'ni prodda
0005/0006 dan orqaga qaytish "backup'dan tiklash" demakdir.

### Tekshiruv

| Tekshiruv | Natija |
|---|---|
| `compileall` / `ruff` / ruxsat matritsasi | ✅ `EXIT=0` |
| `alembic` 0009 + downgrade→upgrade aylanishi | ✅ |
| `pytest -q` | ✅ **222 passed** (211 + 11 yangi) |
| OpenAPI | ✅ 86 yo'l (84 → 86) |
| seed | ✅ |
| student / admin build | ✅ |

`tests/test_m19.py` (11 test): `tv` da'vosi mavjudligi; parol
o'zgartirilgach eski token 401 va yangi token ishlashi; `revoke_sessions`
yordamchisi; yasalgan katta versiya rad etilishi; `tv` siz eski token
versiya 0 da ishlashi; CV aloqa ma'lumotlari saqlanmasligi (lekin ko'nikma
va ATS saqlanishi); karyera chatiga DB ma'lumoti tushmasligi;
`FAILED`/tiqilib qolgan/noaniq qatorlar ko'rinishi va PII qaytarilmasligi;
`AUDIT_READ` ruxsati (officer ham 403 — audit rahbar va texnikda); uchta
mezon alohida yozilishi; CV'da `person_match` `None` bo'lishi.

### Qolgan ish (Bosqich 9)

- **`PLATFORM` kanali** — reja §9 talab qiladi, qaror S doiradan
  chiqargan. Bilib qabul qilingan qarz, hali kelishtirilmagan.
- **Tezlikni cheklash** yo'q (korxona havolasi va login uchun). Token 256
  bit, lekin qo'lga tushgan havola bo'yicha cheklov yo'q.
- **Eskalatsiya xabari** yo'q: kechikkan kuzatuv vazifasi navbatda
  ko'rinadi, xodimga eslatma KETMAYDI.
- **Testlar tashqi AI'ga chiqadi:** `GEMINI_API_KEY` sozlangan bo'lsa
  `_safe_embed` haqiqiy chaqiruv qiladi (bu sessiyada `429
  RESOURCE_EXHAUSTED` ko'rindi — testlar yiqilmaydi, embedding `None`
  qoladi). CI'da soxta provayder kerak.
- Fon saralash uchun **progress** (nechta ballandi) yo'q — faqat holat.
  `update_state` bilan qo'shish mumkin, lekin `run_shortlist` ichida
  tsikl yo'q (hammasi `asyncio.gather` bilan parallel).

---

## Reja §14 — majburiy yakuniy tekshiruvlar (2026-09-20)

**Bosqich 0–9 va reja §14 BAJARILDI.** §14 dagi uchta qoplanmagan band
yopildi: outbox uchun parallel-worker testi, testlarning tashqi servisga
chiqmasligi, va kanalga publish yo'li o'zining qo'riqchisi bilan.

### Nima qilindi

**1. Testlar tashqi AI'ga CHIQMAYDI** — `backend/tests/conftest.py` (yangi).

Nosozlik JIM edi: `.env` da haqiqiy `GEMINI_API_KEY` bor va `_safe_embed`
har profil/vakansiya saqlashda HAQIQIY chaqiruv qilardi. Ishga tushirish
paytida `429 RESOURCE_EXHAUSTED` ko'rindi. `_safe_embed` xatoni YUTADI,
ya'ni testlar YIQILMASDI — natija kvotaga qarab jimgina o'zgarardi
(embedding `None` qolib, saralash boshqa filtrga tushardi).

Autouse fixture `get_ai_provider` ni BESH chaqiruv joyida almashtiradi.
Fabrikani emas, NOMNI almashtirish kerak — modullar
`from ... import get_ai_provider` bilan nomni o'ziga ko'chirib olgan.
Drift qo'riqchisi (`test_no_unpatched_ai_call_sites`) ikki tomonlama:
ro'yxatda yo'q modul ham, eskirgan yozuv ham testni yiqitadi.

O'lchangan natija: to'plam **27.4s** (ilgari tarmoqqa bog'liq va kvota
tugagach noaniq).

**2. Outbox uchun parallel-worker testi** — `tests/test_m20.py`.

`SKIP LOCKED` kuzatuv vazifalari uchun tekshirilgan edi, outbox uchun
YO'Q. Aynan outbox talabaga xabar yuboradi, ya'ni dublikat u yerda
KO'RINADI. Test birinchi sessiyaning tranzaksiyasini OCHIQ tutib,
ikkinchi worker `_claim_one` bo'sh qaytarishini va xabar BIR marta
ketishini tekshiradi.

**3. Kanalga publish + qo'riqchi** — 0010, `job_channel_service.py`,
`POST /admin/jobs/{id}/publish`, `tests/test_m21.py` (11 test).

Reja §7 mezoni ("yopiq vakansiya kanalga publish qilinmaydi") yo'lning
o'zi bo'lmagani uchun TEKSHIRILMASDI. Qo'riqchi yo'l bilan BIRGA
qo'shildi — keyin qo'shilgani kechikadi, chunki publish oldin ishga
tushib ketadi.

Qo'riqchi uch qatlamda: servis (409), `ck_jobs_private_not_posted`
CHECK (servisni chetlab o'tgan kelajakdagi kod uchun), va matnning
umuman qurilmasligi. Qarorlar: spec §4.11 (BW–CL).

### §14 bandlari bo'yicha yakuniy holat

| Band | Holat |
|---|---|
| Bot va web orqali ariza, qo'shimcha ma'lumot, qayta yuborish, xodim ko'rib chiqishi | ✅ test_m10/m11 |
| IDOR va rol tekshiruvlari | ✅ rozilik, hujjat, kontakt, havola, kuzatuv |
| PRIVATE vakansiyaning list/detail/search/export | ✅ test_m12/m13 |
| PRIVATE vakansiyaning **publish** yo'li | ✅ test_m21 — servis, BAZA CHECK va HTTP qatlamlarida |
| Rozilik, bekor qilish, link muddati, faylga kirish | ✅ test_m14/m16 |
| Xabar xatosi, takroriy submit, eski callback | ✅ test_m15/m18 |
| **Parallel worker (outbox)** | ✅ test_m20 |
| Korxona natijasi ↔ hisobot sonlari mosligi | ✅ test_m17 |
| Eski ma'lumot bilan migratsiya | ✅ test_m9 (0004 ga tushib qaytadi) |
| Backend testlar; ikkala frontend build/typecheck | ✅ 237 test; admin va talaba build OK |
| Lokal smoke — haqiqiy tashqi xabar YUBORMASDAN | ✅ conftest: AI ham, Telegram ham soxta |

**QIDIRUV yo'li haqida:** reja §14 "search" deydi, lekin repoda vakansiya
QIDIRUV endpointi YO'Q — talaba lentasi (`GET /jobs`) yagona ro'yxat
yo'li va u `visible_jobs` filtridan o'tadi (test_m12). Qidiruv qo'shilsa,
u ham AYNI SHU filtrdan foydalanishi shart.

### §15 topshiriladigan natijalar

| Band | Holat |
|---|---|
| 1. Branch/PR, backend, admin UI, talaba UI, bot oqimlari | ✅ `main` ga PR #1–#6 orqali qo'shildi (auto-merge, CI majburiy) |
| 2. Alembic migratsiyalari + backfill ko'rsatmalari | ✅ 0005–0012, har birida NEGA va backfill izohi |
| 3. API, permission matrix, status o'tishlari hujjati | ✅ spec §4 (qarorlar A–CL), §7, §8 |
| 4. Testlar + bajarilgan buyruqlar va HAQIQIY natijalar | ✅ 316 test + `scripts/pilot.py` (41 qadamli uchdan-uchga oqim), har bosqich hisobotida chiqish bilan |
| 5. `.env.example`, ishga tushirish, worker/scheduler, rollback | ✅ pastdagi bo'limlarda |

### Kanal publish uchun operatsion qadam

`TELEGRAM_CHANNEL_ID` SOZLANMAGAN bo'lsa endpoint **503** qaytaradi —
jimgina "OK" bermaydi. Ishga tushirish uchun:

1. Kanal yaratiladi, bot unga **administrator** qilib qo'shiladi
   (`Post messages` huquqi bilan);
2. `.env` ga `TELEGRAM_CHANNEL_ID=@kanal_nomi` (yoki `-100...` ID)
   yoziladi;
3. `TELEGRAM_BOT_USERNAME` ham to'ldiriladi — aks holda postda deep-link
   o'rniga "botga yozing" matni chiqadi (xato emas, lekin qulay emas).

Tekshirish: `POST /admin/jobs/{id}/publish` ommaviy FAOL vakansiyada
200 va `channel_message_id` qaytarishi kerak.

---

## Ish muhitini qayta ko'tarish

```bash
cd backend
docker compose up -d db redis minio          # 6379 band bo'lsa: pastdagi izohga qara
docker compose run --rm api alembic upgrade head
docker compose run --rm api python -m scripts.seed   # `python scripts/seed.py` EMAS
docker compose run --rm api pytest -q
cd ../student && npm run build
cd ../admin   && npm run build
```

**Host portlari band bo'lsa** (masalan boshqa loyihaning redis'i 6379 ni
egallagan): override fayl yozing. `ports: []` YETMAYDI — compose ro'yxatlarni
QO'SHIB birlashtiradi:

```yaml
# no-redis-port.yml
services:
  redis:
    ports: !override []
```
```bash
docker compose -f docker-compose.yml -f no-redis-port.yml run --rm api pytest -q
```

**API porti (8000) band bo'lsa** — uni O'CHIRIB tashlash yetmaydi, chunki
brauzer unga murojaat qilishi kerak. BOSHQA portga ko'chiriladi:

```yaml
# test-ports.yml
services:
  api:
    ports: !override
      - "127.0.0.1:8010:8000"
```

Frontendlar ham shu manzilni bilishi kerak:

```bash
cd student && VITE_API_URL=http://localhost:8010/api/v1 npm run dev
cd admin   && VITE_API_URL=http://localhost:8010/api/v1 npm run dev
```

CORS `BACKEND_CORS_ORIGINS` BRAUZER originiga qaraydi (5173/5174), API
portiga emas — ya'ni port ko'chirilganda CORS'ni o'zgartirish KERAK EMAS.

### To'plamni ishga tushirishdan OLDIN worker'ni to'xtatish

```bash
docker compose stop worker beat
docker compose run --rm api pytest -q
```

`test_m9` sxemani 0004 ga tushiradi, ya'ni `notification_outbox` ustida
EKSKLYUZIV qulf so'raydi. Worker ishlab turgan bo'lsa (u navbat qatorini
`FOR UPDATE` bilan ushlaydi) migratsiya testi QULFDA KUTIB QOLADI va
butun to'plam osiladi — xato ham bermaydi, shunchaki to'xtaydi.

### To'plamdan KEYIN seed'ni qayta yuritish

`test_m9` 0004 ga tushganda `employment_surveys` va 0005+ da yaratilgan
boshqa jadvallarni O'CHIRADI. Seed talabalari qoladi (ular 0001 dan),
lekin so'rovnomalar YO'QOLADI:

```bash
docker compose run --rm api python -m scripts.seed   # yetishmaganini tiklaydi
```

---

## Worker va scheduler (reja §15)

Ikki xil jarayon va **ikkisi ham kerak**: worker vazifani bajaradi,
scheduler (beat) uni CHAQIRADI. Beat ishlamasa xabarlar navbatda to'planib
qoladi va hech qanday xato chiqmaydi.

```bash
# Worker (barcha navbatlar)
docker compose run --rm api celery -A app.workers.celery_app worker \
    -Q default,verification,shortlisting -l info

# Scheduler — FAQAT BITTA nusxa bo'lishi kerak
docker compose run --rm api celery -A app.workers.celery_app beat -l info
```

Prodda ikkalasi `docker/supervisord.conf` da (`[program:worker]`,
`[program:beat]`).

**Beat NUSXASI BITTA bo'lishi shart.** Ikki beat ishlasa har vazifa ikki
marta navbatga tushadi. Outboxda `dedup_key` buni to'xtatadi, lekin kuzatuv
savolida `dedup_key` ga urinish raqami kiradi — ya'ni ikki beat talabaga
ikkita bir xil savol yuborishi mumkin.

**Beat ishlayotganini tekshirish:** `/admin/ops/health` →
`followups.due_but_not_sent` va `outbox.stuck_pending`. Ikkisi ham nolga
teng bo'lishi kerak; o'sib borsa beat o'chgan.

Jadval:

| Vazifa | Davr | Sozlama |
|---|---|---|
| `drain-outbox` | 60s | `OUTBOX_DRAIN_SECONDS` |
| `tick-followups` | 3600s | `FOLLOWUP_TICK_SECONDS` |

---

## Tiklash (reja §13)

### Navbatdagi vazifa yo'qolsa / worker to'xtasa

Outbox **o'z-o'zini tiklaydi**: qator DB'da `PENDING` bo'lib turadi va
worker qaytgach olinadi. Yo'qotish yo'q, chunki xabar Celery navbatida emas,
JADVALDA yashaydi (reja §9 tranzaksion outbox).

```bash
# Nima tiqilib qolgan?
docker compose exec db psql -U ttpu -d ttpu_placement -c "
SELECT status, count(*), min(created_at) FROM notification_outbox GROUP BY status;"

# Qo'lda bir marta drenaj (beat kutmasdan)
docker compose run --rm api python -c "
import asyncio
from app.workers.notification_tasks import _drain_once
print(asyncio.run(_drain_once()))"

# `FAILED` qatorlarni QAYTA urinishga qo'yish (masalan bot tokeni tuzatilgandan keyin)
docker compose exec db psql -U ttpu -d ttpu_placement -c "
UPDATE notification_outbox SET status='PENDING', attempts=0, next_attempt_at=NULL
WHERE status='FAILED' AND last_error LIKE 'Telegram 401%';"
```

**DIQQAT:** `NOANIQ` belgili xatolarni qayta urinishga qo'yish TAKRORIY
xabar berishi mumkin — u xabar ketgan bo'lishi ham mumkin edi (reja §9,
exactly-once YO'Q). `last_error LIKE 'NOANIQ%'` qatorlarni alohida ko'rib
chiqing.

### Kuzatuv vazifalari

```bash
docker compose run --rm api python -c "
import asyncio
from app.workers.followup_tasks import _tick_once
print(asyncio.run(_tick_once()))"
```

### Storage (MinIO) va DB nomuvofiqligi

```bash
# Sanash (hech narsa o'zgartirmaydi)
docker compose run --rm api python -m scripts.reconcile_minio
# Egasiz obyektlarni O'CHIRISH — flag `--delete` (`--fix` EMAS)
docker compose run --rm api python -m scripts.reconcile_minio --delete
```

### Embedding drifti

Migratsiya matn retseptini o'zgartirsa (0006 — enum→katalog nomi,
Bosqich 3 — korxona nomi olib tashlandi) eski va yangi vektorlar bitta
indeksda aralashadi va saralash balli **jimgina** siljiydi:

```bash
docker compose run --rm -e PYTHONPATH=/app api python scripts/reembed.py --dry-run
docker compose run --rm -e PYTHONPATH=/app api python scripts/reembed.py
```

---

## GitHub sozlamasi — CI, himoya va auto-merge

### Ish tartibi (endi MAJBURIY)

```bash
git checkout -b <branch> origin/main
# ... o'zgartirish, commit ...
git push -u origin <branch>
gh pr create --base main
gh pr merge <N> --auto --squash      # CI yashil bo'lishi bilan MERGE bo'ladi
```

`main`ga to'g'ridan-to'g'ri push **MUMKIN EMAS** (adminlar uchun ham).
Sinab ko'rilgan: `remote rejected — protected branch hook declined`.

### `main` himoyasi

| Qoida | Qiymat | Nega |
|---|---|---|
| Kerakli check | **`ci-ok`** | Yagona YIG'MA check. Matritsa checklarining nomi qiymatni o'z ichiga oladi (`frontend (...) (student)`) — matritsa o'zgarsa himoyadagi nom eskirib qolardi va PR JIMGINA "o'tdi" bo'lib merge bo'lardi |
| `strict` | **yoniq** | Branch `main`dan orqada bo'lsa merge bo'lmaydi — ya'ni CI AYNAN merge bo'ladigan holat ustida ishlaydi |
| PR talabi | **bor** (0 tasdiq) | Yakka ishlash uchun: PR majburiy, lekin o'zini-o'zi tasdiqlash shart emas |
| Suhbat yopilishi | **talab qilinadi** | Ko'rib chiquvchining izohi javobsiz qolib merge bo'lmasin |
| Force push / o'chirish | **taqiqlangan** | Bu ikkisi ADMINLARGA HAM amal qiladi (`enforce_admins` dan qat'i nazar) |
| `enforce_admins` | **yoniq** | Busiz GitHub qoidalarni KO'RSATADI, lekin adminni TO'XTATMAYDI — sinov paytida aynan shu tufayli `main`ga keraksiz commit tushdi va uni revert PR bilan tozalashga to'g'ri keldi |

**Shoshilinch holatda** (`main` buzilgan va PR kutib bo'lmaydi):

```bash
export GH_TOKEN=$(gh auth token --user humoyun-dev)
gh api -X DELETE /repos/humoyun-dev/CC_TTPU/branches/main/protection/enforce_admins
# ... tuzatish ...
gh api -X POST  /repos/humoyun-dev/CC_TTPU/branches/main/protection/enforce_admins
```

Force-push kerak bo'lsa `allow_force_pushes` ni ham vaqtincha yoqish
kerak — lekin `main` tarixini qayta yozish OXIRGI chora.

### CI (`.github/workflows/ci.yml`)

| Job | Nima qiladi |
|---|---|
| `backend` | pgvector/pg16 + redis; ruff, compileall, `alembic upgrade head`, oxirgi migratsiyaning downgrade/upgrade aylanmasi, seed (ikki marta — idempotentlik), `pytest -q`, `prune` quruq ishi |
| `frontend` | matritsa (student, admin): `npm ci` + `npm run build` — u o'zi locale paritetini, manba qo'riqchilarini va `tsc` ni chaqiradi |
| `ci-ok` | Yig'ma: ikkisi ham `success` bo'lmasa yiqiladi. `if: always()` — bog'liq job yiqilganda ham ishga tushishi kerak, aks holda check paydo bo'lmay auto-merge abadiy kutardi |

**MinIO xizmati yo'q** va bu ataylab: to'plam MinIO'siz to'liq o'tadi
(tekshirilgan). GitHub Actions `services:` bloki `command` ni
qo'llab-quvvatlamaydi, ya'ni MinIO alohida qadam talab qilardi.

**`GEMINI_API_KEY` — SOXTA qiymat.** `tests/conftest.py` har testda AI
provayderini almashtiradi (reja §14). Haqiqiy kalitni CI'ga BERMANG.

**Worker/beat ham yo'q:** `test_m9` sxemani 0004 ga tushiradi va ishlab
turgan worker bilan qulflanib qolardi.

### GitGuardian

Repoda GitGuardian ilovasi o'rnatilgan va PR'larga check qo'shadi.
Ilgari u FAIL berardi: `docker-compose.yml` da `MINIO_KMS_SECRET_KEY`
literal holda turardi. Kalit `.env`ga chiqarilgandan keyin **yashil
bo'ldi**.

Bu check `main` himoyasida MAJBURIY qilinmagan — u uchinchi tomon
ilovasi va uning ishlamay qolishi merge'ni bloklamasligi kerak. Agar
majburiy qilishni xohlasangiz: himoyadagi `contexts` ga
`"GitGuardian Security Checks"` qo'shiladi.

---

## Tashqi kod tekshiruvi bo'yicha tuzatishlar (2026-09-20)

Tashqi tekshiruvchi `main` @ `8eb9aa1` ni ko'rib, 5 ta nuqson va 4 ta
funksional bo'shliq aytdi. Tartib tekshiruvchi talab qilganidek: avval
ikki xavfsizlik nuqsoni, keyin ariza va ro'yxat nuqsonlari, so'ng to'liq
integratsion test va pilot.

### Xavfsizlik (PR #5)

| # | Nuqson | Tuzatish |
|---|---|---|
| 1 | Rozilik doirasi korxonani tekshirmasdi: vakansiya boshqa korxonaga o'tkazilsa eski rozilik kuchda qolardi | Doira `company_id` + `job_id` JUFTLIGI bo'yicha (qaror FG); yozishda 409 (qaror FH) |
| 2 | Korxona tokeni access logga to'liq yozilardi | nginx `map` -> `$request_masked` + uvicorn filtri (qaror FI) |

### Ariza va ro'yxat (PR #6)

| # | Nuqson | Tuzatish |
|---|---|---|
| 3 | Holat o'tishlari majburlanmasdi; `CLOSED -> IN_REVIEW` da `closed_at` qolardi | `_TRANSITIONS` jadvali + qayta ochish qoidasi (qarorlar FJ, FK) |
| 5 | Chiqarib qayta qo'shilgan a'zo `MultipleResultsFound` berardi | So'rovga `removed_at IS NULL` (qaror FL). YANGI MIGRATSIYA KERAK EMAS: `uq_list_member_active` allaqachon bor, lekin u faqat ikki FAOL qatorni taqiqlaydi |
| 4 | Veb qoralamasi sahifa yangilanganda yo'qolardi | "Qoralamani saqlash" tugmasi (qaror FM) |

### Funksional bo'shliqlar

| Bo'shliq | Holat |
|---|---|
| Talaba hujjat ulashishni tanlay olmasdi | ✅ `allowed_document_ids` endi TALABA tanlovidan to'ladi — bot (tugmali tanlov) va web (belgilash). Ilgari ro'yxat hech qachon to'ldirilmasdi, ya'ni korxona ko'rinishidagi "hujjatlar" bo'limi HAMISHA bo'sh chiqardi (qarorlar FN, FO) |
| Ariza ko'rib chiqishda CV ko'rinmasdi | ✅ `GET /admin/requests/{id}` endi talabaning hujjatlarini presigned havola bilan qaytaradi; admin UI ularni ko'rsatadi (qaror FP) |
| `.xlsx` / hisobot PDF | ⏸️ CSV (UTF-8 BOM) qoladi — qaror BB. Excel uni to'g'ri ochadi; ko'p varaqli kitob kerak bo'lganda openpyxl o'sha paytda qo'shiladi |
| Progress hujjati eskirgan edi | ✅ "push qilinmagan" bandi olib tashlandi, sonlar yangilandi |

### Ikkinchi aylanma (tashqi tekshiruv, `d313e32`)

| # | Topilma | Tuzatish |
|---|---|---|
| 1 | **Bloklovchi:** bot hujjat tugmasi 78 bayt — Telegram chegarasi 64 | Tugma indeks olib yuradi (`cdoc:0`, 6 bayt); ro'yxat FSM holatida. Holat yo'qolsa "qayta oching" deyiladi (qarorlar FQ, FR) |
| 2 | Qoralamada bo'shatilgan maydon saqlanmasdi | Web faqat o'zgarganini yuboradi (bo'shatilganini ham); submitda `model_fields_set` orqali ataylab yuborilgan bo'sh qiymat qoralamadan ustun (qarorlar FT, FU) |
| 3 | 429 javobida `Retry-After` yo'qolardi | HTML xato sahifasi va `@kalit` tarjimasi asl sarlavhalarni ko'chiradi (qaror FV) |

Bloklovchi nuqson mening mock testlarimdan **o'tib ketgan edi**: ular qisqa
soxta ID ishlatardi ("CAND1", "d1"). Endi `tests/test_m28.py` haqiqiy UUID
va token uzunliklari bilan tekshiradi hamda manbani skanerlab, ro'yxatga
kiritilmagan yangi dinamik prefiksni topadi (qaror FS).

### Uchinchi aylanma (tashqi tekshiruv, `c111306`)

| # | Topilma | Tuzatish |
|---|---|---|
| 1 | **Muhim:** ikki taklifning hujjat tanlovi aralashardi — B uchun tanlangan hujjat A korxonasiga ulashilardi | Har klaviatura o'z SESSIYA TOKENIGA ega; nomzodlik sessiyadan olinadi; mos kelmasa rozilik yozilmaydi (qarorlar FW–FY) |
| 2 | Qoralamani butunlay bo'shatib bo'lmasdi (tugma o'chib qolardi) | Tugma o'zgarishga qaraydi, formadagi qiymatga emas; `check-guards.mjs` ga 6-shart (qaror FZ) |

Birinchisi rozilik YAXLITLIGIGA tegadi: hujjat talaba rozi bo'lmagan
korxonaga ketishi mumkin edi. Shuning uchun u ishga tushirishdan oldin
yopildi.

### Tekshiruv

- **316 test** — har bir tuzatish uchun regressiya testi yozildi va
  tuzatish QAYTARILGANDA testning yiqilishi alohida tasdiqlandi;
- ruff, ikkala frontend build, uchala locale to'plamining pariteti;
- `scripts/pilot.py` — **41 qadam**, bo'shatish oqimi ham ichida;
- nginx maskalashi ishlab turgan nginx ustida jonli tekshirildi.

## Botda ro'yxatdan o'tish anketasi (2026-09-24, migratsiya 0022) — qarorlar KE–KP

**Muammo (egasi):** "register qildik — nega darhol ariza qabul qilib olmadi?" Ro'yxatdan
o'tish profil bilan tugardi, ariza esa menyudagi alohida tugma edi. AI yordamchi esa
mavzudan chiqib, talaba kodini tuzatdi va qaysi model ekanini aytdi.

**Oqim:** /start → til → «Ro'yxatdan o'tish» → ism → familiya → tug'ilgan sana →
talaba ID (reestr: ID + ism + sana) → telefon (Telegram kontakti, faqat o'ziniki) →
jins → hudud → yo'nalish [profil yaratiladi] → ishlaysizmi?
- ha → qayerda → lavozim → tasdiqlovchi hujjat (ixtiyoriy, AI) → taklif → tasdiq
- yo'q → yordam kerakmi? → yo'q: taklif → tugadi (`NOT_SEEKING`);
  ha: ulashishga rozilik → CV → til sertifikatlari (bir nechta, istalgan til) → taklif → tasdiq
- tasdiq "yo'q" → bandlik savolidan qaytadan, profil saqlanadi

| Qism | Nima |
|---|---|
| Migratsiya 0022 | `registration_drafts`; `students.birth_date/gender/share_with_employers/registry_verified_by`; GPA/yil NULL bo'la oladi; `student_registry.birth_date`; `EMPLOYMENT_PROOF` |
| Servis | `registration_service`: `next_step`, qadam tekshiruvi, profil yaratish, yakun (so'rovnoma + yordam arizasi), `staff_verify` |
| API | `GET/PATCH /registration/me` (bot); `GET /admin/registrations`, `PATCH /admin/registrations/{user}`, `POST /admin/students/{id}/registry-verify` |
| Bot | `handlers/registration.py` qayta yozildi (server aytgan qadam, eskirgan tugma himoyasi); `middlewares/gate.py` — menyu faqat tasdiqlanganga |
| Admin | «Ro'yxatdan o'tish» sahifasi: chala qolganlar (qadamni to'ldirish) va tasdiqlanmaganlar («Tasdiqlash») |
| AI | Til sertifikati: `language_code` + `cefr_level`; ish joyi hujjati: tashkilot/lavozim; yordamchi chegarasi (`SCOPE_RULES`) |
| Import | Reestr importi sana ustunini mazmunidan topadi; backfill `registry_service.lookup` orqali (SQL emas) |
| Testlar | `test_m41.py` (12): oqim tartibi, ikkala tarmoq, qaytadan boshlash, davom etish, tekshiruvlar, reestr, xodim tasdig'i, menyu to'sig'i, til qoidasi, AI chegarasi |

**Jonli topilma:** AI umuman ishlamay turgan edi — asosiy model kvotasi tugagan (429), zaxira
`gemini-2.5-flash-lite` esa yopilgan (404). Zaxira `gemini-3.5-flash-lite` ga almashtirildi (KP).

## Bandlik savoli — 5 javob (2026-09-25) — qaror KR

Egasi admin filtridagi holatlarni botda ham so'rashni so'radi (ilgari faqat
ishlayman/ishlamayman). Endi: ishlayman · o'zim uchun ishlayman · faqat o'qiyman ·
ishlamayman · boshqa (izoh bilan). Holat so'rovnomaga to'g'ridan-to'g'ri yoziladi,
yordam so'ragan har kimga ariza ochiladi. Admin profil va chala anketa to'ldirish
yangi javoblarni ko'rsatadi. Testlar: `test_m41` (tartib + 3 ta yangi tarmoq holati).

## Kurs har yili o'zi yangilanadi (2026-09-25, migratsiya 0023) — qaror KQ

Anketada yo'nalishdan keyin "Nechinchi kursdasiz?" (1–4 / bitirganman). Bazada
kurs emas, **1-kursni boshlagan o'quv yili** (`cohort_year`) saqlanadi; joriy kurs
`app/core/academic.py` da hisoblanadi (o'quv yili 1-sentabrda). Filtr va hisobot
guruhlash SQL'da ham shu qoida (`Student.course_year` — hybrid expression).
Bitiruv yili kursdan (cohort + 4) — bot uni so'ramaydi. Admin: ro'yxatda "ID · 3-kurs"
va "Kurs" filtri, profilda kurs va "qaysi o'quv yilida 1-kursda bo'lgan" izohi.
Testlar: `test_m41` (o'quv yili chegarasi, cohort, keyingi yil, SQL filtri, bitirgan).

## Texnik qarzlar yopilishi (2026-09-24)

| Qarz | Holat |
|---|---|
| Talaba ID tekshiruvi bo'sh edi (ism ID bo'lib saqlanardi) | ✅ shakl tekshiriladi (qaror KD), botda darhol javob |
| Pochta (SMTP) so'rov ichida | ⚖ ataylab qoldirildi (qaror KC) — sababi va qayta ko'rish sharti yozilgan |
| Sinov kuni ochilgan test hisobi | ✅ o'chirildi |
| `supervisord` restart'da yetim uvicorn | ✅ `exec` (PR #16); image qayta qurilganda kuchga kiradi |
| CI muhitiga bog'liq testlar (SMTP, bot nomi) | ✅ tuzatildi; lokal tekshiruv endi `env -i` bilan faqat `ci.yml` o'zgaruvchilarida |
| `.xlsx` eksport | ⚖ qaror BB/KB bo'yicha CSV yetarli |

## 12 haftalik reja — 6-bosqich: bandlik analitikasi va pilot bahosi (2026-09-24)

Qabul mezoni: **"hisobotdagi har raqam boshlang'ich yozuvlarga bog'langan;
noma'lum natijalar alohida; pilot boshlanishi bilan taqqoslash mavjud"**.
Qarorlar: §4.22, **JT–KB**. Migratsiya 0021.

| Reja bandi | Qilingani |
|---|---|
| Fakultet va bitiruv yili kesimlari | `students?group_by=faculty` (yo'nalishning ota yozuvi); bitiruv yili va kurs avvaldan bor |
| Saralash bosqichlari statistikasi | `GET /admin/reports/shortlisting`: AI baholagan → saralangan → har bosqich (kogorta), xodim xulosasi, rad sabablari (nomzodlik va korxona), suhbatlar; CSV |
| Tasdiqlangan ishga joylashish | Pilot hisobotida `joylashish`: markaz / korxona / talaba / noma'lum manba bo'yicha |
| Eksport | CSV (`shortlisting` qo'shildi); `.xlsx` qaror BB bo'yicha qoldirilgan |
| Pilot natijalari va keyingi qaror | Suratlar (`report_snapshots`), reja maqsadlari bilan taqqoslash (MET / NOT_MET / UNKNOWN / MANUAL), qaror izohi suratda; admin "Pilot bahosi" tabi |
| Har raqam yozuvga bog'langan | `/pilot/records?metric=...` — saralanmagan vakansiyalar, fikrsiz nomzodlar, roziliksiz ochilishlar, joylashishlar (PII'siz) |

Korxona fikri o'lchovi endi 4-bosqichdagi `employer_feedback` ni ham sanaydi
va ish joyidagi "javob kutilmoqda" bloki bilan bir xil ta'rifga keltirildi.

### Tekshiruv

- `test_m40` (5): maqsadlar holati (yetdi / yetmadi / noma'lum / qo'lda),
  fikr o'lchovi va ish joyi bilan bir xil ta'rif, drill-down PII'siz,
  saralash statistikasi (oxirgi xulosa, sabablar, suhbatlar) va CSV,
  surat-taqqoslash va ruxsat (rahbar o'qiydi, talaba 403), fakultet kesimi.
- CI muhitida **407 test**, ruff, migratsiya aylanmasi, admin build.
- Jonli dev: beshta yangi hisobot endpointi rahbar tokeni bilan 200.

## 12 haftalik reja — 5-bosqich: talaba uchun karyera yordami (2026-09-24)

Qabul mezoni: **"talaba tavsiyaning sababini tushunadi, bajaradigan keyingi
qadamini ko'radi; AI mavjud bo'lmagan tajribani CV'ga qo'shmaydi"**.
Qarorlar: §4.21, **JK–JS**. Migratsiya yo'q.

| Reja bandi | Qilingani |
|---|---|
| CV bo'yicha aniq tavsiyalar | `POST /assistant/cv-review`: nima o'qildi / sifat (AI, `review_cv`) / moslik (izoh) — uch alohida qism; qo'riqchi yo'q ko'nikmani "o'rganing" ga ko'chiradi |
| Profilni to'ldirish | `GET /students/me/next-steps`: to'liqlik foizi va muhimlik tartibida qadamlar, har biri sababi bilan (web kartasi + bot "🧭 Keyingi qadamlar") |
| Tanlangan vakansiyaga tayyorgarlik | `POST /assistant/prepare`: talablar holati, vazifalar, AI maslahati (keshlanadi); web'da "Tayyorlanish", botda "🎯 Tayyorlanish" |
| Ko'nikma yetishmovchiligi bo'yicha vazifalar | `derive_tasks`: o'rganish / tasdiqlash / sertifikat — dalil paydo bo'lsa o'zi yo'qoladi; `skill-gap` endi katalog va loyihani ham hisobga oladi |
| Matnli sinov suhbatini yaxshilash | Vakansiya talablaridan 5 savol, javobga asoslangan fikr, yakuniy xulosa (web: `?job=`) |

### Jonli sinovda topilgan va tuzatilgan (bot, Telegram Web)

- AI maslahati Markdown'i xom `**` bo'lib chiqardi → `md_to_html`.
- Uzun xabar HTML tegining o'rtasidan kesilib, Telegram "can't parse
  entities" bilan rad etdi → avval xom matn qisqartiriladi (`_fit_html`).
- HTML'ga aylantirish matnni uzaytirib 4096 dan oshirardi → sig'maguncha
  qisqartirish.
- "0 ta faol vakansiya til talab qiladi" degan chalg'ituvchi qadam → faqat
  shunday vakansiya bo'lsa.
- Mavjud karyera chati ham AI javobini ekranlamay yuborardi (`<` xabarni
  yiqitishi mumkin edi) → o'sha yordamchidan o'tadi.

### Tekshiruv

- `test_m39` (9): qo'riqchi, vazifalar, keyingi qadamlar (sabab tarjima
  qilingan, loyiha qo'shilgach yo'qoladi), tayyorgarlik AI o'chiqligida ham
  vazifa beradi, yopiq vakansiya 404, CV tahlilining uch qismi va AI yo'q
  ko'nikmani qo'sha olmasligi, CV yo'q / o'qilmagan holat, suhbat vakansiya
  kontekstida (korxona nomi ketmaydi), Markdown→HTML va chegara.
  `test_m20` / `test_m28` qo'riqchilariga yangi modul va callback qo'shildi.
- CI muhitida **402 test**, ruff, ikkala build.
- Jonli: botda "🧭 Keyingi qadamlar" (17%, 5 qadam sababi bilan) va
  "🎯 Tayyorlanish" (vazifalar + formatlangan maslahat).

## 12 haftalik reja — 4-bosqich: korxona bilan ishga olish jarayoni (2026-09-24)

Qabul mezoni: **"korxona fikri koordinatorga qaytadi; nomzodning suhbatdan
yakuniy natijagacha tarixi saqlanadi"**. Qarorlar: §4.20, **JC–JJ**.
Migratsiya 0020.

| Reja bandi | Qilingani |
|---|---|
| Korxona ko'rinishini rivojlantirish | Havola sahifasida har nomzodga fikr formasi (qaror, rad sababi, izoh, qulay vaqt); korxona o'z oxirgi fikrini va kelishilgan suhbatni ko'radi |
| Nomzodga fikr | `employer_feedback` — koordinatorga ish joyida ("Korxona fikri") va Telegram/pochta xabari bilan qaytadi; "ko'rildi" belgisi |
| Suhbat vaqti | `interviews` — vaqt, format, joy; talabaga xabar; ko'chirish, bekor qilish, natija (bo'ldi/kelmadi) |
| Bosqichlar | "Bo'ldi" → `SHARED` dan `INTERVIEW`; qolgan bosqichlar mavjud qoidalar bilan (`candidacy_service`) |
| Taklif va rad sababi | `outcome_reason_code` (13 kod, REJECTED/WITHDRAWN da majburiy), `offer_details` (lavozim, maosh, sana) |
| Eslatmalar | 24 soat oldin talabaga va mas'ul xodimga (bir marta, vaqt ko'chsa qayta); ish joyida "Suhbatlar" bloki — o'tib ketgan, natijasi yozilmagan suhbat ish sifatida |
| Tarix | Qaror tarixi: holat o'zgarishlari + baho tuzatishlari + suhbatlar + korxona fikri, bitta vaqt chizig'ida |

### Tekshiruv

- `test_m38` (3): fikr koordinatorga qaytadi va holatni o'zgartirmaydi,
  sababsiz rad 422, a'zo bo'lmagan nomzod 404, "ko'rildi" ish joyidan
  tushiradi; suhbat Toshkent vaqti bilan saqlanadi, talabaga va korxonaga
  ko'rinadi, eslatma bir marta, ko'chirilsa qayta, "bo'ldi" → INTERVIEW,
  yakunlangan suhbat 409, tarixda suhbat bor; sabab kodi va taklif
  tafsiloti qoidalari. `test_m18` yangi qoidaga moslandi (REJECTED kod bilan).
- CI muhitida **392 test**, ruff, migratsiya aylanmasi, ikkala build.
- Jonli dev: pilot **42 qadam**; korxona sahifasi brauzerda — forma chiziladi,
  "Rad etamiz" tanlanganda sabab maydoni majburiy bo'lib chiqadi.

## 12 haftalik reja — 3-bosqich: muhandislik profili va izohli saralash (2026-09-24)

Qabul mezoni: **"har tavsiyada mos kelgan talab, yetishmayotgan ma'lumot va
dalil ko'rinadi; AI mustaqil yakuniy rad javobi bermaydi"**. Qarorlar:
spetsifikatsiya §4.19, **IP–JB**. Migratsiya 0019.

### Nima qilindi

| Reja bandi | Qilingani |
|---|---|
| Ko'nikmalar katalogi | `catalog_items` ga `SKILL` turi + sinonimlar, 41 ta muhandislik ko'nikmasi seed. Talaba, CV, sertifikat va vakansiya ko'nikmalari yozishda kanonik nomga keltiriladi (`acad` → AutoCAD) |
| Loyiha va sertifikat dalillari | `student_projects`; ko'nikma manbasi (`SELF`/`CV`/`CERTIFICATE`/`STAFF`) va tasdiqlagan hujjat. Sertifikatning to'rt holati alohida; manbadan tasdiqlash endpointi |
| Majburiy va afzal talablar | `jobs.preferred_skills`; majburiy qoidalar (yo'nalish, GPA, til) qoida bilan, mazmuniy moslik AI bilan |
| Moslik sabablari | `match_explain` — har talab uchun holat (MET/CLAIMED/UNKNOWN/NOT_MET) va dalil, yetishmayotgan ma'lumot ro'yxati. Nomzodlar ro'yxatida qisqa xulosa + to'liq panel |
| Xodim tuzatishi va qaror tarixi | `assessment_overrides` — talab holati yoki umumiy xulosa, sabab majburiy; tarix = holat hodisalari + tuzatishlar |
| AI sifati (reja §AI) | `eval/shortlisting` — mutaxassis oralig'i bilan namunalar, `scripts/ai_eval.py`, prompt izi CI'da, model `ops/health` da |
| Talaba tuzatishi | CV'dan kelgan ko'nikma belgilanadi va o'chiriladi; loyihalar qo'shiladi |

**Topilgan va tuzatilgan nuqson:** saralash SQL'i til darajasi kiritilmagan
talabani `IS NOT NULL` bilan jimgina chiqarib tashlardi — reja qoidasiga
("ma'lumot yo'qligi mos emaslik emas") to'g'ridan-to'g'ri zid edi. Endi u
qoladi, izohda "Ma'lumot yo'q" bo'lib ko'rinadi, dalili yo'qligi uchun esa
tasdiqlangan nomzoddan past turadi (qaror IT).

### AI bahosining birinchi o'lchovi

`python -m scripts.ai_eval --write`, model `gemini-2.5-flash`, 6 ta namuna:
**4/6 mutaxassis oralig'ida**, oraliqdan o'rtacha chetlanish 1.17 ball.
Model TASDIQLANMAGAN loyiha dalilini ortiqcha baholaydi (90, oraliq 55–85)
— markaz mutaxassislari haqiqiy namunalarni belgilagach, prompt shu
bo'yicha sozlanadi. Izohlarda model yangi qoidaga amal qiladi: "profilda
ko'rsatilmagan", "ma'lumot yetishmaydi" (ilgari "yo'q").

**DIQQAT:** namunalar SINTETIK — mexanizmni tekshiradi, sifatni emas.

### Tekshiruv

- `test_m35` (6, toza mantiq), `test_m36` (5, endpointlar: izoh va dalil,
  tuzatish va tarix, rahbar 403, xulosa holatni o'zgartirmaydi, manbadan
  tasdiqlash 409/422, talaba CV ko'nikmasini o'chiradi, IDOR 404, katalog
  normallashtirishi), `test_m37` (3, baholash qo'riqchisi). `test_m3`
  yangilandi: til darajasi noma'lum nomzod endi saralanadi va oxirida turadi.
- CI muhitida (`env -i`, faqat `ci.yml` o'zgaruvchilari) **389 test yashil**,
  ruff toza, migratsiya aylanmasi o'tdi, ikkala frontend build.
- Jonli dev: `scripts/pilot.py` **42 qadam** muvaffaqiyatli (0017 ga
  moslangandan keyin — u 1-qadamda 404 bilan to'xtardi), `ops/health` da
  `ai_evaluation.up_to_date` hammasi `true`.

## 12 haftalik reja — 2-bosqich yakuni: korxonalar bilan aloqa tarixi (2026-09-24)

2-bosqichning oxirgi bandi. Korxona kartochkasida faqat KONTAKTLAR bor
edi; "oxirgi marta qachon gaplashdik va nima kelishdik" `internal_notes`
ga erkin matn bo'lib yozilardi — sanasiz, muallifsiz, ustiga yozilganda
eskisi yo'qolardi. Qarorlar: spetsifikatsiya §4.18, **IK–IO**.

### Nima qilindi

- `company_interactions` (migratsiya 0018): tur (qo'ng'iroq, uchrashuv,
  xat, xabar, tashrif), sana, xulosa, kontakt, muallif va ixtiyoriy
  muddatli **keyingi qadam**. Tarix tahrirlanmaydi — faqat qadam
  "bajarildi" deb yopiladi.
- `GET/POST /companies/{id}/interactions`, `POST …/{iid}/done`. Yozish —
  `COMPANY_WRITE`, o'qish — `CANDIDATE_READ` (rahbar o'qiydi, yozmaydi).
  Begona korxonaning kontakti rad etiladi (IDOR).
- Ish joyiga 6-blok: **"Korxona bilan qadamlar"** — muddati bugun yoki
  o'tgan ochiq qadamlar; egasi korxona mas'uli, u bo'lmasa qayd muallifi.
  `e_tibor` soniga qo'shiladi.
- Admin: korxona kartochkasida yig'iladigan "Aloqa tarixi" (ochilganda
  yuklanadi), ish joyida yangi tab.

### Tekshiruv

- `tests/test_m34.py` (3 test): muddati o'tgan qadam MAS'ULGA chiqadi,
  boshqa xodimga chiqmaydi, bajarilgach yo'qoladi; kelajakdagi qadam
  kutadi; tarix eng yangisidan; begona kontakt 404, rahbar 403, qadamsiz
  muddat 422, qadamsiz qaydni yopish 409.
- Bo'sh bazada `upgrade → downgrade -1 → upgrade`, **375 test yashil**,
  ruff toza, admin `npm run build` o'tdi.
- Jonli dev serverda: `/companies/{id}/interactions` va `/admin/workbench`
  200, javobda `korxona_qadamlari` bor.

## Parallel yo'nalishlar — AI xarajati, talabalar reestri, parolsiz kirish, yangi dizayn (2026-09-23)

Reja "maxfiylik va integratsiyalar parallel olib boriladi" deydi. Shu
yo'nalishdagi to'rt ish bitta PR'da: ular bir xil fayllarga (sozlama,
locale, auth, talaba servisi) tegadi va alohida-alohida sinab bo'lmaydi.
Qarorlar: spetsifikatsiya §4, **HJ–IJ**.

### AI xarajati (migratsiya 0015) — qarorlar HJ–HQ

AI uchun alohida server yo'q (loyiha egasi, 2026-09-21), ya'ni bulutli xizmat va
har chaqiruv pul. Optimizatsiya — chaqiruvlar SONI:
- embedding matn izi bilan keshlanadi (`embedding_hash`): telefon o'zgarsa
  vektor qayta so'ralmaydi;
- saralash bahosi `ai_score_cache` da (vakansiya + nomzod konteksti izi) —
  vakansiya matni tahrirlanmasa qayta ishga tushirish LLM'ga chiqmaydi;
- kunlik chegara `AI_DAILY_CALL_LIMIT` fabrikada; oshsa tizim to'xtamaydi,
  saralash qoidalar bo'yicha ishlaydi; sarf `ops/health` da, 80% da ogohlantirish.

### Talabalar reestri (migratsiya 0016) — qarorlar HR–HZ, II

Dekanat Excel'i (2979 talaba, 7 varaq) `scripts/import_registry.py` bilan
yuklanadi (standart holda QURUQ ISH). Reestr to'siq emas, bayroq: topilgan
talaba `registry_matched_at` oladi, topilmaganiga "Karyera markaziga kelib
tasdiqlang" xabari ketadi. Pasport/JSHSHIR/telefon import qilinmaydi.

### Parolsiz kirish, pochta ixtiyoriy (migratsiya 0017) — qarorlar IA–IJ

Shaxsni `telegram_id` tasdiqlaydi, web login — talaba ID. Web'da ro'yxatdan
o'tish: forma → botda tasdiq → parol havolasi. Tasdiqlanmagan talaba faqat
o'qiydi (ariza bermaydi, ro'yxatga tushmaydi).

2026-09-24 tuzatish: parol havolasi matnda yalang'och URL bo'lib kelardi
(Telegram `localhost` ni havola deb tanimaydi). Endi u **"Ochish" tugmasi**
ichida (`protect_content` — forward yopiq); dev'da `localhost` → `127.0.0.1`.
Veb'dan boshlangan tiklashda bot "Ha" bosilganda havolani UMUMAN yubormasdi
(locale'da `{link}` o'rni yo'q edi) — endi ikkala yo'l bitta yordamchidan
o'tadi. Telegram Web'da jonli tekshirildi: tugma keldi, bosilganda
`set-password` sahifasi brauzerda ochildi.

### Yangi dizayn

Ikkala frontend shadcn/ui (Radix) komponentlariga o'tdi: dialog, jadval,
tab, toast (`sonner`), admin bosh sahifasida grafiklar (`recharts`).
Mantiq o'zgarmadi — sahifalar o'sha API'ni chaqiradi.

### Tekshiruv

CI qadamlari lokal takrorlandi: ruff, compileall, bo'sh bazada
`upgrade head` → `downgrade -1` → `upgrade head`, seed ×2, **372 test
yashil**, `prune` quruq ish, ikkala frontend `npm ci` + `npm run build`.

### Operatsion eslatma

`supervisord` dagi `api` buyrug'i `sh -c` orqali ishlardi va `exec`
qilmasdi: `supervisorctl restart api` shell'ni to'xtatar, uvicorn esa
8000-portni ushlab ESKI kod bilan ishlashda davom etardi (yangi jarayon
`Address already in use` bilan FATAL). `exec` qo'shildi — image qayta
build qilingandan keyin kuchga kiradi.

## 12 haftalik reja — 2-bosqich: koordinator ish joyi (2026-09-21)

Prototip (1-sprint) faqat KO'RSATARDI. Endi ish joyidan BOSHQARISH
mumkin — reja qabul mezoni aynan shu: "koordinator bugungi ishlarini
BITTA EKRANDAN boshqaradi".

### Ommaviy amallar

`POST /admin/workbench/bulk` — `claim` (o'ziga olish) va `due` (muddat
qo'yish yoki olib tashlash). `assign` 2026-10-04 da OLIB TASHLANDI: endpoint
`REQUEST_REVIEW` (koordinator) talab qiladi, `assign` esa `STAFF_TASK_ASSIGN`
(rahbar) — ikkisi bir rolda yo'q, amal hech kimga ochilmas edi. Rahbar
`/admin/requests/{id}/assign` bilan biriktiradi (qaror R).

Natija HAR ELEMENT bo'yicha qaytadi:

```json
{"bajarildi": ["..."], "bajarilmadi": [{"id": "...", "sabab": "topilmadi"}],
 "jami": 2, "chegaradan_oshdi": 0}
```

Bitta yaroqsiz ariza butun partiyani bekor qilmaydi va chegaradan
oshgani JAVOBDA aytiladi — jimgina kesib tashlash "hammasi bajarildi"
degan yolg'on taassurot berardi.

### Muddat eslatmasi (migratsiya 0014)

Arizaga muddat qo'yish MUMKIN edi, lekin muddat o'tganda HECH NARSA
bo'lmasdi: kechikkan ariza faqat navbatda ko'rinardi. Endi mas'ul
xodimga eslatma ketadi — `reminded_at` ustuni bilan, BIR MARTA.

Ikki nozik joy:
- muddat O'ZGARSA belgi NULL ga qaytadi (yangi muddat yangi eslatmaga
  haqli). Busiz surilgan ariza worker so'rovidan butunlay tushib ketardi;
- EGASIZ ariza eslatma olmaydi: uni kutayotgan aniq odam yo'q va
  rahbarlarga yuborish har kuni bir xil ro'yxatni takrorlardi. Ular ish
  joyidagi "egasiz navbat" blokida ko'rinadi.

### Qolgani

2-bosqichdan KORXONALAR BILAN ALOQA TARIXI hali qilinmadi — u alohida
jadval va korxona sahifasidagi ish.

## 12 haftalik reja — 1-sprint (2026-09-21)

Topshiriq: jonli oqimlarni **qabul sinovidan** o'tkazish, pilot guruhini
belgilash, **boshlang'ich ko'rsatkichlarni** o'lchash va **koordinator
panelining prototipini** tayyorlash.

### 1. Qabul sinovi — zanjirga SARALASH qo'shildi va nuqson topildi

Reja 1-bosqichi zanjirni "talaba → ariza → **saralash** → rozilik →
korxona → natija" deb belgilaydi. `scripts/pilot.py` da saralash bosqichi
YO'Q edi — qo'shildi (fon jarayoni + holat so'rovi, admin UI qanday
chaqirsa shunday) va darhol nuqson chiqdi:

> **AI saralagan talaba o'zi ariza topshira olmasdi.** `apply` har qanday
> mavjud qatorni "siz allaqachon ariza topshirgansiz" deb 409 qilardi —
> `INTERNAL` ni ham. Ikki jihatdan noto'g'ri: (1) YOLG'ON — talaba hech
> narsa topshirmagan, `INTERNAL` xodimning ichki tayyorgarligi;
> (2) OSHKORA — `INTERNAL` ning maqsadi talaba BILMASLIGI (reja §3, §8),
> xabar esa aynan shuni aytib qo'yardi.

Endi ichki nomzodlik talabaning o'z arizasi bilan BIRLASHADI: qator
saqlanadi (AI bahosi yo'qolmaydi), holat `INVITED` bo'ladi va
`status_events` ga hodisa yoziladi — busiz talaba voronka hisobotidagi
"taklif qilingan" kogortasiga umuman tushmasdi.

Pilot endi **43 qadam** (worker va beat ishlab turgan holda).

### 2. Zaxira va tiklash — amalda tekshirildi

`scripts/backup.sh` va `scripts/restore.sh` (mashq rejimi bilan). Natija
va ikkita topilma yuqoridagi "Backup va restore" bo'limida.

### 3. Sinov paytida topilgan ikki sig'im nuqsoni

Qabul sinovini o'tkazayotganda (worker va beat ishlab turgan holda)
ikkita narsa chiqdi — ikkalasi ham men kiritgan kod tufayli:

1. **Worker vaqt budjeti Celery chegarasidan oshardi.** Budjet
   `_drain` ning HAR chaqiruviga qo'yilgandi, ular esa ikkita
   (talabalar + vakansiyalar): 2 × 180 = 360 s, `task_soft_time_limit`
   esa 240 s. Task `SoftTimeLimitExceeded` bilan o'ldirilardi.
2. **O'ldirilgan task tranzaksiyani OCHIQ qoldirdi** va `FOR UPDATE`
   qulflari bilan butun tizimni **42 daqiqa** blokladi — API ham,
   migratsiya ham o'sha bitta qatorni kutdi. Buni
   `pg_stat_activity` dagi `idle in transaction` qatori ko'rsatdi.

Birinchisi tuzatildi (yagona deadline). Ikkinchisi TIZIM DARAJASIDA
yopildi: `idle_in_transaction_session_timeout = 60 s` va ulanishga
`application_name` berildi (bloklanish tahlilida birinchi savol —
"qaysi jarayon?").

Ikkinchisi muhimroq: u faqat mening xatoimga emas, HAR QANDAY
o'ldirilgan taskka tegishli edi.

### 5. Koordinator paneli prototipi

`GET /admin/workbench` + admin sahifasi (`/workbench`, endi BOSH sahifa).
Besh blok, har birida `keyingi_qadam`:

| Blok | Savol |
|---|---|
| Menga biriktirilgan arizalar | Ish bormi va qaysi biri KECHIKKAN? |
| Egasiz navbat | Nechta ariza hech kim olmagan holda kutmoqda? |
| Xodimga o'tgan kuzatuvlar | Qaysi vazifalar urinishlardan keyin menga o'tdi? |
| Hujjat tekshiruvi | Nechta hujjat qo'lda tekshiruv kutmoqda? |
| Korxona javobi kutilmoqda | Qaysi nomzoddan 7 kundan beri javob yo'q? |

`e_tibor` — panelning yagona soni: nol bo'lmasa bugun ish bor.

"Korxona javobi kutilmoqda" ta'rifi `pilot_report` dagi bilan BIR XIL
(bosqich o'zgarishi yoki INTEREST) — aks holda ish joyidagi son
hisobotdagi son bilan mos kelmasdi.

### 4. Boshlang'ich ko'rsatkichlar

`GET /admin/reports/pilot` + `scripts/baseline.py` (`--save`,
`--compare`). Uch o'lchov reja KPI'lariga to'g'ridan-to'g'ri mos keladi:

| KPI | O'lchov | Manba |
|---|---|---|
| Dastlabki saralash vaqti (−30%) | mediana va p90 soat | `jobs.created_at` → `min(applications.ai_shortlisted_at)` |
| Korxona fikri (≥80%) | fikr bor / taqdim etilgan | `status_events` (SHARED dan keyingi bosqich) + `employer_access_logs` (INTEREST) |
| Roziliksiz hujjat ochilishi (0) | qoplanmagan yuklab olishlar | `employer_access_logs` × `consent_records.allowed_document_ids` |

Har javobda `manba` maydoni bor va o'lchab bo'lmagan qatorlar
`noma_lum` bo'lib ALOHIDA sanaladi — reja qabul mezoni shuni talab
qiladi. Bo'sh to'plamda 0 emas, `null` qaytadi.

**Suratni pilot BOSHLANISHIDAN OLDIN oling:** keyin olingan
"boshlang'ich" allaqachon o'zgargan jarayonni o'lchaydi.

`test_pilot_report_flags_a_download_without_consent` ataylab roziliksiz
yuklab olish yaratadi va hisobot uni TOPISHINI tekshiradi — aks holda
"0" raqami hech narsa o'lchamagan bo'lardi.

## Sig'im va tezlik (2026-09-21)

Talab: "bitta yaratish buyrug'i — tizim hammasini bajaradi, lekin O'SHA
PAYTDA emas", 100 000 foydalanuvchi bosganda qotmasin, TLS orqali doim
yetib borsin.

### 1. Og'ir ish so'rovdan chiqarildi

`profile_embedding` va `job_embedding` HTTP so'rovi ICHIDA hisoblanardi —
ya'ni har anketa saqlash va vakansiya tahriri tashqi AI xizmatiga tarmoq
chaqiruvi qilar va foydalanuvchi o'sha javobni kutib turardi.

    Vakansiya yaratish (AI kechikishi 200 ms deb olingan):
      AI so'rov ICHIDA (eski):  p50=219 ms  p95=224 ms
      AI NAVBATDA    (yangi):   p50= 12 ms  p95= 15 ms      ~18x

Navbat DB'da (`embedding_stale_at`, migratsiya 0013), redisda emas: belgi
ma'lumot bilan bir tranzaksiyada yoziladi, ya'ni navbat o'chsa ham vazifa
yo'qolmaydi. Vektorni `embedding_tasks` worker'i har 60 sekundda
to'ldiradi; navbat chuqurligi `admin/ops/health` da ko'rinadi.

### 2. CPU va ulanishlar

| Nima | Oldin | Endi | Nega |
|---|---|---|---|
| Uvicorn ishchilari | 1 jarayon | `UVICORN_WORKERS` (4) | Bitta jarayon bitta yadroni ishlatadi (GIL) |
| DB havzasi | 5 + 10 (standart) | 10 + 5, timeout 10 s, recycle 30 min | 15 ta so'rovdan keyin qolganlari havzada navbatga turardi |
| Thread havzasi | 40 (standart) | `THREADPOOL_SIZE` (64) | Hujjat yuklash, parol xeshlash va SMTP bitta havzani bo'lishadi |
| Nginx -> uvicorn | har so'rovga yangi TCP | keepalive 64 | Yuqori yuklamada TIME_WAIT portlari tugaydi |
| JSON javoblari | siqilmasdi (shlyuzda) | gzip | Sekin mobil ulanishda 4-5 barobar kam trafik |

Umumiy ulanish hisobi: `4 × (10 + 5) = 60` — PostgreSQL `max_connections`
(100) ichida, celery va zaxira uchun joy qoladi. Yadrolari ko'p serverda
ikkala sonni BIRGA oshirish kerak.

### 3. TLS

Ilgari TLS konfiguratsiyasi IZOHDA turgan namuna edi va uni yoqish uchun
`location` bloklarini qo'lda nusxalash kerak edi. Endi:

- umumiy server tanasi — `gateway/app.conf` (ikkala server ham include qiladi);
- TLS serveri — `gateway/tls/ttpu.conf.example` (nusxalang va `server_name` yozing);
- fayl bo'lmasa `include` bo'sh qoladi, ya'ni TLS'siz ishga tushirish buzilmaydi.

Ichida: HTTP -> HTTPS redirect (ACME yo'li redirectdan oldin), HSTS
(`preload`siz — qaytarib bo'lmaydigan qadam), sessiya keshi, OCSP
stapling, HTTP/2, TLSv1.2+1.3.

Jonli tekshirildi (o'z-o'zini imzolagan sertifikat bilan):

    HTTPS /health          -> HTTP/2 200
    HTTP  /api/v1/jobs     -> 301 https://...
    strict-transport-security: max-age=31536000; includeSubDomains

### 4. Nima O'LCHANDI va nima QILINMADI

So'rovga ketadigan SQL soni tekshirildi — **N+1 yo'q**: 3 qator va 30
qatorda so'rov soni BIR XIL (`/jobs` 7, `/admin/jobs` 4, `/notifications`
2). Ya'ni ma'lumot qatlami optimizatsiya talab qilmaydi.

OCHIQ QOLDI: SMTP hamon so'rov ichida yuboriladi (`auth` yo'llari). Uni
fonga ko'chirish "xat ketmadi -> 503" shartnomasini buzadi (talaba botda
kodni kutib turadi — qaror N atrofidagi izohlarga qarang). Thread havzasi
kengaytirildi, ya'ni sekin SMTP boshqa ishlarni to'xtatmaydi.

## Pilot tekshiruv — uchdan-uchga oqim

    docker compose exec -T api python scripts/pilot.py

Bir talabaning BOSHIDAN OXIRIGACHA bo'lgan yo'lini haqiqiy HTTP orqali
o'tadi: botda ro'yxatdan o'tish → anketa → ariza qoralamasi → yuborish →
xodim ko'rib chiqishi → korxona va vakansiya → nomzodlik → rozilik →
ro'yxat va korxona havolasi → korxona ko'rinishi → natija qaydi →
hisobot → rozilikni bekor qilish.

NEGA TEST TO'PLAMIDAN TASHQARI: to'plam funksiyalarni ALOHIDA sinaydi.
Pilot esa bo'g'inlar ORASIDAGI joyni tekshiradi — bir qadam natijasi
keyingisiga haqiqatan o'tadimi. Reliz oldidan qo'lda ishlatiladi.

Muhim jihatlar:

- Har qadamning KUTILGAN status kodi yozilgan; boshqasi kelsa skript
  to'xtaydi va javob tanasini ko'rsatadi.
- TAQIQLANGAN amallar ham sinaladi (masalan `IN_REVIEW -> DRAFT` 409,
  sanasiz "ish boshladi" 422) — ya'ni "ishlaydi" emas, "to'g'ri ishlaydi".
- Korxona ko'rgan maydonlar RO'YXATI bosiladi va sizib chiqish
  tekshiriladi (pochta, `ai_reasoning`, `internal_notes`, `match_score`).
- Yaratgan ma'lumotini O'ZI TOZALAYDI (`--keep` bersangiz qoldiradi).
- `production` muhitida ishga tushmaydi.

Oxirgi natija (2026-09-20): **41 qadam, hammasi muvaffaqiyatli**.
Yagona istisno — `5.3 vakansiya e'lon qilindi` dev muhitda 503 qaytaradi:
Telegram kanali sozlanmagan (muhit cheklovi, nuqson emas).

## Jadval tozalash — retention (reja §13)

Qo'shib boriladigan jadvallar cheksiz o'sadi. `scripts/prune.py` ularni
tozalaydi.

```bash
# 1. FAQAT HISOBOT (standart — hech narsa o'chirilmaydi)
docker compose run --rm api python -m scripts.prune \
    --outbox-days 90 --access-logs-days 365

# 2. Haqiqatan o'chirish
docker compose run --rm api python -m scripts.prune \
    --outbox-days 90 --access-logs-days 365 --apply

# 3. Audit jurnali — muddat MAJBURIY ko'rsatiladi (standarti YO'Q)
docker compose run --rm api python -m scripts.prune --audit-days 730 --apply
```

**Nega beat ishi emas.** Audit va kirish jurnallarini o'chirish —
TASHKILOT qarori (saqlash muddati, huquqiy talab), dasturchi qarori emas.
Beat ishi ularni hech kim so'ramasdan o'chirib yuborardi. Operator
kerakli muddatni o'zi belgilab, o'zi cron qo'yadi.

**Nima o'chadi va nima o'chmaydi:**

| Jadval | Qoida |
|---|---|
| `notification_outbox` | FAQAT `SENT`/`FAILED`/`SKIPPED`. `PENDING` TEGILMAYDI — u tirik navbat, o'chirilsa yetkazilmagan xabar jimgina yo'qolardi |
| `employer_access_logs` | Muddatdan eskisi. Bu PII kirishining dalili: juda qisqa muddat xavfli, cheksiz saqlash ham ma'nosiz |
| `audit_log` | Muddat MAJBURIY beriladi. Standart qiymat bo'lsa kimdir bilmasdan ishga tushirib dalilni yo'q qilardi |
| `status_events` | **TOZALANMAYDI.** Konversiya hisoboti kogortani AYNAN shu jadvaldan hisoblaydi (joriy holatdan emas) — eski qatorlarni o'chirish TARIXIY hisobotlarni jimgina o'zgartirardi |

**Outboxni tozalash XAVFSIZ bo'lgani** 0012 dan keyin: eskalatsiya holati
`followup_tasks.escalated_at` da, outbox `dedup_key` ida emas. Qolgan
kalitlar (`request:*`, `interest:*`, `list:*`) faqat o'z hodisasi uchun
ishlaydi va 90 kundan keyin o'sha hodisalar yopilgan.

## Backup va restore (reja §13)

**2026-09-21: zaxira va tiklash AMALDA TEKSHIRILDI** (12 haftalik reja,
1-bosqich qabul mezoni). Qo'lda ko'chiriladigan buyruqlar o'rniga ikkita
skript — zaxira hodisa paytida, shoshilib olinadi va bitta unutilgan
bayroqni faqat TIKLASH kuni bilib qolasan:

```bash
./scripts/backup.sh                          # backups/<sana>/ ga
./scripts/restore.sh backups/<sana> --dry-run   # MASHQ: sinov bazasiga
./scripts/restore.sh backups/<sana>             # HAQIQIY tiklash (tasdiq so'raydi)
```

Mashq natijasi (2026-09-21):

```
1/3 baza tayyorlanmoqda...
2/3 ma'lumot tiklanmoqda...
3/3 solishtirilmoqda...
  zaxirada: users=12students=6jobs=32documents=2
  tiklandi: users=12students=6jobs=32documents=2
MASHQ MUVAFFAQIYATLI — sinov bazasi o'chirildi.
```

Tekshiruvda ikkita narsa aniqlandi:

1. **Runbookdagi `minio/mc` usuli ISHLAMADI** — obrazni tortib bo'lmadi
   ("pull access denied"). Zaxira vositasining tashqi obrazga bog'liqligi
   eng yomon vaqtda bilinadi, shuning uchun skript hujjatdagi MUQOBIL
   yo'lni (volume arxivi, `alpine tar`) ishlatadi.
2. **Omborda YETIM fayllar to'planadi**: DB'da 2 ta hujjat qatori bor,
   omborda esa 22 ta fayl. Qator o'chganda (retention, talaba o'chirilishi)
   fayl MinIO'da qolib ketadi. Bu saqlash muddati siyosatining teshigi —
   `scripts/prune.py` faqat DB'ni tozalaydi. YOPILMAGAN.

**2026-09-21, ikkinchi mashq: SHIFRLASH KALITI tekshiruvi qo'shildi.**

Birinchi mashqda faqat QATORLAR sanalgan edi — bu YETARLI EMAS.
Obyektlar `MINIO_KMS_SECRET_KEY` bilan shifrlanadi: kalit o'zgargan
bo'lsa bucket joyida turadi, yozish ham ishlaydi, lekin ESKI
hujjatlarning hech biri o'qilmaydi. Ya'ni "tiklandi" degan xulosa
noto'g'ri bo'lishi mumkin edi.

Dev muhitida aynan shu holat topildi: `list_objects` chaqiruvi
`kms:InvalidCiphertextException` berdi.

Uch joyda yopildi:

1. `backup.sh` manifestga kalitning BARMOQ IZINI yozadi (kalitning
   O'ZINI emas — zaxira bilan birga saqlansa, uni qo'lga kiritgan odam
   hujjatlarni ham o'qiy olardi);
2. `restore.sh` tiklashdan keyin barmoq izini SOLISHTIRADI va mos
   kelmasa XATO bilan to'xtaydi;
3. `storage.ensure_bucket()` ishga tushishda omborni O'QIB ko'radi:
   staging/prod'da tez yiqiladi, dev'da ogohlantiradi. Busiz bu faqat
   korxona havoladan hujjat ochmoqchi bo'lganda bilinardi — eng yomon
   payt, eng tashqi yuzada.

**Kalitni zaxira bilan BIRGA, lekin ALOHIDA joyda saqlang.** Kalitsiz
volume arxivi foydasiz.

**Yetim fayllar** endi tozalanadi:

```bash
docker compose exec -T api python -m scripts.prune --orphan-objects          # quruq ish
docker compose exec -T api python -m scripts.prune --orphan-objects --apply  # o'chirish
```

Yo'nalish BIR TOMONLAMA: faqat omborda bor, DB'da yo'q fayllar
o'chiriladi. Teskarisi (DB'da bor, omborda yo'q) — OGOHLANTIRISH, chunki
u zaxiradan faqat DB tiklanganini bildirishi mumkin.

Quyidagi qo'lda buyruqlar ma'lumot uchun qoldirildi:



```bash
# Backup: DB + obyektlar ombori ALOHIDA
docker compose exec -T db pg_dump -U ttpu -Fc ttpu_placement > backup_$(date +%F).dump

# MinIO: `mc` minio KONTEYNERIDA YO'Q (tekshirilgan) — alohida `minio/mc`
# konteyneri compose tarmog'ida ishga tushiriladi.
docker run --rm --network ttpu-placement_default \
    -v "$PWD/minio-backup:/backup" --entrypoint sh minio/mc -c \
    "mc alias set s3 http://minio:9000 \$MINIO_ROOT_USER \$MINIO_ROOT_PASSWORD && \
     mc mirror --overwrite s3/ttpu-documents /backup"

# Restore
docker compose exec -T db psql -U ttpu -d postgres -c "DROP DATABASE ttpu_placement;"
docker compose exec -T db psql -U ttpu -d postgres -c "CREATE DATABASE ttpu_placement;"
docker compose exec -T db pg_restore -U ttpu -d ttpu_placement < backup_YYYY-MM-DD.dump
# MinIO yo'nalishi teskari: /backup -> s3/ttpu-documents
```

Tarmoq nomini tekshirish: `docker network ls | grep ttpu`. Muqobil (oddiy)
yo'l — Docker volume'ni to'g'ridan-to'g'ri arxivlash:

```bash
docker run --rm -v ttpu-placement_minio-data:/data -v "$PWD:/out" \
    alpine tar czf /out/minio-data.tgz -C /data .
```

**IKKALASI BIRGA tiklanishi kerak.** Faqat DB tiklansa `student_documents`
qatorlari MinIO'da mavjud bo'lmagan fayllarga ishora qiladi (`file_path`),
va korxona havolasi orqali yuklab olish 500 beradi. Faqat MinIO tiklansa
egasiz fayllar qoladi. Nomuvofiqlikni `reconcile_minio.py` topadi.

`JWT_SECRET_KEY` ni O'ZGARTIRMANG: o'zgarsa barcha sessiyalar bir vaqtda
uziladi (0009 dagi `token_version` mexanizmidan mustaqil).

---

## Rollback (reja §15)

Migratsiyalar bir qadam orqaga qaytariladi:

```bash
docker compose run --rm api alembic downgrade -1
docker compose run --rm api alembic current
```

**Qaysi migratsiyani qaytarish MA'LUMOT YO'QOTADI:**

| Migratsiya | Downgrade xavfi |
|---|---|
| 0009 | `token_version` ustuni o'chadi — xavfsiz (sessiyalar amal qiladi) |
| 0008 | `buttons` ustuni o'chadi — navbatdagi kuzatuv savollari tugmasiz qoladi |
| 0007 | Cheklovlar o'chadi. **Backfill QAYTARILMAYDI** — `OFFERED` ga qaytarilgan qatorlar `STARTED` ga tiklanmaydi (tiklash uchun ma'lumot yo'q) |
| 0006 | `program_id` o'chadi, `department` enumiga qaytadi. Katalogda qo'lda qo'shilgan yo'nalishlar **YO'QOLADI** |
| 0005 | 14 jadval DROP bo'ladi: rozilik, ro'yxatlar, kuzatuv, jurnal — **hammasi**. Faqat toza bazada |

Ya'ni 0005/0006 dan orqaga qaytish prodda **backup'dan tiklash** demakdir,
downgrade emas.

Kod tomonida rollback — oddiy git: hech qanday migratsiya bir tomonlama
ma'lumot formatini o'zgartirmaydi (eski ustunlar 0006 da o'chirilmasdan
NULLABLE qilingan, muzlatilgan snapshot bo'lib qoladi).

---

## Ochiq qarzlar — yopilgan (2026-09-20)

Quyidagilar reja §14 dan keyin yopildi. Qarorlar: spec §4.12 (CM–DF).

**1. Tezlikni cheklash** — `core/ratelimit.py`, korxona routerida.

Havola qo'lga tushsa (forward qilingan xat, skrinshot, brauzer tarixi)
cheksiz so'rash mumkin edi. Har so'rov PII qaytaradi, ya'ni butun ro'yxatni
skreyp qilish bir daqiqada tugardi; `EmployerAccessLog` ham to'lib,
haqiqiy kirishlar shovqin ichida yo'qolardi.

Cheklov ROUTER darajasida: bu routerga keyin qo'shilgan har qanday yo'l
uni avtomatik oladi. Redis'siz OCHIQ qoladi (fail-open) — cheklov
xavfsizlik nazorati emas, suiiste'molni sekinlashtirish vositasi — lekin
ogohlantirish logga yoziladi.

**2. Eskalatsiya xabari** — `followup_tasks._escalate_overdue`.

Kechikkan vazifa faqat navbatda va `ops/health` da ko'rinardi: kimdir
o'zi qarab ko'rmaguncha hech narsa bo'lmasdi. Endi har tikda muddati
o'tgan vazifa uchun BITTA eslatma ketadi (`dedup_key` da vazifa +
oluvchi). **Egasiz** vazifa RAHBARLARGA boradi — aynan ular eng ko'p
e'tibor talab qiladi, chunki kutayotgan aniq odam yo'q.

**3. `PLATFORM` kanali** — 0011, `notification_service`,
`GET /notifications`, ikkala frontendda ekran.

Reja §9 platforma xabarnomasini talab qilardi, qaror S esa uni doiradan
chiqargan edi (o'quvchisi yo'q edi). Kelishtirildi: ilova ichidagi ro'yxat
— OUTBOX USTIDAGI KO'RINISH, alohida kanal emas. Foydalanuvchiga tegishli
har qator, kanalidan va yetkazish holatidan qat'i nazar, ro'yxatda
ko'rinadi.

Eng muhim qismi — YETKAZILMAGAN qatorlar ham ko'rinadi. Telegram
bog'lanmagan (`SKIPPED`) yoki pochta rad etgan (`FAILED`) xabarni
foydalanuvchi boshqa hech qayerdan ko'rmaydi; faqat `SENT` ni
ko'rsatsak, ro'yxat aynan kerak bo'lgan paytda bo'sh bo'lardi.

`PLATFORM` enum qiymati saqlandi va endi ma'noli: "faqat ilovada,
yuborish kerak emas". ZAXIRA kanal sifatida ishlatilmaydi — push yo'q,
foydalanuvchi ilovani o'zi ochmaguncha xabarni ko'rmaydi.

### Ko'zdan kechirish (2026-09-20)

Qarzlar yopilgandan keyin kod ko'zdan kechirildi. **Uchta nuqson topildi,
uchchalasi ham shu sessiyada o'zim yozgan kodda.** Qarorlar: spec §4.13
(DG–DO).

1. **Eskalatsiya xotirasi noto'g'ri joyda edi.** "Xabar ketdimi?" savoliga
   javob faqat outbox `dedup_key` ida edi. Outbox — navbat, arxiv emas:
   tozalash kunida barcha eski kechikkan vazifa QAYTA eskalatsiya qilib,
   bir necha yuz xabar bir tikda ketardi. Yechim: `escalated_at` ustuni
   (0012). Yon foyda — so'rovni cheklash imkoni paydo bo'ldi (ustunsiz
   cheklov starvation berardi).

2. **Bir tranzaksiya, cheklovsiz so'rov.** Barcha kechikkan vazifa bitta
   tranzaksiyada ko'rilardi — kodning o'z qoidasiga
   (`notification_tasks` docstringi: "har birini alohida commit qiladi")
   teskari. Endi cheklangan partiya + qator-ba-qator commit +
   `SKIP LOCKED`.

3. **Foydalanuvchiga yolg'on maslahat.** Bildirishnoma ekrani
   `SKIPPED` qator uchun "Telegramga yuborilmadi — botni bog'lang"
   deb yozardi. `PLATFORM` qatori ham `SKIPPED` bo'ladi (yuborish
   kerak emas), ya'ni platforma xabari uchun bu MA'NOSIZ maslahat edi:
   foydalanuvchi botni bog'lab ham hech narsa o'zgarmasdi.

Yana ikkita kichik narsa: `unreadCount` o'lik kod edi (nav yorlig'iga
son qo'shildi — aks holda Telegramsiz foydalanuvchi yangi xabar borligini
bilmaydi), va `_escalate_overdue` izohi `ops/health` haqida YOLG'ON
da'vo qilardi (yetishmayotgan `escalation_stuck` maydoni qo'shildi).

Frontend manba qo'riqchisi uchun `scripts/check-guards.mjs` qo'shildi —
ikkala ilovaning `npm run build` ida ishlaydi va buzilganda nima
sinishini MATN bilan aytadi (sinab ko'rildi: EXIT=1).

### Brauzer sinovi (2026-09-20)

Stack lokal ko'tarilib, tizim HAQIQIY FOYDALANUVCHI sifatida brauzerda
bosib chiqildi. To'liq hisobot: `docs/brauzer-sinov-hisoboti.md`.
Qarorlar: spec §4.14 (DP–DX).

**Oltita nuqson topildi va HECH BIRI 250 testda tutilmagan edi.** Eng
og'irlari:

1. **`POST /requests/me` — 500.** `updated_at` (`onupdate=func.now()`)
   UPDATE dan keyin EXPIRED bo'ladi; FastAPI javobni sxemaga o'girayotganda
   SINXRON SELECT qiladi -> `MissingGreenlet`. `request_service` ning
   BESHTA yozuv yo'li zararlangan edi, ya'ni butun ariza funksiyasi —
   talaba ham, xodim ham. Mavjud testlar servisni to'g'ridan-to'g'ri
   chaqiradi va atributni async kontekstda o'qiydi, shuning uchun xatoni
   KO'RMAYDI. Regressiya testi HTTP orqali (`test_m23.py`).

2. **Parallel qoralama ochish — 500.** Poygani tutish uchun yozilgan
   `except IntegrityError` bloki O'ZI yiqilardi: `rollback()` obyektlarni
   expire qiladi, keyingi `student.id` esa sinxron lazy load.

3. **Talaba yozgan matn jim yo'qolardi** (asinxron qoralama javobi formani
   yozib yuborardi).

4. **Korxona sahifasi aralash tilda** (yorliqlar qattiq o'zbekcha,
   ogohlantirish tarjima qilinardi).

5. **Ops paneli xatolarni yashirardi**: SMTP sozlanmagan, 3 xabar har
   urinishda yiqiladi, panel "Hammasi joyida" deydi.

6. **Talabaga xom enum** (`SUBMITTED`, `NEEDS_REVIEW`) — kodning o'zida
   taqiqlangan naqsh ikki ekranda tushib qolgan.

Tuzatilmagan (qaror talab qiladi) va sinalmagan qismlar hisobotda
sanab o'tilgan.

**OPERATSION QAYD:** `test_m9` sxemani 0004 ga tushiradi, ya'ni
`notification_outbox` ustida EKSKLYUZIV qulf so'raydi. Worker ishlab
turgan bo'lsa (u qatorni `FOR UPDATE` bilan ushlaydi) migratsiya testi
QULFDA KUTIB QOLADI va butun to'plam osiladi. To'plamni ishga tushirishdan
oldin `docker compose stop worker beat` qilish kerak.

### Tuzatish rejasi bajarildi (2026-09-20)

`docs/tuzatish-rejasi.md` ning yetti bandi yopildi. Qarorlar: spec §4.15
(DY–EI). Testlar: `test_m24.py` (8 test).

Bajarish paytida rejada KO'RINMAGAN uchta tuzoq topildi va tuzatildi:
marshrut tartibi (`/me/draft/JOB` detal marshrutiga tushib 422 berardi);
yuborish tugmasining `!draftId` bloki (§6 tuzatishi arizani umuman
yubormas qilib qo'yardi); "botda boshlangan ariza" eslatmasining yolg'on
sharti.

Brauzerda tekshirilgan: `applied` belgisi sahifa yangilangandan keyin
saqlanadi; ariza sahifasini ochish **0 qator** yaratadi; bildirishnoma
tarjima qilinadi va til almashtirilganda yangi tilda ko'rinadi; Markdown
to'g'ri chiziladi.

### Oxirgi ochiq bandlar yopildi (2026-09-20)

**1. Fon saralashda foiz ko'rsatkichi.** Celery task endi `PROGRESS`
holatini yozadi (`done`/`total`), holat endpointi foizni SERVERDA
hisoblaydi, admin UI esa fon rejimidan foydalanib tugmada foizni
ko'rsatadi (`Saralash 40%`).

Yon foyda: `PENDING` ning ikki ma'nosi (qaror BV — "navbatda" yoki
"bunday task yo'q") `PROGRESS` kelgan zahoti YECHILADI.

Diqqat: UI ilgari SINXRON yo'ldan foydalanardi, ya'ni fon rejimi va
holat endpointi API'da bor bo'lsa ham HECH KIM ishlatmasdi. Endi UI fon
rejimida ishlaydi va nomzodlar ko'p bo'lganda HTTP timeout xavfi ham
yo'qoladi (qaror BU).

**2. Jadval tozalash.** `scripts/prune.py` — pastdagi runbook bo'limiga
qarang. Quruq ish STANDART; `status_events` ataylab tozalanmaydi.

### Ikkinchi brauzer sinovi (2026-09-20)

Birinchi aylanada sinalmagan oqimlar bosildi. **To'rtta nuqson**, bittasi
BLOKLOVCHI. Qarorlar: spec §4.17 (EU–FF). Hisobot:
`docs/brauzer-sinov-hisoboti.md` ("Ikkinchi aylana").

1. **Web orqali ro'yxatdan o'tgan talaba profilni TUGATA OLMASDI** 🔴 —
   onboarding formasi `employment_status` ni yubormasdi.
2. **Har qanday validatsiya xatosi `[object Object]`** 🔴 — bu aynan
   1-nuqsonni yashirgan edi.
3. **Korxona xatolari brauzerda xom JSON** 🟠.
4. **Navbatga olingan talabaga xabar ketmasdi** 🟠 — holbuki xabar
   "ko'rib chiqilgach aytamiz" deb va'da qiladi.

Tasdiqlangan: rozilikni bekor qilish korxona sahifasidan nomzodni
o'chiradi; dosye rozilik yo'qligida 409 beradi; havola rotatsiyasi eski
havolani 410 qiladi; natija qaydidagi ikki qo'riqchi ishlaydi; hisobot
o'tkazib yuborilgan bosqichni 0 deb ko'rsatadi; talaba xodimning ichki
izohini ko'rmaydi; ro'yxatdan o'tish oqimi to'liq ishlaydi.

### Yaxshilash takliflari (2026-09-20)

`docs/yaxshilash-takliflari.md` — 12 band, qiymat bo'yicha tartiblangan.
Har band shu sessiyada KO'RILGAN dalilga tayanadi; umumiy maslahat emas.

Eng yuqoridagi uchtasi: **CI yo'q** (hamma tekshiruv qo'lda), **bot
deyarli sinalmagan** (holbuki u asosiy kanal va servis qatlamidagi
500 lar unga ham tegardi), **kirish/ro'yxatdan o'tishda tezlik cheklovi
yo'q** (pochta bombardimoni mumkin).

To'rtta band SIZNING QARORINGIZNI talab qiladi: Telegramsiz talabaga
push (uch variant), ma'lumot olish/o'chirish huquqi, rozilik muddati,
va hisobot unumdorligini qachon o'lchash.

### Hali ochiq

- **`docs/deployment.md` va `security-checklist.md`** foydalanuvchi
  tomonidan o'chirilgan (2026-09-18). Yuqoridagi bo'limlar reja §15 talab
  qilgan ishga tushirish, worker/scheduler, rollback va tozalash
  ko'rsatmalarini qoplaydi; alohida fayl ATAYLAB yaratilmadi.

