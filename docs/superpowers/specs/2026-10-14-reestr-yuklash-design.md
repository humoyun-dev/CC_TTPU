# Xodim talabalar reestrini yuklaydi — dizayn

> Sana: 2026-10-14 · Qaror: **LH** (amalga oshirilgach `docs/employment-crm-spec.md` §4 ga yoziladi)
> · Egasining uch qismli so'rovining 2-qismi (1 — talabani tahrirlash, LG; 3 — Excel va boshqa
> formatlarda eksport — alohida spec)

## 1. Maqsad

Reestr (dekanat ro'yxati, migratsiya 0016) hozir faqat serverda `scripts/import_registry.py` bilan
yuklanadi. Egasi: "reestr yuklash — xodim yuklay olishi kerak". Prod holati (2026-10-14): faol reestr
4211 qator (eski tizimdan, 2171 tasida tug'ilgan sana), talaba 1792, shundan tasdiqlanmagan 571.

Egasi javoblari:

| Savol | Javob |
|---|---|
| Yangilash usuli | faqat **to'liq almashtirish**: fayl = butun ro'yxat, faylda yo'q qatorlar nofaol bo'ladi |
| Fayl formati | faqat **shablon** (tizimdan yuklab olinadi); dekanatning xom fayli UI'da qabul qilinmaydi |
| Kim yuklaydi | koordinator va bo'lim rahbari (2026-10-15 dan barcha xodimlar, texnik admin ham — qaror LJ) |
| Talabalarga xabar | faqat **yangi tasdiqlanganlarga** ("tasdiqlandingiz"); tasdiqlanmaganlarga ommaviy xabar yo'q |
| Yondashuv | A — ikki bosqich (ko'rib chiqish → tasdiqlash), server oraliq holat saqlamaydi |

**Muvaffaqiyat mezoni:** xodim serverga kirmasdan reestrni yangilaydi; yozishdan OLDIN nima o'zgarishini
(nechta qator nofaol bo'ladi, kim tasdiqlanadi) ko'radi; tekshirilgan fayl va yozilgan fayl bir xil;
xato fayl reestrni buzmaydi; yangi ro'yxatda topilgan talaba botda xabar oladi.

## 2. Ruxsat

Yangi `Perm.REGISTRY_IMPORT` → `{PLACEMENT_OFFICER, DEPARTMENT_HEAD}`. `SUPER_ADMIN` olmaydi (biznes
ma'lumoti, qaror LG bilan bir xil mantiq).

## 3. Shablon

`GET /admin/registry/template` — `.xlsx`, xodim tilida. Birinchi varaq "Reestr" — faqat sarlavha
qatori; ikkinchi varaq "Yo'riqnoma" — ustunlar izohi va "fayl BUTUN ro'yxat bo'lishi kerak" ogohlantirishi.
Ma'lumot varag'ida namuna qator YO'Q (u import qilinib ketardi).

| Ustun | Maydon | Majburiy | Qoida |
|---|---|---|---|
| Talaba ID | `student_id_number` | ha | `registry_service.is_valid_student_id` (qaror KD); saqlanishi `normalize_id` |
| F.I.Sh. | `full_name` | ha | bo'sh emas, `normalize_name`, ≤ 200 belgi |
| Tug'ilgan sana | `birth_date` | yo'q | Excel sanasi, `KK.OO.YYYY` yoki `YYYY-MM-DD`; 1950 … (joriy yil − 14) |
| Guruh | `group_name` | yo'q | ≤ 50 belgi |
| Kurs | `course_year` | yo'q | butun son 1–6 (`1`, `1.0`, `"1"`) |
| Yo'nalish | `program_hint` | yo'q | ≤ 120 belgi |

Sarlavhalar backend lokalidan (`registry.col.*`, uz/ru/en) — fayl istalgan tildagi sarlavha bilan
qabul qilinadi. Solishtirish: kichik harf, `*` va chetdagi bo'shliqlarsiz. Ustunlar tartibi ahamiyatsiz.
O'qiladi: birinchi varaq, 1-qator — sarlavha, 2-qatordan — ma'lumot; butunlay bo'sh qatorlar o'tkazib yuboriladi.

## 4. Tekshiruv

**Xatolar** (import TO'SILADI; har biri Excel qator raqami va ustun bilan; ro'yxatda birinchi 50 tasi + jami):
fayl xlsx emas / ochilmaydi; majburiy ustun sarlavhasi yo'q; ma'lumot qatori yo'q; 20 000 dan ortiq
qator; qatorda ID yo'q yoki shakli buzuq; ism yo'q yoki juda uzun; sana, kurs, guruh, yo'nalish
qoidaga mos emas. Hajm: `MAX_UPLOAD_MB` (413).

**Ogohlantirishlar** (to'smaydi):
- **Bitta ID turli odamlarda** — ikkala qator SAQLANADI (qaror HU), bu talaba avtomatik tasdiqlanmaydi.
- **Aynan takror qator** (normallashtirilgan ID, ism, sana bir xil) — bitta qilib qo'yiladi, soni ko'rsatiladi.
  Aks holda nusxa-ko'chirish xatosi haqiqiy talabani "bir nechta" holatiga tushirib, tasdiqni yopardi.
- **Tug'ilgan sanasiz qatorlar soni** — bu talabalar ID + ism bo'yicha tasdiqlanadi (qaror KG).

## 5. Umumiy moslash mantiqi

`registry_service.lookup` ichidagi qoida (ID + ism + sana, uch holat) sof funksiyaga ajratiladi:
`match(rows, first_name, last_name, birth_date) -> RegistryMatch`. `lookup` = faol qatorlarni olish +
`match`. Ko'rib chiqish shu funksiyani fayldagi qatorlar bilan chaqiradi — ko'rib chiqish va import
HECH QACHON turlicha hisoblamaydi.

## 6. Ko'rib chiqish — `POST /admin/registry/preview`

Multipart `file`. Har doim 200 (413 dan tashqari) — xatolar tanada:

| Maydon | Ma'nosi |
|---|---|
| `token` | `sha256(fayl xeshi + reestr versiyasi)`; reestr versiyasi — faol qatorlarning `import_batch` lari (tartiblangan) xeshi, bo'sh reestr — `"empty"` |
| `errors`, `error_total` | §4 xatolari; bo'sh bo'lmasa qolgan maydonlar `null` |
| `rows` | yoziladigan qatorlar soni |
| `warnings` | `duplicate_ids` (≤ 50) + `duplicate_total`, `collapsed`, `without_birth_date` |
| `current_active` | hozirgi faol qatorlar |
| `new_ids` | faylda bor, faol reestrda yo'q ID'lar soni |
| `deactivated` | faol reestrda bor, faylda yo'q ID'lar soni; `large_drop` = `deactivated / current_active > 0.40` (bo'sh reestrda — `false`) |
| `will_verify` | tasdiqlanadigan talabalar: `student_id`, `student_id_number`, `full_name` (hammasi) |
| `verified_missing` | tasdiqlangan, lekin faylda yo'q talabalar soni — tasdiqlangan QOLADI |

40% chegarasi: odatdagi yillik almashinuv ~25% (bitta kurs bitiradi, yangisi keladi).

## 7. Import — `POST /admin/registry/import`

Multipart `file`, `token`, `accept_drop` (bool). BITTA tranzaksiya:

1. `pg_advisory_xact_lock` (reestr importi uchun doimiy kalit) — ikki import ketma-ket bajariladi.
2. Faylni qayta o'qish va tekshirish; xato bo'lsa **422**.
3. Token qulf ICHIDA qayta hisoblanadi; mos kelmasa **409** `registry.stale` (fayl o'zgargan yoki
   boshqa xodim yuklagan).
4. `large_drop` va `accept_drop` berilmagan bo'lsa **409** `registry.large_drop`.
5. `registry_import.replace_snapshot(db, rows, source_file, actor, ip)`: faol qatorlar nofaol
   (o'chirilmaydi), yangilari qo'shiladi (yangi `import_batch`); tasdiqlanmagan, arxivlanmagan
   talabalar `registry_service.lookup` bilan qayta solishtiriladi; mos kelganiga
   `student_service.apply_registry_match` + `registration_service.announce_verified`
   (jurnal `student.registry_verify`, `meta.via = "registry_import"` + botga `notify.registry_verified`).
   Tasdiqlanmaganlarga xabar YO'Q. Tasdiqlangan talaba yangi ro'yxatda bo'lmasa ham tasdiqlangan qoladi.
6. Jurnal: `registry.import` — fayl nomi, `rows`, `new_ids`, `deactivated`, `verified`, `batch`.

Javob: `inserted`, `deactivated`, `verified`, `batch`.

## 8. Holat — `GET /admin/registry`

`registry_service.stats` (faol, nofaol, takroriy ID, tasdiqlanmagan) + tug'ilgan sanali qatorlar soni +
oxirgi import: oxirgi `registry.import` jurnal yozuvidan (vaqt, xodim ismi, fayl nomi); u bo'lmasa —
faol qatorlarning eng so'nggi `created_at` va `source_file` (eski tizimdan kelgan reestr).

## 9. CLI skript

`scripts/import_registry.py` serverda dekanatning XOM faylini (mazmun bo'yicha ustun topish) o'qishda
qoladi, lekin yozishni `registry_import.replace_snapshot` orqali qiladi (`actor=None`). Ommaviy
"kelib tasdiqlang" xabari (`_NOTIFY_UNMATCHED`) olib tashlanadi — egasi qarori. Ro'yxatdan o'tishdagi
shaxsiy "kelib tasdiqlang" xabari (`student_service._notify_registry_unverified`) o'zgarmaydi.

## 10. Admin UI — `/registry` "Talabalar reestri"

Menyu: "Ish" guruhi, "Talabalar" yonida; `REGISTRY_IMPORT` bo'lsa ko'rinadi.

- **Holat kartasi:** faol qatorlar, sanali qatorlar, takroriy ID, tasdiqlanmagan talabalar ("Ro'yxatdan
  o'tish" sahifasiga havola), oxirgi yangilanish (sana, kim, fayl).
- **1-qadam:** "Shablonni yuklab olish" + izoh: "Fayl BUTUN ro'yxat bo'lishi kerak — unda yo'q talabalar
  reestrda nofaol bo'ladi".
- **2-qadam:** fayl (.xlsx) tanlanadi → ko'rib chiqish avtomatik.
- **3-qadam, xato bo'lsa:** qizil blok "Faylda N ta xato bor — tuzatib, qayta yuklang", jadval: qator,
  ustun, nima noto'g'ri. Import tugmasi yo'q.
- **3-qadam, toza bo'lsa:** kartalar — faylda, yangi ID, nofaol bo'ladi, tasdiqlanadi (ro'yxat ochiladi:
  ism + ID); "tasdiqlangan, ro'yxatda yo'q — tasdiq saqlanadi" izohi; ogohlantirishlar. `large_drop` —
  sariq ogohlantirish + majburiy belgi "Tushunaman: N ta talaba ID reestrdan chiqadi". "Bekor qilish" va
  "Reestrni almashtirish" (ikki marta bosishdan himoya; so'rov ketayotganda Esc ishlamaydi).
- **Natija:** yashil xulosa (yozildi, nofaol bo'ldi, tasdiqlandi — botga xabar ketdi), holat yangilanadi.
- **409 `registry.stale`:** "Reestr boshqa xodim tomonidan yangilangan" + o'sha fayl bilan ko'rib chiqish
  avtomatik qayta ishlaydi.
- Matnlar uz/ru/en (build paritet tekshiruvi), xatolar `errorText`/`validationText` orqali; jurnal
  sahifasida `registry.import` yorlig'i (backend `audit.*` lokali).

## 11. Xatolar

413 — fayl katta; 422 — import paytida tekshiruv xatosi; 409 — `registry.stale` yoki `registry.large_drop`;
403 — ruxsat yo'q. Har qanday xato tranzaksiyani qaytaradi — reestr avvalgi holatida qoladi.

## 12. Testlar — `backend/tests/test_m60.py`

Haqiqiy shakldagi ma'lumot bilan (`U13045`, `BA16008`, uch so'zli ismlar, apostroflar):
shablon → `parse` aylanmasi; uz/ru/en sarlavhalar va ustunlar tartibi; har xato turi (qator/ustun
raqami bilan) va 20 000 chegarasi; xlsx bo'lmagan fayl; takroriy ID ogohlantirishi va aynan takror
qatorni bittalash; ko'rib chiqish sonlari import natijasiga TENG; faqat yangi tasdiqlanganga bitta
outbox qatori, tasdiqlanmaganga — yo'q; tasdiqlangan, ro'yxatda yo'q talaba tasdiqlangan qoladi;
token: fayl o'zgarsa va boshqa import bo'lsa 409; `large_drop` `accept_drop` siz 409, bilan 200;
import xatosida reestr o'zgarmaydi; ruxsatlar: koordinator, rahbar — 200; talaba, texnik admin — 403;
CLI skript umumiy yo'ldan yozadi va ommaviy xabar yubormaydi; `match` va `lookup` bir xil natija.

## 13. Doiradan tashqari

Qo'shish/yangilash rejimi; UI'da dekanat xom fayli (mazmun bo'yicha aniqlash); fon vazifasi va
progress; importlar tarixi sahifasi; rahbar tasdig'i; tasdiqlanmaganlarga ommaviy xabar; eksport
(3-qism). Migratsiya kerak emas.
