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

## Tuzatilmagan — qaror kerak

| Narsa | Nega tuzatilmadi |
|---|---|
| **Bildirishnoma matnidagi xom tur**: "Arizangiz qabul qilindi **(JOB)**" | Payload outboxda saqlanadi va yetkazish/o'qish PAYTIDA renderlanadi (qaror DA). Tarjimani enqueue paytida yozib qo'yish tilni MUZLATADI. Variantlar: (a) matndan turni olib tashlash, (b) har tur uchun alohida shablon, (c) render paytida payload qiymatini tarjima qilish. Bu dizayn qarori — o'zim tanlamadim |
| **Karyera maslahati javobi xom Markdown** bilan chiqadi (`**qalin**`, `* ro'yxat`) | Markdown renderi yangi bog'liqlik (`react-markdown`) yoki qo'lda parser talab qiladi. Javob O'QILADI, lekin yulduzchalar ko'rinadi |
| **Xato xabari tugmadan uzoqda**: vakansiya ro'yxatida "Kanalga joylash" bosilsa, 503 xabari YUQORIDAGI yaratish formasida chiqadi | Uzun ro'yxatda xodim xabarni umuman ko'rmaydi. To'g'ri yechim — xato holatini qator darajasiga tushirish (`Record<jobId, string>`), ya'ni kichik refaktor |
| **Korxona havolasi NISBIY yo'l** bo'lib ko'rsatiladi (`/api/v1/employer/...`) | Xodim uni korxonaga yuborishi kerak, lekin hostni o'zi qo'shishi kerak. `PUBLIC_BASE_URL` bilan to'liq URL ko'rsatish kerak |
| **Talaba ariza bergan vakansiyani BILMAYDI** — sahifa yangilangandan keyin tugma yana "Ariza topshirish" deb turadi, faqat bosganda 409 chiqadi | `JobOut` da "ariza berilgan" belgisi yo'q. Qo'shish sxema + so'rov o'zgarishini talab qiladi |
| **Talaba sahifani ochishning O'ZI qoralama yaratadi** — har tur uchun bittadan, "Mening arizalarim" ro'yxati talaba yaratmagan yozuvlar bilan to'ladi | Bot bilan qoralama ulashish ATAYLAB shunday (reja §6). Lekin UI'da qoralamalarni yashirish yoki "qoralama" bo'limiga ajratish kerak bo'lishi mumkin |
| **Korxona nomining yuridik nomi** (`legal_name`) forma orqali kiritiladi, lekin hech qayerda KO'RSATILMAYDI | Xodim kiritgan ma'lumotni qayta ko'rmaydi |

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
