# 12 haftalik reja

> Manba: loyiha egasi, 2026-09-21. Matn o'zgarishsiz saqlangan — holat va
> bajarilgan ish `docs/implementation-progress.md` da ("Holat jadvali").

**Yangi ish rejaning maqsadi — CC_TTPU’ni muhandislik universitetlari uchun raqobatbardosh bandlik platformasiga aylantirish.** Mavjud tizim asosida ishlaymiz; navbatdagi bosqichlarda koordinator samaradorligi, saralash sifati va tasdiqlangan bandlik natijalariga e’tibor beramiz.

Quyidagi **12 haftalik reja dastlabki baho**. Muddatlar 2 dasturchi, qisman dizayner/QA va universitetdan mas’ul koordinator ishtirokiga mo‘ljallangan.

| Bosqich                                       | Muddat      | Bajariladigan ishlar                                                                                                                                                  | Qabul qilish mezoni                                                                                                                |
| --------------------------------------------- | ----------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| **1. Pilotga tayyorlash**                     | 1–2-hafta   | Jonli Telegram va web oqimlarini tekshirish; rollar va rozilik chegaralarini sinash; zaxiradan tiklash; xatolar monitoringi; hozirgi ish jarayoni vaqtini o‘lchash    | Talaba → ariza → saralash → rozilik → korxona → natija oqimi to‘liq ishlaydi; kritik xatolar yopilgan; tiklash amalda tekshirilgan |
| **2. Koordinator ish joyi**                   | 3–4-hafta   | Vazifalar paneli; kechikkan ishlar; mas’ul xodim; muddat va eslatmalar; ommaviy amallar; korxonalar bilan aloqa tarixi                                                | Koordinator bugungi ishlarini bitta ekrandan boshqaradi; har nomzod va vakansiyaning keyingi qadami aniq                           |
| **3. Muhandislik profili va izohli saralash** | 5–6-hafta   | Ko‘nikmalar katalogi; loyiha va sertifikat dalillari; vakansiyaning majburiy va afzal talablari; moslik sabablari; xodim tuzatishi va qaror tarixi                    | Har tavsiyada mos kelgan talab, yetishmayotgan ma’lumot va dalil ko‘rinadi; AI mustaqil yakuniy rad javobi bermaydi                |
| **4. Korxona bilan ishga olish jarayoni**     | 7–8-hafta   | Mavjud korxona ko‘rinishini rivojlantirish; nomzodga fikr; suhbat vaqti; bosqichlar; taklif va rad sababi; eslatmalar                                                 | Korxona fikri koordinatorga qaytadi; nomzodning suhbatdan yakuniy natijagacha tarixi saqlanadi                                     |
| **5. Talaba uchun karyera yordami**           | 9–10-hafta  | CV bo‘yicha aniq tavsiyalar; profilni to‘ldirish; tanlangan vakansiyaga tayyorgarlik; ko‘nikma yetishmovchiligi bo‘yicha vazifalar; matnli sinov suhbatini yaxshilash | Talaba tavsiyaning sababini tushunadi, bajaradigan keyingi qadamini ko‘radi; AI mavjud bo‘lmagan tajribani CV’ga qo‘shmaydi        |
| **6. Bandlik analitikasi va pilot bahosi**    | 11–12-hafta | Fakultet va bitiruv yili kesimlari; saralash bosqichlari statistikasi; tasdiqlangan ishga joylashish; eksport; pilot natijalari va keyingi rivojlanish qarori         | Hisobotdagi har raqam boshlang‘ich yozuvlarga bog‘langan; noma’lum natijalar alohida; pilot boshlanishi bilan taqqoslash mavjud    |

**AI va hujjatlar uchun alohida sifat talablari**

Bu talablar 3- va 5-bosqichlarga kiradi:

