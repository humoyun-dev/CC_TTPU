# Tuzatish rejasi — brauzer sinovidan qolgan bandlar

> **HOLAT: BARCHA YETTI BAND BAJARILDI (2026-09-20).**
> Qarorlar: spec §4.15 (DY–EI). Testlar: `backend/tests/test_m24.py`.
> Tanlangan variantlar: §1 uchun **(c)** i18n kaliti, §2 uchun **(b)**
> minimal renderer.
>
> Bajarish paytida rejada KO'RINMAGAN uchta tuzoq topildi (marshrut
> tartibi â 422; yuborish tugmasining `draftId` bloki; "botda
> boshlangan" eslatmasining yolg'on sharti) — ular ham tuzatildi, spec
> §4.15 da yozilgan.

Manba: `docs/brauzer-sinov-hisoboti.md` ning "Tuzatilmagan — qaror kerak"
bo'limi. Tartib QIYMAT bo'yicha: avval foydalanuvchi har kuni ko'radigan
narsalar, keyin ichki tartib.

Har band uchun: **nima**, **qayerda**, **qanday**, **test**, **hajm**.
`⚠ QAROR` belgisi — sizning tanlovingiz kerak.

---

## 1. Bildirishnoma matnidagi xom enum — "Arizangiz qabul qilindi **(JOB)**"

**Muammo.** `payload={"type": request.type.value}` va shablon `{type}` ni
o'rniga qo'yadi. Talaba `(JOB)` deb ko'radi. Xuddi shu kasallik
`notify.followup_overdue` da ham bor (`{stage}` -> `CONTACT`).

**Nega darhol tuzatilmadi.** Payload outboxda SAQLANADI va matn
yetkazish/o'qish PAYTIDA renderlanadi (qaror DA: foydalanuvchining
HOZIRGI tilida). Tarjimani `enqueue` paytida yozib qo'yish tilni
MUZLATADI — talaba tilini o'zgartirsa eski xabar eski tilda qoladi.

### ⚠ QAROR: uch variant

**(a) Matndan turni olib tashlash.** `"Arizangiz qabul qilindi. Ko'rib
chiqilgach xabar beramiz."`
Hajm: 9 kalit tahriri. Yo'qotish: bir talabada uch tur bo'lishi mumkin va
qaysi biri haqida ekani bilinmaydi.

**(b) Har tur uchun alohida shablon.** `notify.request_submitted.JOB` ...
Hajm: 3 xabar × 3 tur × 3 til = 27 kalit. Takrorlanish ko'p, yangi tur
qo'shilsa 9 kalit qo'shiladi.

**(c) Payloadda i18n KALITI (tavsiya etaman).**
`payload={"type": "@request.type.JOB"}` va `outbox_service.render()`
`@` bilan boshlangan qiymatni o'sha tilda tarjima qiladi.
- Qaror DA saqlanadi: tarjima RENDER paytida, o'qiyotgan odam tilida.
- Bir marta yozilib, enum ko'taradigan BARCHA payloadni yopadi
  (`{stage}`, kelajakdagilar ham).
- `@` konvensiyasi bir oz "sehrli" — shuning uchun `render()` docstringida
  aytiladi va test bilan qulflanadi.

**Qayerda:** `app/services/outbox_service.py` (`render` — 6 qator),
`request_service._notify_student`, `followup_tasks._escalate_overdue`,
locale: `request.type.*` + `followup.stage.*` (6 kalit × 3 til).

**Test:** `render("...", lang, {"type": "@request.type.JOB"})` uchta tilda
uchta xil matn beradi; `@` siz qiymat O'ZGARMAY qoladi; mavjud bo'lmagan
kalit `None` qaytaradi (hozirgi xatti-harakat buzilmaydi).

**Hajm:** 3 fayl + 18 locale kalit + 1 test.

---

## 2. Karyera maslahati javobi xom Markdown bilan chiqadi

**Muammo.** Gemini `**qalin**`, `* ro'yxat`, `### sarlavha` qaytaradi;
UI oddiy matn sifatida chizadi. Talaba har javobda yulduzchalarni ko'radi.

### ⚠ QAROR: ikki variant

**(a) `react-markdown` + `rehype-sanitize`.** To'liq, lekin IKKI yangi
bog'liqlik va bundle o'sishi. Loyihada markdown kutubxonasi YO'Q.

**(b) Minimal renderer (tavsiya etaman).** Gemini haqiqatda chiqaradigan
to'plam: `**qalin**`, `* `/`- ` ro'yxat, `### ` sarlavha, bo'sh qatorli
paragraf. ~40 qator, **React elementlari** qurib (HTML satri EMAS), ya'ni
`dangerouslySetInnerHTML` umuman ishlatilmaydi — XSS yuzasi tug'ilmaydi.
Tanilmagan sintaksis O'Z HOLIDA ko'rinadi (buzilmaydi).

