# TTPU Bandlik bo‘limi — AI agent uchun amalga oshirish rejasi

## 1. Agentga topshiriq

Sen mavjud loyihani rivojlantiruvchi senior full-stack muhandis sifatida ishlaysan. Maqsad — talaba arizasidan korxonaga nomzod yuborish va ish boshlash natijasigacha bo‘lgan jarayonni boshqaradigan korporativ tizim yaratish. Faqat tavsiya berish bilan cheklanma: ushbu topshiriq bajarish uchun berilganda kod, migratsiyalar, interfeyslar, testlar va hujjatlarni tayyorla.

- Asosiy repo: https://github.com/humoyun-dev/CC_TTPU
- Biznes jarayonlari uchun referens: https://github.com/humoyun-dev/ttpu_crm
- Asosiy texnologiyalar: FastAPI, SQLAlchemy, Alembic, PostgreSQL/pgvector, Redis/Celery, MinIO, aiogram, React/TypeScript/Vite.
- Referensdagi Django/Next.js kodini asosiy loyihaga to‘g‘ridan-to‘g‘ri qo‘shma. Biznes qoidalarini mavjud stekka moslashtir.
- Ushbu reja loyihalash taklifidir. Repo haqidagi oldingi tahlilni joriy holat deb taxmin qilma: ish boshida branch, commit, fayllar va amaldagi yo‘riqnomalarni qayta tekshir.

## 2. Ishlash qoidalari

1. AGENTS.md va tegishli repo yo‘riqnomalarini o‘qi. Mavjud foydalanuvchi o‘zgarishlarini saqla.
2. Alohida feature branch yoki worktree ishlat. Main’ga bevosita yozma.
3. Mavjud autentifikatsiya, talaba portali, admin panel, bot va AI funksiyalarini saqla.
4. Har bir bosqichni backend, UI, ruxsatlar va zarur tekshiruvlar bilan yakunla. Soxta ma’lumotlar yoki ishlamaydigan tugmalarni tayyor funksiya sifatida topshirma.
5. Production deploy, merge, jonli bazada migratsiya yoki ommaviy xabar yuborish ushbu reja bilan avtomatik ruxsat etilmaydi. Avval ko‘rib chiqiladigan kod va tekshiruv natijalarini tayyorla.
6. Testlarda Telegram, email va AI uchun mock yoki test adapter ishlat; haqiqiy talabalarga xabar yuborma.
7. Migratsiyalar ma’lumotni saqlasin. Kerak bo‘lsa expand → backfill → constraint ketma-ketligini ishlat. Jonli ma’lumot ko‘chirishni alohida ish sifatida qoldir.
8. Mavjud dizayn tizimi va UZ/RU/EN tarjima tuzilishini davom ettir. Yangi matnlarni tarjima kalitlari orqali ber.
9. Oddiy texnik tanlovlarni mustaqil hal qil va qarorlarni yoz. Muhim biznes noaniqligi bo‘lsa, xavfsiz qolgan ishlarni bajarib, aniq savolni ajrat.
10. docs/implementation-progress.md da bajarilgan ish, tekshiruv, bloklovchi sabab va keyingi vazifani yangilab bor. Tekshirilmagan narsani ishlaydi deb yozma.

## 3. O‘zgarmas biznes tushunchalari

| Tushuncha | Vazifasi |
|---|---|
| Talaba profili | Shaxs, akademik ma’lumot va kontaktlarning yagona manbai |
| Bandlik so‘rovnomasi | Muayyan sanadagi bandlik holati; yangi javob eski tarixni o‘chirmaydi |
| Bandlik arizasi | Ish, amaliyot yoki stajirovka topishda yordam so‘rovi |
| Korxona | Hamkor tashkilot va uning kontaktlari |
| Vakansiya/korxona so‘rovi | Talablar, o‘rinlar soni, muddat, mas’ul va ochiq/yopiq ko‘rinish |
| Nomzodlar ro‘yxati | Bitta korxona so‘rovi uchun tayyorlangan talabalar guruhi |
| Nomzodlik | Bitta talabaning bitta vakansiya bo‘yicha jarayoni va natijasi |
| Kuzatuv | Nomzod yuborilgandan keyingi aloqa, suhbat va ish boshlash nazorati |

Muhim qoidalar:

