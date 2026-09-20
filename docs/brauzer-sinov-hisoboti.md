# Brauzer sinovi hisoboti — 2026-09-20

Stack lokal ko'tarilib, tizim **haqiqiy foydalanuvchi sifatida** brauzerda
bosib chiqildi: talaba paneli, xodim paneli, rahbar paneli va korxona
havolasi.

## Qanday sinaldi

| Narsa | Qiymat |
|---|---|
| Backend | `docker compose` — db, redis, minio, api, worker, beat |
| API porti | **8010** (standart 8000 ni ISH loyihasining `django_web1` konteyneri band qilgan — unga tegilmadi) |
| Talaba ilovasi | `localhost:5173` (Vite dev) |
| Xodim ilovasi | `localhost:5174` (Vite dev) |
| Bot | **ishga tushirilmadi** — haqiqiy Telegram tokeni kerak |
| AI | `GEMINI_API_KEY` HAQIQIY: vakansiya embeddingi, CV tahlili va karyera maslahati HAQIQIY tashqi chaqiruv qildi (3-4 chaqiruv) |
| Foydalanuvchilar | Seed hisoblariga sinov paroli o'rnatildi (dev bazasi) |

Kanalga publish va SMTP ATAYLAB sozlanmagan: tashqi xabar yuborilmadi
(reja §14 talabi). Ikkalasining "sozlanmagan" yo'li tekshirildi.

## Topilgan nuqsonlar

### 1. `POST /requests/me` — 500. Butun ariza funksiyasi ishlamas edi 🔴

Talaba arizani yuborganda server 500 qaytardi, UI esa **"Xatolik yuz
berdi"** degan hech narsa aytmaydigan xabar ko'rsatdi.

**Sabab:** `updated_at` ustunida `onupdate=func.now()` bor — qiymatni
server hisoblaydi. UPDATE dan keyin SQLAlchemy uni EXPIRED deb belgilaydi
va keyingi murojaatda SELECT qiladi. Bu SELECT esa FastAPI javobni
`RequestOut` ga o'girayotganda, ya'ni SINXRON kodda sodir bo'ladi —
natijada `MissingGreenlet`.

**Qamrov:** `request_service` ning BESHTA yozuv yo'li: `save_draft`,
`submit`, `close`, `staff_review`, `assign_to_self`. Ya'ni talabaning
arizasi ham, xodimning ko'rib chiqishi ham.

**Nega 250 test tutmagan:** ular servisni TO'G'RIDAN-TO'G'RI chaqiradi va
maydonni async kontekstda o'qiydi — lazy load muvaffaqiyatli ishlaydi.
Xato faqat HTTP orqali, serializatsiya bosqichida chiqadi.

**Tuzatildi:** `_return_fresh()` yordamchisi (izoh bitta joyda) barcha
besh yo'lda. Regressiya testi **HTTP orqali** — `test_m23.py`. Tuzatish
qaytarilganda test yiqilishi tekshirildi.

### 2. Parallel qoralama ochish — 500 🔴

`POST /requests/me/draft/{type}` ni 5 marta parallel yuborish **uchta
500** qaytardi.

**Sabab:** kodda bu poyga uchun `except IntegrityError` handleri BOR edi
("Mavjudini qaytaramiz, 500 emas"), lekin handler O'ZI yiqilardi:
`await db.rollback()` sessiyadagi obyektlarni EXPIRE qiladi va keyingi
`student.id` murojaati sinxron lazy load bo'lib `MissingGreenlet` beradi.

**Nega bu kutilgan holat, chekka emas:** React dev rejimi `useEffect` ni
ikki marta chaqiradi; talaba turni tez almashtirsa; reja §6 talab qilgan
"bot va web bir vaqtda" holati.

**Tuzatildi:** identifikator rollbackdan OLDIN o'qiladi. HTTP orqali
8 parallel so'rov — hammasi 200, bitta qoralama.

### 3. Talaba yozgan matn JIM yo'qoladi 🟠

Talaba ariza turini almashtirib, darhol yozishga kirishsa — server
qoralamasi kelganda yozgani **iz qoldirmay o'chadi**. Brauzerda
takrorlandi: "MEN YOZGAN MATN" yo'qoldi, xato ham, ogohlantirish ham yo'q.

**Tuzatildi:** `dirtyRef` — foydalanuvchi tegsa server javobi formani
yozib yubormaydi. `useState` EMAS, `useRef`: state bo'lsa effekt
yopilmasi eski qiymatni ko'rardi. Tur o'zgarganda ref tozalanadi.

### 4. Korxona sahifasi ARALASH TILDA 🟠

Jadval yorliqlari qattiq o'zbekcha, ogohlantirish esa `Accept-Language`
bo'yicha tarjima qilinardi. Inglizcha brauzerda: o'zbekcha jadval +
inglizcha ogohlantirish. Bu TASHQI yuz — korxona uchun "tizim buzuq"
degan taassurot.

