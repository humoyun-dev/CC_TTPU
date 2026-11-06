# Majburiy amaliyot — qaror LO

> Talaba universitet belgilagan majburiy amaliyot soatini (masalan, 1-kurs — 20 soat) o'zi
> topgan kompaniyada **mustaqil** o'taydi. Soatni xodim emas, **tizim** yozadi: talaba botda
> Telegram **jonli joylashuv** ulashadi, ofis nuqtasidan **150 m** radius ichida turgan vaqti
> avtomatik hisoblanadi. Mavjud bandlik arizasi (`employment_requests`, tur `INTERNSHIP`) va
> korxonalar reestri (`companies`) bilan bog'liq emas — faqat yangi jadvallar (migratsiya 0029).

Manba: eski `ttpu_crm` loyihasidagi `practice` moduli (2026-10-30), CC_TTPU arxitekturasiga
ko'chirilgan.

## 1. Egasining qarorlari (2026-10-30)

- **Xodim nazorat qilmaydi** — ariza, kompaniya va soat to'liq avtomatik. Xodim faqat normani
  belgilaydi va kuzatadi; soatni, kompaniyani yoki ofis nuqtasini qo'lda o'zgartirish yo'li yo'q.
- **Radius 150 m, sessiya kamida 60 daqiqa, kuniga ko'pi bilan 4 soat (0.5 shtat).**
- Talaba STIR yuboradi — tizim kompaniyani reestrdan o'zi topadi (pullik KYB provayder);
  topilmasa nom, manzil, telefon va joylashuv talabadan so'raladi.
- Faqat jonli joylashuv; oddiy va boshqa chatdan uzatilgan joylashuv rad etiladi.

## 2. Oqim

```
Bot menyusi → 📍 Majburiy amaliyot → GET /practice/status
  ├─ norma yo'q    → "kursingiz uchun belgilanmagan"
  ├─ ariza yo'q    → norma ma'lumoti + [Ariza berish]
  │     → joylashuv roziligi → STIR → POST /practice/company/lookup
  │         ├─ topildi   → kompaniya kartasi → [Ha] → POST /practice/apply
  │         └─ topilmadi → nom → manzil → telefon (ixtiyoriy) → POST /practice/apply
  │     → ofis joylashuvi → POST /practice/site → ACTIVE (xodim tasdig'isiz)
  ├─ ACTIVE        → progress (▓▓▓░░ 12/20 · bugun 2s/4s) + [Qanday boshlash] [Ofis nuqtasini o'zgartirish]
  └─ COMPLETED / FAILED
Jonli joylashuvning har yangilanishi (message + edited_message) → POST /practice/ping
```

Bot endpointlari **faqat bot tokeni** bilan (`require_bot_service`): talaba JWT bilan
o'zi nuqta va vaqt yuborib soat "to'ldira" olmasin. Ping vaqti — Telegram server vaqti.
Menyu faqat reestr bo'yicha tasdiqlangan talabaga (`VerifiedOnly`), ariza ham
`require_verified` dan o'tadi.

## 3. Hisoblash qoidalari (`services/practice_engine.py`)

| Qoida | Qiymat |
|---|---|
| Kun chegarasi | Asia/Tashkent (`academic.TZ`) |
| Sessiya minimumi | normada, standart 60 daq — qisqa sessiya 0 |
| Kunlik maksimum | normada, standart 4 soat — yetganda sessiya `daily_cap` bilan yopiladi |
| Grace | `PRACTICE_GRACE_MIN=5` — hududdan chiqqach qaytish uchun |
| Signal uzilishi | `PRACTICE_SIGNAL_GAP_MIN=15` — ping kelmasa sessiya yopiladi |
| Aniqlik | `PRACTICE_MAX_ACCURACY_M=100` — undan yomoni hisobga olinmaydi |

Hisobga faqat oxirgi "ichida" ping'gacha bo'lgan vaqt kiradi. Sessiya yopilish sabablari:
`left_zone, live_stopped, signal_lost, daily_cap, window_end, day_end, completed, period_end`.
Ish vaqti oynasi normada ixtiyoriy. Har o'zgarish `student_practices` qatorini `FOR UPDATE`
bilan qulflaydi.

Celery beat `practice-sweep` (`PRACTICE_SWEEP_SECONDS=60`): ping kelmay qolgan sessiyalarni
yopadi va talabaga **outbox** orqali xabar qo'yadi, davri tugaganlarni `failed` qiladi,
yuridik manzillarni geokodlaydi, 30 kundan eski xom ping'larni o'chiradi.