* **CV:** ma’lumotni ajratib olish, sifat bo‘yicha tavsiya va vakansiyaga moslik alohida baholanadi.
* **Sertifikat:** «ma’lumot o‘qildi», «shubhali belgi topildi», «xodim ko‘rdi» va «manbadan tasdiqlandi» holatlari ajratiladi.
* **Saralash:** majburiy talablar qoidalar orqali, mazmuniy moslik esa AI yordamida tekshiriladi. Ma’lumot yo‘qligi talabga mos emaslik bilan tenglashtirilmaydi.
* **Baholash:** shaxssizlantirilgan namunalarni mutaxassislar belgilaydi; AI natijasi shu namunalar bilan solishtiriladi. Model yoki prompt o‘zgarsa, qayta tekshiriladi.
* **Qayta ko‘rish:** talaba noto‘g‘ri ajratilgan ma’lumotni tuzatishi, xodim AI xulosasini o‘zgartirishi mumkin.

**Maxfiylik va integratsiyalar parallel olib boriladi**

| Yo‘nalish             | Ish                                                                                                                                     |
| --------------------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| Joylashtirish rejimi  | Birinchi bosqichda universitet bilan bulutli AI yoki lokal AI rejimini belgilash; qaysi ma’lumot qayerga yuborilishini hujjatlashtirish |
| Lokal AI zarur bo‘lsa | Haqiqiy CV va hujjat namunalari bilan sifat, tezlik va xotira sarfini o‘lchash; GPU tanlovini shu natijaga asoslash                     |
| Talaba ma’lumotlari   | Avval tekshiriladigan import va takroriy yozuvlarni aniqlash; rasmiy API mavjud bo‘lsa keyin sinxronlash                                |
| Kirish va audit       | Rollar, hujjatga kirish, rozilikni qaytarib olish va saqlash muddatlarini tekshirish; SSO’ni universitet imkoniyatiga qarab ulash       |

Telegram ishlatiladigan oqimlar tashqi xizmatdan o‘tishini hisobga olamiz. **«To‘liq yopiq muhit» talabi bo‘lsa, tegishli hujjat oqimini universitet web portaliga yo‘naltiramiz.**

**Pilotni bosqichma-bosqich boshlaymiz**

2-haftadan koordinatorlar tizimni ishlatadi. 4-haftadan bitta yo‘nalishda 100–200 talaba va 5–10 hamkor korxona bilan pilot boshlanadi. Yangi imkoniyatlar tayyor bo‘lgani sari shu guruhda tekshiriladi.

Quyidagilar — pilot uchun taklif qilinayotgan maqsadlar, hozirgi natijalar emas:

| Ko‘rsatkich                                            | Dastlabki maqsad                                                   |
| ------------------------------------------------------ | ------------------------------------------------------------------ |
| Bir vakansiya uchun dastlabki saralash vaqti           | Boshlang‘ich o‘lchovdan kamida 30% qisqarish                       |
| Korxona fikri qayd etilgan yuborilgan nomzodlar        | Kamida 80%                                                         |
| Roziliksiz hujjat ochilishi                            | 0 ta                                                               |
| Asosiy foydalanuvchi oqimlaridagi ochiq kritik xatolar | 0 ta                                                               |
| Suhbat va ish taklifiga o‘tish                         | Alohida o‘lchanadi; maqsad boshlang‘ich natijaga qarab belgilanadi |

**Birinchi 12 haftadan keyingi kengayish:** ko‘p universitetli boshqaruv, chuqur akademik integratsiyalar, bitiruvchilar tarmog‘i, karyera tadbirlari va audio/video suhbat mashqlari. Ularning navbati pilotda aniqlangan ehtiyoj va foydalanish ko‘rsatkichlariga bog‘lanadi.

Birinchi sprintning aniq topshirig‘i: **jonli oqimlarni qabul sinovidan o‘tkazish, pilot guruhini belgilash, boshlang‘ich ko‘rsatkichlarni o‘lchash va koordinator panelining prototipini tayyorlash.**