- So‘rovnoma ariza emas. Umumiy ariza vakansiyaga nomzodlik emas.
- Mavjud applications modelini tekshir; u nomzodlikka mos bo‘lsa kengaytir, parallel va ziddiyatli ikkinchi nomzodlik jadvali yaratma.
- Talaba bir nechta korxonaga nomzod bo‘lishi mumkin. Har bir natija mustaqil.
- Ichki ro‘yxatga qo‘shish, talabaga taklif yuborish va korxonaga ma’lumot taqdim etish — uchta alohida hodisa.
- Korxonaga yuborilmaguncha “ma’lumotlaringiz yuborildi” xabari va follow-up boshlanmasin.
- Korxona portali uchun to‘liq akkaunt tizimi birinchi bosqichga kirmaydi; muddatli, bekor qilinadigan havola yetarli.
- AI maslahat beradi. Yakuniy tavsiya va bahsli hujjat qarori xodimga tegishli.
- “Suhbat bo‘ldi”, “ish taklifi berildi” va “ish boshladi” bir xil natija emas.

## 4. Bosqich 0 — joriy tizim auditi

Vazifalar:

- Ikkala repoda modellar, endpointlar, UI, bot oqimlari, migratsiyalar va testlarni o‘qi.
- CC_TTPU’dagi auth/RBAC, applications, jobs, students, documents, notification, worker va export qismlarini xaritala.
- Referensda docs/korxona-va-lead-spec.md, bot2, crm, internships, vacancies va analytics kodini solishtir.
- Baseline build/testlarni mavjud xavfsiz muhitda bajargin; oldindan mavjud xatolarni alohida qayd et.
- docs/employment-crm-spec.md, docs/implementation-progress.md va rol/holat o‘tishlari jadvalini tayyorla.

Qabul mezoni: har bir talab mavjud, qisman mavjud yoki yangi deb xaritalangan; qayta ishlatiladigan modullar va migratsiya yo‘li aniq.

## 5. Bosqich 1 — ma’lumotlar modeli, rollar va audit

Mantiqiy obyektlar: EmploymentSurvey, EmploymentRequest, Company, CompanyContact, CandidateList, CandidateListMember, ConsentRecord, StatusEvent, NotificationOutbox, FollowUpTask va EmployerAccessLink. Nomlarni amaldagi konvensiyaga moslashtirish mumkin.

- Jobs’ni company, visibility, owner, headcount va deadline bilan kengaytir.
- Arizaga type, status, assigned_to, submitted_at, due_at, closed_at va closure_reason qo‘sh.
- Nomzodlikning biznes holati bilan AI bahosini alohida saqla.
- Har holat o‘zgarishiga actor, timestamp, old/new status, sabab va source yoz.
- Mas’ul xodim va yaratgan xodimni alohida maydonlar sifatida saqla.
- Talaba, bandlik xodimi, bo‘lim rahbari va texnik administrator uchun permission matrix tuz. Texnik adminning biznes vakolatini avtomatik kengaytirma; mavjud rollarni moslashtirishni hujjatlashtir.
- DB’da takroriy nomzodlik va ro‘yxat a’zoligiga unique constraint, asosiy FK va qidiruv indekslarini qo‘sh.
- Tarixiy ishlar mavjud bo‘lsa korxona/talabani o‘chirish oqibatini boshqar: arxivlash yoki cheklash; auditni kaskad bilan yo‘qotma.

Qabul mezoni: eski ma’lumotli test bazasi migratsiyadan o‘tadi; ruxsatsiz read/write rad etiladi; eski API xatti-harakati saqlanadi yoki moslashtirish aniq hujjatlashtiriladi.

## 6. Bosqich 2 — profil, so‘rovnoma va ariza

- Bot va web bir xil servis qatlamini ishlatsin; kanalga qarab alohida biznes qoidasi yaratma.
- Ro‘yxatdan o‘tishda ariza to‘ldirish yoki keyinroq davom ettirish imkonini ber.
- Qoralamani serverda saqla; bot qayta ishga tushganda yo‘qolmasin.
- Profil ma’lumotlarini oldindan to‘ldir, bir xil ma’lumotni qayta so‘rama.
- So‘rovnomada bandlik holati, kompaniya/lavozim yoki ish izlash maqsadini yoz; yangi javobni tarixga qo‘sh.
- Arizada ish/amaliyot/stajirovka turi, qiziqishlar, joylashuv, ish rejimi, boshlash imkoniyati, CV/portfolio va izoh bo‘lsin.
- Talabaga ariza holati va xodimning tashqi javobini ko‘rsat; ichki izohlar API javobiga chiqmasin.
- Xodim uchun filtrlangan navbat, mas’ul tayinlash, ko‘rib chiqish va ma’lumot so‘rash UI/API yarat.
- Submit uchun idempotency va server validatsiya qo‘sh.

