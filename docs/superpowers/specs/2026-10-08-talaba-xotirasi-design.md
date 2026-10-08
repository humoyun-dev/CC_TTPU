# Talaba xotirasi — dizayn

> Sana: 2026-10-08 · Qaror: **LF** (amalga oshirilgach `docs/employment-crm-spec.md` §4 ga yoziladi)
> · Oldingi qadam: qaror LE (bilim bazasi) — egasi so'ragan RAG ning 2-qismi

## 1. Maqsad

Egasi (2026-10-08): "RAG tizimi ham qo'sh, eslab qolsin" — 2-qism: karyera yordamchisi har talabani
taniydi va oldingi suhbatlarni eslaydi; har safar butun tarixni qayta yubormaydi (arzonroq, shaxsiy).

Hozir: `career` chatiga talaba haqida HECH NARSA ketmaydi (maslahat umumiy); web tarixi sahifa
yangilansa yo'qoladi, bot tarixi 7 kun Redis'da (`/stop` o'chiradi); har xabarda oxirgi 16 xabar
qayta yuboriladi.

Egasi javoblari:

| Savol | Javob |
|---|---|
| Nimani eslab qolsin | talaba profili va CV konteksti + uzoq muddatli xulosa (to'liq suhbat tarixi va talabaga ko'rsatish/o'chirish — YO'Q) |
| Xulosani kim ko'radi | yordamchi va koordinator (talaba profili sahifasida) |
| Yondashuv | A: AI'siz profil konteksti + har 3 xabarda fonda yangilanadigan TUZILGAN xulosa |

**Muvaffaqiyat mezoni:** talaba ertasi kuni yoki boshqa kanaldan (web ↔ bot) yozsa, yordamchi uning
maqsadi va oldingi maslahatlarni biladi; maslahat talabaning yo'nalishi, ko'nikmalari va CV'siga
moslashadi; profilda yo'q tajriba nisbat berilmaydi; AI'ga ism/telefon/talaba ID ketmaydi;
uzun suhbatda har xabar narxi kamayadi.

## 2. Ma'lumotlar modeli (migratsiya 0028)

`student_memories` — har talabaga bitta qator:

| Ustun | Izoh |
|---|---|
| `student_id` UUID PK, FK `students(id) ON DELETE CASCADE` | |
| `summary` JSONB NOT NULL DEFAULT `{}` | kalitlar: `goals`, `interests`, `concerns`, `advice_given`, `next_steps` — har biri `list[str]`, ko'pi bilan 5 band, band ≤ 160 belgi |
| `pending_turns` INTEGER NOT NULL DEFAULT 0 | buferdagi talaba xabarlari |
| `pending_messages` JSONB NOT NULL DEFAULT `[]` | xulosaga HALI kirmagan xabarlar (≤16, `scrub_text`, ≤1000 belgi); muvaffaqiyatli yangilanishda qamralgan qismi o'chadi; xodimga ko'rinmaydi |
| `summarized_at` TIMESTAMPTZ | oxirgi muvaffaqiyatli xulosa |
| `created_at`, `updated_at` | |

To'liq suhbat SAQLANMAYDI — faqat xulosaga hali kirmagan kichik bufer (review, 2026-10-08: busiz suhbat
oxiridagi 1–2 xabar hech qachon xulosaga kirmasdi). Har yangilanish eski xulosani almashtiradi.

## 3. Xulosani yangilash

1. `assistant_service.chat` — faqat `career` rejimi va foydalanuvchining `Student` profili bo'lsa:
   so'rov tranzaksiyasida `pending_turns += 1` (qator yo'q bo'lsa yaratiladi).
