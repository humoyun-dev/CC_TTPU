# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Talaba** (TTPU) — ish, amaliyot yoki stajirovka izlaydi. Ro'yxatdan o'tish va kundalik aloqa asosan Telegram botda; web portalni (`student/`) asosan **telefon brauzerida**, ko'pincha bot havolasidan ochadi. Vazifasi: profilni to'ldirish, hujjat yuklash, arizalar holatini kuzatish, rozilik berish yoki qaytarib olish, karyera yordamchisidan foydalanish.
- **Koordinator** (`PLACEMENT_OFFICER`) — admin panelda (`/admin/`) **kun bo'yi kompyuterda** ishlaydi: arizalarni ko'rib chiqadi, hujjat tekshiradi, nomzodlar ro'yxatini tuzadi, korxonaga taqdim etadi, natijani qayd qiladi. Maqsad: bugungi ishlarni bitta ekrandan boshqarish, har nomzod va vakansiyaning keyingi qadami aniq bo'lishi.
- **Bo'lim rahbari** (`DEPARTMENT_HEAD`) — vazifa tayinlaydi, hisobot va analitikani ko'radi.
- **Korxona HR'i** — akkauntsiz, muddatli va bekor qilinadigan havola orqali nomzodlar ro'yxatini ko'radi va fikr qoldiradi.
- `SUPER_ADMIN` — texnik rol, biznes ruxsatlari yo'q.

## Product Purpose

TTPU (Toshkentdagi Turin politexnika universiteti) bandlik bo'limining ichki tizimi: talaba arizasidan korxonaga nomzod yuborish va ish boshlash natijasigacha bo'lgan jarayonni boshqaradi.

```
ariza → vakansiya → nomzodlar ro'yxati → rozilik → nazoratli taqdim etish → natija
```

Muvaffaqiyat (pilot maqsadlari, hozirgi natija emas): bir vakansiya uchun dastlabki saralash vaqti kamida 30% qisqaradi; yuborilgan nomzodlarning kamida 80% bo'yicha korxona fikri qayd etiladi; roziliksiz hujjat ochilishi 0; asosiy oqimlarda ochiq kritik xato 0. Manba: `docs/12-haftalik-reja.md`.

## Positioning

- **Talaba ma'lumoti tasdiqlangan.** Menyu faqat dekanat reestri (Excel import) bilan tasdiqlangan talabaga ochiladi; korxonaga faqat tasdiqlangan ma'lumot ketadi.
- **Rozilik doirali.** Rozilik talaba + korxona/vakansiya doirasida, ruxsat etilgan maydonlar va matn versiyasi bilan yoziladi; roziliksiz asl CV ochilmaydi.
- **AI maslahat beradi, xodim qaror qiladi.** Har tavsiyada mos kelgan talab, yetishmayotgan ma'lumot va dalil ko'rinadi. AI mustaqil rad javobi bermaydi.
- **Shaxsiy ma'lumot universitetda qoladi.** Tashqi AI faqat anonim tokenlarni ko'radi.
- **Natija aniq.** "Suhbat bo'ldi", "taklif berildi" va "ish boshladi" alohida holatlar; hisobotdagi har raqam boshlang'ich yozuvga bog'langan.

## Operating Context

- Uch kanal, bitta servis qatlami: Telegram bot (asosiy), talaba web portali, admin panel. Korxona — tokenli havola (xatolar HTML'da, JSON emas).
- Uch til: o'zbek (standart), rus, ingliz. Barcha matn tarjima kalitlari orqali; yetishmagan kalit jimgina o'zbekchaga tushadi.
- Bildirishnomalar Telegram va pochta orqali, outbox navbati bilan; in-app ro'yxat alohida.
- Pilot: bitta yo'nalishda 100–200 talaba va 5–10 hamkor korxona.
- Talaba holatlari: `INTERNAL → INVITED → CONSENTED/DECLINED → SHARED → INTERVIEW → OFFERED → STARTED`.

## Capabilities and Constraints

- Qarorlar harfli kodlar bilan (A … KS) `docs/employment-crm-spec.md` §4 da; o'rnatilgan xatti-harakatni o'zgartirishdan oldin tekshiriladi.
- Botda qadamdan keyin ekranda qolgan tugma — xato.
- Kurs yili kogorta yilidan hisoblanadi; yo'nalishlar, hududlar, ko'nikmalar `catalog_items` jadvalida (yillik o'zgaradi).
- Tasdiqlanmagan talaba faqat o'qiy oladi.
- Korxona uchun to'liq akkaunt tizimi doiradan tashqarida.
- Boshqa universitetlar hozircha rejada yo'q.

## Brand Commitments

- **TTPU'ning o'z tizimi.** TTPU logosi (`student/public/logo.png`, `logo-mark.png`; admin'da ham xuddi shu) va turin.uz identiteti majburiy. Oq-yorliq (white-label) talab qilinmaydi.
- **Talabaga ohang (qaror KS):** samimiy va rasmiy — "siz", "iltimos", "rahmat". Urg'u uchun katta harf yo'q. Xato xabari talabani ayblamaydi, qanday tuzatishni aytadi. Uchala tilda bir xil ohang.
- UI matni, kod izohlari va hujjatlar o'zbek tilida.

## Evidence on Hand

- Pilot hali boshlanmagan: haqiqiy bandlik natijalari, korxona fikrlari, iqtiboslar yo'q — ularni o'ylab topmaslik kerak.
- AI baholash namunalari hozircha sintetik.
- Yuklama sinovi: 1000 ta bir vaqtdagi ro'yxatdan o'tish backend'da o'tdi; haqiqiy chegara Telegram 429.
- Brauzer sinovi topilmalari: `docs/brauzer-sinov-hisoboti.md`.

## Product Principles

1. **Koordinatorning keyingi qadami doim aniq.** Har nomzod, ariza va vakansiya nima kutayotganini va kimdan kutayotganini ko'rsatadi.
2. **Rozilik va tasdiq ko'rinadigan bo'lsin.** Qaysi ma'lumot tasdiqlangan, kim ko'rgan, kimga yuborilgan — foydalanuvchi taxmin qilmasin.
3. **AI dalil bilan gapiradi.** Xulosa sababi va yetishmayotgan ma'lumot bilan birga; ma'lumot yo'qligi "mos emas" degani emas.
4. **Talabaga hurmat.** Har ekran talabaga keyingi qadamini tushuntiradi, ayblamaydi.
5. **Uch til teng.** Hech qaysi til ikkinchi darajali emas.

## Accessibility & Inclusion

Maqsad — WCAG 2.2 AA (rasmiy talab yo'q, loyiha standarti): kontrast, to'liq klaviatura bilan ishlash, ekran o'quvchi. Talaba portali telefon ekrani va sensor bilan ishlashga, admin panel uzoq desktop sessiyalariga mo'ljallanadi. Kirill (rus) yozuvi lotin bilan teng sifatda ko'rinishi kerak.