Ariza o‘tishlari: DRAFT → SUBMITTED → IN_REVIEW → NEEDS_INFO yoki ELIGIBLE_POOL → CLOSED. NEEDS_INFO’dan qayta yuborish mumkin; yopish sababi majburiy. Bu holatlar nomzodlik statuslaridan mustaqil.

Qabul mezoni: talaba botda boshlangan qoralamani web’da davom ettiradi; ikki marta submit dublikat yaratmaydi; boshqa talabaning arizasi ko‘rinmaydi.

## 7. Bosqich 3 — korxonalar va yopiq vakansiyalar

- Korxona kartochkasi, kontaktlar, hamkorlik holati, ichki izoh va aloqa tarixini yarat.
- Vakansiyani korxonaga bog‘la; PUBLIC/PRIVATE ko‘rinishni lifecycle statusdan ajrat.
- Talablar, o‘rinlar soni, ish sharoiti, mas’ul va javob muddatini boshqar.
- PRIVATE vakansiya ommaviy API, qidiruv, bot kanal posti va eksportlarda sizib chiqmasin.
- Taklif qilingan talaba faqat o‘ziga ochilgan vakansiya ma’lumotini ko‘rsin.
- Referensdagi “closed” yakunlangan vakansiyani anglatadi; uni “private” bilan aralashtirma.

Qabul mezoni: to‘g‘ridan-to‘g‘ri ID bilan so‘rovda ham ruxsatsiz foydalanuvchi yopiq vakansiyani o‘qiy olmaydi; yopiq vakansiya kanalga publish qilinmaydi.

## 8. Bosqich 4 — nomzodlar ro‘yxati va rozilik

- Xodim aniq korxona/vakansiya uchun ro‘yxat tuzsin; filtrlar: yo‘nalish, kurs, ish izlash holati, ko‘nikma, til va mavjud tasdiqlangan ma’lumotlar.
- Qo‘shish/olib tashlash tarixini saqla; boshqa korxonalardagi faol jarayonlarni xodimga ko‘rsat.
- Ichki tayyorlash, talabaga taklif, talaba javobi va korxonaga yuborish uchun alohida amallar yarat.
- Rozilikda talaba, korxona yoki vakansiya doirasi, ruxsat etilgan ma’lumotlar, matn versiyasi, vaqt va bekor qilishni saqla.
- Ro‘yxat a’zoligi o‘z-o‘zidan hujjat ulashish huquqini bermasin.
- Rozilik bekor qilinsa keyingi kirishni to‘xtat; avval yuklangan nusxalarni qaytarib olish kafolatini bermagin.
- Bir vakansiyadagi bir talaba bir nechta ro‘yxatga tushsa ham yangi nomzodlik va yangi joylashish hisobini yaratma.

Nomzodlik bosqichlari: INTERNAL → INVITED → CONSENTED/DECLINED → SHARED → INTERVIEW → OFFERED → STARTED. REJECTED, WITHDRAWN, CANCELLED terminal holatlari va sabablari bo‘lsin. Xodim asosli holda bosqichni o‘tkazib yuborsa, sabab va audit talab qil.

Qabul mezoni: INTERNAL hech qanday “yuborildi” xabarini chiqarmaydi; korxonaga yuborish amali rozilikni serverda tekshiradi; xodim tasdiqlamasdan AI avtomatik yubormaydi.

## 9. Bosqich 5 — ishonchli xabarnoma va qo‘lda natija qaydi