2. `pending_turns >= MEMORY_EVERY` (3) bo'lsa — 0 ga qaytariladi va COMMIT'dan keyin
   (`run_after_commit`) `memory_tasks.update_memory(student_id, turns)` navbatga (`default`);
   `turns` — oxirgi 8 xabar (javob ham qo'shilgan), faqat rol va matn. `.delay` xatosi chatni
   to'xtatmaydi (log).
3. Vazifa: eski xulosani o'qiydi → yengil zanjir (`chat`, qaror LD) — eski xulosa + yangi
   xabarlar → yangilangan JSON (takrorlarni birlashtirish, eskirganini olib tashlash). Javob
   `coverage_service._parse` naqshida ajratiladi (`{` … `}`); har band `scrub_text` dan o'tadi
   (telefon, email, pasport), uzunlik va son chegaralanadi, bo'sh bandlar tashlanadi.
   Natija `FOR UPDATE` bilan YOZILADI — AI chaqiruvi davomida qator bloklanmaydi (aks holda
   talabaning keyingi chat so'rovi kutib qolardi; amalga oshirishda aniqlashtirildi).
4. AI xatosi yoki buzuq JSON → eski xulosa o'zgarmaydi (log); hisoblagich allaqachon 0 — keyingi
   3 xabarda yana uriniladi.

Web va bot bitta `/assistant/chat` dan o'tadi — xotira kanallararo umumiy. Sinov suhbati
(`interview`) xulosaga kirmaydi. Yangi modul `get_ai_provider` ni import qiladi →
`tests/conftest.py::AI_CALL_SITES`.

## 4. Chatdagi kontekst

`career` system prompt: `CAREER_SYSTEM` + **TALABA HAQIDA** + **OLDINGI SUHBATLAR XULOSASI** +
**MANBALAR** (LE, o'zgarmaydi).

**TALABA HAQIDA** — bazadan, AI'siz, anonim (`mask_student_profile` + qo'shimchalar):
yo'nalish (katalog nomi), kurs (`academic.course_of`), bitiruv yili, GPA, bandlik holati (oxirgi
`EmploymentSurvey`), tasdiqlangan va o'zi aytgan ko'nikmalar alohida, tillar (kod + CEFR), loyihalar
(sarlavha + ko'nikmalar), CV (oxirgi `RESUME_CV`: ATS bali, ko'nikmalar, `scrub_text` qilingan
xulosa), ochiq arizalar (turi + holati), nomzodliklar (lavozim + bosqich, korxona nomisiz).
Ism, familiya, telefon, email, talaba ID, tug'ilgan sana — YO'Q. Qoida: maslahatni shu ma'lumotga
moslang; bu yerda yo'q tajriba/ko'nikmani talabaga nisbat bermang (JK–JS bilan bir xil).

**OLDINGI SUHBATLAR XULOSASI** — xulosa bo'sh bo'lmasa, maydonlar ro'yxat bo'lib.

**Tarix oynasi:** xulosa bor bo'lsa oxirgi `MEMORY_WINDOW` (6) xabar; yo'q bo'lsa avvalgidek
`CHAT_HISTORY_LIMIT * 2` (16). Xulosa har 3 talaba xabarida yangilangani uchun oraliqda tushib
qoladigan xabar yo'q.

**Talabaga ogohlantirish** (uz/ru/en, KS ohangi): web chatining bo'sh holatida va botda
"Karyera maslahati" ochilganda — suhbatning qisqa xulosasi saqlanadi va Karyera markazi
koordinatoriga ko'rinadi; shaxsiy ma'lumot yozmaslik so'raladi.

## 5. Koordinator ko'rinishi

`GET /admin/students/{id}` (`StaffStudentProfile`, ruxsat `CANDIDATE_READ`) → `assistant_memory`:
5 maydon + `summarized_at`, yoki `null`. Admin "Talaba profili" sahifasida faqat o'qiladigan
"Yordamchi xulosasi" kartasi (uz/ru/en); bo'sh bo'lsa "Talaba hali yordamchi bilan suhbatlashmagan".
Talabaning o'z endpointlarida xulosa YO'Q.

## 6. Sozlamalar

`MEMORY_EVERY = 3`, `MEMORY_WINDOW = 6` — koddagi konstantalar (birga o'zgaradi: oyna ≥ 2 × har-N
bo'lishi shart, aks holda xabar tushib qoladi). Band chegaralari ham konstanta.

## 7. Xarajat

Profil + xulosa ≈ 600–900 token qo'shadi; oyna 16 → 6 ≈ 10 xabarni olib tashlaydi; har 3 xabarda
1 ta yengil model chaqiruvi (~1k token). Uzun suhbatda arzonroq, qisqada deyarli teng.

## 8. Testlar (haqiqiy AI yo'q)

- Profil bloki: ism, telefon, talaba ID, korxona nomi YO'Q; yo'nalish, ko'nikmalar, CV, arizalar BOR.
- Oyna: xulosa bor → 6, yo'q → 16.
- Hisoblagich: 3-xabarda vazifa navbatga (oxirgi 8 xabar), 0 ga qaytadi; `interview` va talabasiz
  foydalanuvchi hisoblanmaydi.
- Vazifa: birlashtiradi; chegaralar; telefon/email tozalanadi; buzuq JSON va AI xatosida eski xulosa qoladi.
- Ko'rinish: koordinator profilda ko'radi; talaba endpointida yo'q; talaba 403.
- Ogohlantirish uch tilda (paritet + KS testlari).
- CI: migratsiya aylanmasi, ikkala frontend build.
- Jonli (dev, haqiqiy kalit): 6–7 xabarli suhbat → xulosa paydo bo'ladi → keyingi javob talaba
  maqsadini hisobga oladi.

## 9. Doiradan tashqari

To'liq suhbat tarixini saqlash; talabaga xulosani ko'rsatish/o'chirish; xulosani bilim bazasi kabi
vektorlash; sinov suhbati xulosasi.