Qo'shimcha (ikkalasiga ham tegishli, 1 qator): tizim promptiga "qisqa
paragraf, chuqur ichma-ich ro'yxat ishlatma" qo'shish — javob shaklini
barqarorlashtiradi.

**Qayerda:** `student/src/pages/Assistant.tsx` + yangi
`student/src/components/Markdown.tsx`.

**Test:** `scripts/check-guards.mjs` ga shart — `Assistant.tsx` xom
`{msg.content}` chizmasligi; renderer uchun kichik self-check
(`**a**` -> `<strong>`, `* a` -> `<li>`).

**Hajm:** 2 fayl (1 yangi) + 1 qo'riqchi.

---

## 3. Talaba ariza bergan vakansiyani BILMAYDI

**Muammo.** Sahifa yangilangandan keyin tugma yana "Ariza topshirish" deb
turadi; talaba bosadi va 409 oladi. `applied` holati faqat brauzer
xotirasida.

**Yechim.** `JobOut` ga `applied: bool = False` maydoni. `list_active`
`student` oladi va korrelyatsiyalangan `EXISTS` bilan bitta so'rovda
belgilaydi (N+1 yo'q). `GET /jobs/{id}` ham shu maydonni beradi.

Sxema qo'riqchisiga zid EMAS: `FORBIDDEN_FOR_STUDENT` vakansiyaning
YASHIRIN xossalari haqida (`visibility`, `owner_id`), `applied` esa
KO'RUVCHINING o'z holati.

**Qayerda:** `app/schemas/job.py`, `job_service.list_active`,
`endpoints/jobs.py`, `student/src/pages/Jobs.tsx` (server qiymatidan
boshlanadi).

**Test:** ariza bergandan keyin `GET /jobs` da `applied=true`; BOSHQA
talabada `false` (egalik bo'yicha ajratilishi — IDOR emasligi).

**Hajm:** 4 fayl + 1 test.

---

## 4. Xato xabari tugmadan uzoqda (xodim paneli)

**Muammo.** Ro'yxatdagi "Kanalga joylash" bosilganda 503 xabari YUQORIDAGI
"Yangi vakansiya" formasida chiqadi. Uzun ro'yxatda xodim uni umuman
ko'rmaydi — tugma "ishlamayapti" deb o'ylaydi.

**Yechim.** Qator darajasidagi xato holati:
`const [rowErr, setRowErr] = useState<Record<string, string>>({})`,
xabar o'sha qator ostida chiziladi; qayta bosilganda tozalanadi. Formaning
`err` i o'z joyida qoladi.

**Qayerda:** `admin/src/pages/Jobs.tsx`.

**Test:** `check-guards.mjs` ga shart — `publish` funksiyasi `setErr`
emas, `setRowErr` ishlatishi (holat qayta aralashib ketmasligi uchun).

**Hajm:** 1 fayl + 1 qo'riqchi.

---

## 5. Korxona havolasi NISBIY yo'l bo'lib ko'rsatiladi

**Muammo.** UI `/api/v1/employer/<token>` ni ko'rsatadi. Xodim uni
korxonaga yuborishi kerak, lekin hostni O'ZI qo'shishi kerak — xato
qilish oson va bu bir martalik token.

**Yechim.** `LinkIssuedOut` ga `url: str` (absolyut) — SERVER quradi,
`settings.PUBLIC_BASE_URL` dan. Frontend taxmin qilmasligi kerak: admin
paneli API bilan BOSHQA originda ishlaydi, ya'ni `window.location.origin`
xato bo'ladi. `url_path` nomi to'g'ri (u haqiqatan yo'l) — qoladi.

UI: absolyut havola + "nusxa olish" tugmasi.

**Qayerda:** `app/schemas/employer.py`, `endpoints/lists.py` (yoki
`employer_link_service.issue` chaqiruv joyi), `admin/src/pages/Lists.tsx`.

**Test:** javobdagi `url` `PUBLIC_BASE_URL` bilan boshlanadi va tokenni
o'z ichiga oladi; `PUBLIC_BASE_URL` bo'sh bo'lsa nima bo'lishi ham
qulflanadi (hozir u standart qiymatli, ya'ni bo'sh bo'lmaydi).

**Hajm:** 3 fayl + 1 test.

---

## 6. Sahifani ochishning O'ZI qoralama yaratadi

**Muammo.** `Requests.tsx` ochilganda `POST /requests/me/draft/{type}`
chaqiriladi va DB'ga qator YOZILADI. Tur almashtirilsa yana bittasi.
Natija: talaba yaratmagan uchta `DRAFT` "Mening arizalarim" da turadi
(brauzerda aynan shu holat chiqdi), va har sahifa ko'rishda INSERT bo'ladi.

**Yechim.** "O'QISH YOZMASIN" qoidasi:
- `GET /requests/me/draft/{type}` — mavjud qoralamani qaytaradi, YO'Q bo'lsa
  bo'sh javob (yaratmaydi). Bot davomiyligi SAQLANADI: botda boshlangan
  qoralama bor bo'lsa u qaytadi.
- Qoralama BIRINCHI TAHRIRDA yaratiladi (`PATCH` ichida `get_or_create`)
  yoki `submit` da (u allaqachon shunday qiladi).
- `POST .../draft/{type}` ATAYLAB qoldiriladi (bot uni bilib turib
  chaqiradi) — lekin web endi uni ishlatmaydi.

**Nega arziydi.** Ikki foyda: talabaning ro'yxati toza bo'ladi VA har
sahifa ko'rishdagi keraksiz yozuv yo'qoladi. Hozirgi xatti-harakat
"o'qish so'rovi DB'ga yozadi" degan naqsh — u kelajakda ham muammo beradi
(masalan keshlash yoki idempotentlik masalasida).

**Chegara (TEKSHIRILDI).** Bot AYNAN shu endpointni chaqiradi:
`app/bot/api_client.py:179` — `POST /requests/me/draft/{req_type}`.
Ya'ni endpoint OLIB TASHLANMAYDI, faqat web boshqa yo'lga o'tadi:

- `POST` qoladi va bot uni ishlatishda davom etadi (botda talaba anketani
  ATAYLAB boshlaydi — "o'qish" emas, "yozishni boshlash");
- web uchun `GET` qo'shiladi (yaratmaydi).

Shu sababli bot kodiga TEGILMAYDI va bu bandning xavfi kutilganidan
kichik.

**Qayerda:** `endpoints/requests.py` (yangi `GET`), `request_service`
(`find_open_draft`), `student/src/pages/Requests.tsx`,
`student/src/lib/api.ts`.

**Test:** `GET` qoralama YARATMAYDI (jadval soni o'zgarmaydi); botda
yaratilgan qoralama `GET` da QAYTADI; `PATCH` qoralamasiz chaqirilsa
yaratadi.

**Hajm:** 4 fayl + 1 test. Eng katta band.

---

## 7. Korxonaning yuridik nomi hech qayerda ko'rinmaydi

**Muammo.** `legal_name` formada so'raladi, bazada saqlanadi, lekin
ro'yxatda ham, boshqa joyda ham CHIZILMAYDI. Xodim kiritgan ma'lumotni
qayta ko'rmaydi.

**Yechim.** Korxona qatorida nom ostida kichik matn bilan ko'rsatish
(bo'sh bo'lsa chizilmaydi).

**Qayerda (TEKSHIRILDI):** `legal_name` `Company` tipida ham, formada ham
BOR (`api.ts:595`) — faqat ro'yxat qatorida chizilmaydi. Ya'ni BITTA fayl:
`admin/src/pages/Companies.tsx`.

**Hajm:** 1-2 fayl. Eng kichik band.

---

## Tavsiya etilgan tartib

| # | Band | Nega shu tartibda |
|---|---|---|
| 1 | §1 bildirishnoma enumi | Har xabarda ko'rinadi; mexanizm bir marta yozilib boshqa joylarni ham yopadi |
| 2 | §2 Markdown | Har AI javobida ko'rinadi |
| 3 | §3 `applied` belgisi | Talabani 409 xatosidan qutqaradi |
| 4 | §7 yuridik nom | Bir necha qator — yo'l-yo'lakay |
| 5 | §4 xato joylashuvi | Xodim ishiga xalaqit beradi |
| 6 | §5 absolyut havola | Xodim ishiga xalaqit beradi |
| 7 | §6 qoralama semantikasi | Eng katta band — oxirida, alohida commit (bot kodiga TEGMAYDI, yuqoridagi tekshiruvga qarang) |

Har band ALOHIDA commit. §1–§5 va §7 bir seansda bajarilishi mumkin; §6
(qoralama) alohida commit — u endpoint semantikasiga tegadi.

## Bularga TEGILMAYDI (ataylab)

- **Xodim panelidagi xom enumlar** (`SUBMITTED`, `INTERNAL`, `SHARED`).
  Xodim tizim bilan har kuni ishlaydi va filtr menyulari ham shu
  qiymatlarni ishlatadi; tarjima qilish holat nomini IKKI xil qilib
  qo'yardi. Qoida talabaga tegishli edi.
- **Hujjat auditidagi xom JSON.** Bu ATAYLAB: tekshiruvchi model NIMA
  chiqarganini aynan ko'rishi kerak.

## Bu rejaga KIRMAGAN, lekin ochiq qolgan

`docs/implementation-progress.md` "Hali ochiq" bo'limidan:
fon saralashda foiz ko'rsatkichi; cheksiz o'sadigan jadvallar uchun
tozalash ishi; reja §15 1-bandi (push va PR).