- DB tranzaksiyasi bilan birga outbox hodisasini yoz; worker commitdan keyin yetkazsin.
- Deduplikatsiya kaliti, retry/backoff, attempts, provider message ID, error va sent_at saqla.
- Platforma xabarnomasi bo‘lsin; Telegram bog‘lanmagan bo‘lsa bu kanalni alohida qayd et.
- “Yuborildi”, “o‘qildi” va “javob berdi”ni aralashtirma. Telegram read receipt yo‘q bo‘lsa o‘qilgan deb yozma.
- Xodim aloqa/suhbat/ish taklifi/ish boshlash natijasini qo‘lda qayd eta olsin.
- STARTED uchun korxona, lavozim, boshlash sanasi, natija manbai va qayd etgan xodim saqlansin.
- Tashqi servisga yuborishda exactly-once kafolatini asossiz da’vo qilma; noaniq timeout va qayta yuborish siyosatini yoz.

Qabul mezoni: DB rollback bo‘lsa xabar ketmaydi; provider xatosi qayta urinishga tushadi; takroriy amal yangi ichki hodisa yaratmaydi.

Reliz 1 shu bosqich yakunida: ariza → yopiq vakansiya → ro‘yxat → rozilik → nazoratli taqdim etish → qo‘lda natija. Taqdim etish uchun ruxsatli eksport yoki keyingi bosqichdagi linkdan kamida biri to‘liq ishlasin.

## 10. Bosqich 6 — korxona uchun maxsus havola

- Yetarli entropiyali token, amal muddati, revoke va rotatsiya joriy qil; tokenni log/auditga xom ko‘rinishda yozma.
- UI’da taqdim etilgan nomzodlar, ruxsat etilgan profil va hujjatlar, “qiziqish bildirish” amali bo‘lsin.
- Har GET/download/interest amali link, ro‘yxat a’zoligi, taqdim etish holati va joriy rozilikni qayta tekshirsin.
- Faqat tasdiqlangan va shu korxonaga ulashishga ruxsat berilgan hujjat ochilsin.
- Telefonni JSON’dan yashirish yetarli emas: CV ichidagi kontaktlar uchun hujjat roziligi yoki haqiqiy redaksiya zarur. Birinchi relizda roziliksiz asl CV’ni ochma.
- Link orqali document ID almashtirish bilan boshqa hujjat ochilmasin; fayllar public storage orqali chetlab o‘tilmasin.
- Havola ochilish jurnali kirish hodisasi sifatida saqlansin; u aniq HR shaxsining ko‘rganini tasdiqlamaydi.
- Link tokeni mavjudligi korxonani autentifikatsiya qilgan degani emas. UI va hisobotlarda buni noto‘g‘ri talqin qilma.

Qabul mezoni: expired/revoked link, boshqa ro‘yxat hujjati, roziligi bekor qilingan nomzod va tasdiqlanmagan faylga kirish bloklanadi.

## 11. Bosqich 7 — avtomatik kuzatuv va xodim vazifalari

- Kuzatuv SHARED hodisasidan boshlansin.
- Har nomzodlik uchun aloqa → suhbat → ish taklifi → ish boshlash savollarini yurit.
- Har xabarda korxona va lavozim ko‘rsatilsin; bir talabada bir nechta jarayon aralashmasin.
- “Yo‘q” javobi va umuman javob kelmagan holat uchun alohida rejalashtirish bo‘lsin.
- Muddatlar sozlanadigan bo‘lsin; boshlang‘ich interval taklifi 2/5/7 kun, repo spetsifikatsiyasiga ko‘r-ko‘rona bog‘lama.
- Javob callback’i talabaning egaligi, joriy savol va bir martalik identifikator bilan tekshirilsin. Eski tugma yangi bosqichni o‘zgartirmasin.
- Limitdan keyin xodimga mas’ul, due_at va sababli vazifa yarat.
- Nomzodlik yopilsa yoki bekor qilinsa qolgan vazifalarni to‘xtat.

Qabul mezoni: vaqtni boshqaruvchi testlar orqali javobsizlik, eski callback, parallel worker va terminal holatdan keyingi xabarlar tekshirilgan.

## 12. Bosqich 8 — hisobotlar va eksport

- Arizalar: holat, mas’ul, kechikish, ko‘rib chiqish muddati.
- Korxonalar: so‘rovlar, o‘rinlar, yuborilgan nomzodlar va ish boshlaganlar.
- Jarayon: taklif → rozilik → taqdim etish → suhbat → ish boshlash konversiyasi.
- Talabalar: yo‘nalish, kurs, bitiruv yili bo‘yicha bandlik.
- Xodimlar: biriktirilgan vazifalar, bajarish va kechikish ko‘rsatkichlari.
- Noyob talabalar, nomzodliklar va ish boshlash hodisalarini alohida hisobla.
- O‘zi bildirgan bandlik va markaz orqali tasdiqlangan joylashishni ajrat.
- Sana filtrida qaysi hodisa sanasi ishlatilishini va foizlar denominatorini hujjatlashtir; bo‘sh denominator xatosini boshqar.
- Excel/PDF eksportda UI bilan bir xil ruxsatlar ishlasin; ichki izoh/shaxsiy ma’lumot ruxsatsiz chiqmasin.