**Tuzatildi:** sahifadagi barcha matn (`employer.field.*`, hujjatlar
bloki, tugma, "havola muddati") tarjimaga o'tdi; `<html lang>` ham
dinamik.

### 5. Ops paneli xatolarni YASHIRARDI 🟠

SMTP sozlanmagan, 3 xabar har urinishda yiqilib turadi — panel esa
**"✅ Hammasi joyida"** deydi va sababni ko'rsatmaydi. Chunki
`recent_errors` faqat `FAILED`/`SKIPPED` ni olardi: bu qatorlar
`FAILED` ham emas (urinishlar tugamagan), `stuck` ham emas (bir soat
o'tmagan).

**Tuzatildi:** shart `last_error IS NOT NULL` ga o'zgardi — soddaroq
ham, chunki `FAILED`/`SKIPPED` da `last_error` har doim bor. Endi panel
"Oxirgi xatolar" ostida "SMTP sozlanmagan (SMTP_HOST bo'sh)" ni urinish
soni bilan ko'rsatadi. `needs_attention` soniga QO'SHILMADI — bitta
o'tkinchi xato uchun signal shovqin bo'lardi.

### 6. Talabaga XOM ENUM ko'rinadi 🟡

`Requests.tsx` da `SUBMITTED`, `Documents.tsx` da `NEEDS_REVIEW`.
Kodning O'ZIDA bu qoida yozilgan (`Applications.tsx`: "xom enum talabaga
hech qanday aniq ma'no bermaydi"), lekin ikki ekranda tushib qolgan.

**Tuzatildi:** `request.status.*` va `doc.status.*` kalitlari (3 til).

## Tuzatilmagan — keyin BAJARILDI

Bu bandlar hisobot yozilganda qaror talab qilardi. Ular
`docs/tuzatish-rejasi.md` ga chiqarildi va **hammasi bajarildi**
(qarorlar: spec §4.15). Quyida nima qilingani:

| Band | Nima qilindi |
|---|---|
| Bildirishnomadagi xom tur "(JOB)" | Payloadda i18n KALITI (`@request.type.JOB`); `render()` uni O'QISH paytida tarjima qiladi. Qaror DA saqlandi: til almashtirilgach xabar yangi tilda ko'rinadi (brauzerda tekshirildi) |
| Yordamchi javobi xom Markdown | Minimal renderer (`Markdown.tsx`): React elementlari, `dangerouslySetInnerHTML` YO'Q. Javob shakli promptda ham cheklandi |
| Xato xabari tugmadan uzoqda | Qator darajasidagi `rowErr` |
| Korxona havolasi nisbiy yo'l | Server `PUBLIC_BASE_URL` bilan TO'LIQ URL qaytaradi + "nusxa olish" tugmasi |
| Talaba ariza berganini bilmaydi | `JobOut.applied` — server hisoblaydi (bitta so'rov). Brauzerda tekshirildi: sahifa yangilangandan keyin ham "Topshirildi" |
| Sahifani ochish qoralama yaratadi | Web endi `GET` ishlatadi (yaratmaydi); bot `POST` da qoladi. Brauzerda tekshirildi: sahifa ochildi, **0 qator** yaratildi |
| Yuridik nom ko'rinmaydi | Korxona qatorida chiziladi |

## Ishlagan oqimlar (uchdan-uchiga)

Korxona yaratish → ommaviy vakansiya → talaba lentasi (yopiq vakansiya
CHIQMADI) → ariza → rozilik → nomzod ro'yxati → talabani qo'shish
("rozilik bor" deb tanildi) → korxonaga taqdim etish → korxona havolasi →
korxona sahifasi (faqat rozilik berilgan maydonlar) → qiziqish bildirish →
**xodimga ilova ichida bildirishnoma** (nav'da "(1)" soni bilan).

Shuningdek: hujjat yuklash → verifikatsiya worker'i (haqiqiy Gemini,
ATS 10 → `NEEDS_REVIEW`) → xodimning audit navbati; hisobotlar (konversiya
sonlari haqiqatga mos); katalog boshqaruvi (rahbar); ops paneli; ruxsat
matritsasi (officer'da Katalog/Ops YO'Q, rahbarda Nomzod ro'yxatlari
YO'Q).

## Sinalmagan

- **Bot oqimlari** — haqiqiy Telegram tokeni kerak.
- **Kanalga muvaffaqiyatli publish** — haqiqiy kanal va post yuborish kerak
  bo'lardi (sozlanmagan yo'l tekshirildi: 503).
- **Pochta yetkazish** — SMTP sozlanmagan (bu aynan 5-nuqsonni ochdi).
- **AI saralash (shortlist)** — har nomzod uchun LLM chaqirig'i; bitta
  vakansiyada 3 talaba bo'lgani uchun foyda kam, xarajat esa haqiqiy.
- **Rozilikni bekor qilish va uning korxona sahifasiga ta'siri** — testlarda
  bor (`test_m16`), brauzerda bosilmadi.