Qo'shimcha qoidalar (mustaqil ko'rib chiqishdan keyin, 2026-10-30):
- Amaliyot talaba bo'yicha topiladi, kurs bo'yicha emas — 1-sentabrda kurs oshsa ham davom etayotgan
  amaliyot hisoblanaveradi. Kurs faqat yangi arizada (qaysi norma ko'rsatiladi) muhim.
- Xodim normani kamaytirsa va talabada yetarli soat bo'lsa — keyingi ping'da yoki davr oxirida
  `completed` (FAILED emas).
- STIR bo'yicha yagona faqat reestrdan olingan kompaniya; talaba kiritgani har arizaga alohida —
  birinchi talabaning (xato) yozuvi boshqalarga "topildi" bo'lib chiqmaydi.
- Ofis nuqtasi faqat talabaning o'z qurilmasidan: uzatilgan joylashuv va xaritadagi joy rad etiladi.
- Tasdiqlanmagan foydalanuvchining jonli joylashuv yangilanishlariga bot jim turadi.
- Excel eksportida talaba yozgan matn formula emas, matn bo'lib yoziladi.

Anti-spoof belgilari soatga **ta'sir qilmaydi**, faqat admin'da ko'rinadi:
`far_from_legal_address`, `address_not_geocoded`, `company_from_student` (amaliyot),
`zero_accuracy`, `teleport` (sessiya). Fake GPS ilovalariga qarshi 100% himoya yo'q.

## 3.1. Talabaga progress ko'rsatish

- **Botda jonli xabar.** Hududga kirganda bitta progress xabari yuboriladi va keyin o'zi
  yangilanadi (`edit`, kamida 5 daqiqada bir marta, `LIVE_EDIT_SEC`) — yangi xabar yuborilmaydi,
  chat to'lib ketmasin. Sessiya yopilganda xabar yakuniy holatga o'tadi. Ochiq sessiya daqiqalari
  jami va "bugun" ga qo'shib ko'rsatiladi. Xabar ixtiyoriy: xato bo'lsa soat hisobiga ta'sir qilmaydi.
  Sweep yopgan (signal uzilgan) sessiyada xabar eskirib qolishi mumkin — shuning uchun unda
  "Yangilandi: HH:MM" turadi.
- **Bot menyusi.** Progressga oxirgi 5 kun, qolgan vaqt/kunlar va "kuniga qancha kerak" qo'shildi.
  Kerakli tezlik kunlik limitdan oshsa, talabaga ogohlantirish chiqadi (`pace_impossible`).
- **Student web.** `/my-practice` (talaba JWT, faqat o'qish) va "Majburiy amaliyot" sahifasi;
  menyu punkti faqat norma belgilangan talabaga ko'rinadi. Yozish yo'li ATAYLAB yo'q.

## 4. Admin

`/admin/practice/*`, sahifa "Majburiy amaliyot" (Progress / Normalar / Kompaniyalar).
Ruxsatlar: `PRACTICE_READ` (officer, rahbar) — kuzatish va Excel; `PRACTICE_MANAGE`
(officer, rahbar) — norma yaratish/tahrirlash/o'chirish (arizasi bor normani o'chirib
bo'lmaydi — faolsizlantiriladi). Texnik admin kirmaydi: talabaning PII'si ko'rinadi.

## 5. Ochiq (F0)

1. **KYB provayder tanlanmagan.** Hozir `null` — har STIR "topilmadi", talaba qo'lda kiritadi.
   Tanlangach `CompanyLookupProvider` protokolini amalga oshiruvchi klass yoziladi va
   `PRACTICE_COMPANY_LOOKUP_PROVIDER` ga dotted path beriladi. Har so'rov
   `practice_lookup_logs` ga yoziladi, natija 90 kun keshlanadi, talabaga kuniga 5 qidiruv.
2. **Geocoder** (`PRACTICE_GEOCODER_PROVIDER=yandex` + kalit) — o'chiq; O'zbekiston
   manzillarida aniqligi sinalmagan.
3. **Haqiqiy telefonlarda sinov.** iOS/Android'da live location qanchalik tez yangilanishi
   va to'xtatilganda Telegram nima yuborishi o'lchanmagan — GRACE va SIGNAL_GAP shunga qarab
   `.env` da sozlanadi.
4. Radius chegarasida (120–180 m) turgan telefon "chiqdingiz/qaytdingiz" xabarlarini almashlab
   yuborishi mumkin — chiqish uchun kichik bufer (masalan radius + 30 m) telefon o'lchovidan keyin.
5. Deploy'dan keyin talabalar bo'limni ko'rishi uchun admin'da kamida bitta norma yaratilishi kerak.