Qabul mezoni: o‘n nomzoddan ikki talaba ish boshlagan namunada natija ikki; bir talabani ikki ro‘yxatga qo‘shish noyob talaba sonini oshirmaydi; eksport dashboard bilan mos.

## 13. Bosqich 9 — AI va operatsion mustahkamlash

- Mavjud AI adapterini saqla; shortlist uzoq ishlasa Celery job + progress/status bilan bajar.
- AI moslik bahosi va sababini saqla; ma’lumot yetishmasa buni ko‘rsat. AI xatosini nomzodning mos emasligi deb talqin qilma.
- ATS sifati, shaxsga tegishlilik va sertifikat haqiqiyligini alohida mezon qil.
- CV parsing va hujjat tekshirishdagi tashqi AI’ga yuborish siyosatini aniq qil; faqat minimal zarur ma’lumotni yubor.
- Karyera chatiga maxfiy xodim izohlari yoki boshqa talabalar ma’lumotlari chiqmasin.
- Parolni tiklash, zarur sessiya bekor qilish va mavjud auth qarzlarini yop.
- Navbatdagi vazifa yo‘qolishi, worker to‘xtashi va storage/DB nomuvofiqligi uchun tiklash mexanizmini yoz.
- Backup/restore, monitoring, muvaffaqiyatsiz xabarlar va kechikkan vazifalar ko‘rinishini tayyorla.

## 14. Majburiy yakuniy tekshiruvlar

- Bot va web orqali ariza, qo‘shimcha ma’lumot, qayta yuborish va xodim ko‘rib chiqishi.
- Boshqa talaba/xodim doirasidagi obyektlarga to‘g‘ridan-to‘g‘ri murojaat; IDOR va rol tekshiruvlari.
- PRIVATE vakansiyaning list/detail/search/export/publish yo‘llari.
- Rozilik berish, bekor qilish, link muddati va faylga kirish.
- Xabar yuborish xatosi, takroriy submit, parallel worker va eski callback.
- Korxona natijasi bilan hisobot sonlarining mosligi.
- Eski ma’lumot bilan migratsiya; backend testlar; ikkala frontend build/typecheck.
- Lokal yoki staging smoke-testda haqiqiy tashqi xabar yubormasdan to‘liq oqim.

## 15. Yakuniy topshiriladigan natijalar

1. Ko‘rib chiqiladigan branch/PR, funksional backend, admin UI, talaba UI va bot oqimlari.
2. Alembic migratsiyalari va ma’lumotlarni saqlovchi backfill/migration ko‘rsatmalari.
3. Yangilangan API, permission matrix va status o‘tishlari hujjati.
4. Muhim xatti-harakat va xavflarni tekshiruvchi testlar; bajarilgan buyruqlar va haqiqiy natijalar.
5. .env.example, ishga tushirish, worker/scheduler va rollback ko‘rsatmalari; hech qanday real sir qo‘shilmasin.
6. Bajarilgan talablar, ochiq cheklovlar va pilotda tekshiriladigan bandlar ro‘yxati.

Agent yakuniy hisobotida: nimalar o‘zgardi, qaysi oqim ishlaydi, qanday tekshirildi, nima bloklangan va keyingi qadamni yozsin. Bajarilmagan test yoki deployni muvaffaqiyatli deb ko‘rsatmasin.

## 16. Ishni boshlash buyrug‘i

Avval Bosqich 0 ni bajar. Joriy kodga tayangan holda reja va progress fayllarini yarat, so‘ng Bosqich 1 dan ketma-ket implementatsiyaga o‘t. Har bosqich yakunida qabul mezonlarini tekshir va qisqa natija ber. Ma’lumotni yo‘qotadigan yoki production’ga ta’sir qiladigan amallarni alohida ajrat; boshqa bajarish mumkin bo‘lgan ishlarni davom ettir.
