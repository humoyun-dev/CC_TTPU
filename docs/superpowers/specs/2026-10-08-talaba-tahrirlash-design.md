# Xodim talaba ma'lumotlarini tahrirlaydi — dizayn

> Sana: 2026-10-08 · Qaror: **LG** (amalga oshirilgach `docs/employment-crm-spec.md` §4 ga yoziladi)
> · Egasining uch qismli so'rovining 1-qismi (2 — reestrni shablon bilan yuklash, 3 — Excel va
> boshqa formatlarda eksport — alohida spec'lar)

## 1. Maqsad

Egasi (2026-10-08): "tahrirlash barcha xodim toifalarida bo'lishi kerak — talabalarning barcha
ma'lumotlarini". Hozir xodim talabani faqat ko'radi va reestr bo'yicha tasdiqlaydi; talaba o'zi
faqat 7 maydonni (yo'nalish, ism, familiya, telefon, GPA, bitiruv yili, bio) o'zgartira oladi.

Egasi javoblari:

| Savol | Javob |
|---|---|
| Kim tahrirlaydi | koordinator (`PLACEMENT_OFFICER`) va bo'lim rahbari (`DEPARTMENT_HEAD`); texnik admin — yo'q (biznes ruxsat olmaydi) |
| Talabaga xabar | ha — botga va saytga, nima o'zgargani ro'yxati bilan |
| Qaysi ma'lumotlar | hammasi: shaxsiy va o'quv; ko'nikmalar, tillar, loyihalar; bandlik holati; "ish beruvchiga ulashish" va email |
| Yondashuv | C — har maydon o'z joyida (profil sahifasida) tahrirlanadi |

**Muvaffaqiyat mezoni:** xodim talaba profilidan chiqmasdan istalgan maydonni tuzatadi; har o'zgarish
jurnalda "eski → yangi" bilan; talaba bitta umumiy xabar oladi; xodimning imlo tuzatishi talabaning
reestr tasdig'ini (bot menyusini) yopib qo'ymaydi; ikki xodim bir-birining o'zgarishini jimgina
yozib yubormaydi.

## 2. Ruxsat

Yangi `Perm.STUDENT_EDIT` → `{PLACEMENT_OFFICER, DEPARTMENT_HEAD}`. `SUPER_ADMIN` olmaydi.
Arxivlangan talaba (`archived_at`) tahrirlanmaydi (409).

## 3. API

**Asosiy maydonlar** — `PATCH /admin/students/{id}`, tana: bir yoki bir nechta maydon +
`expected_version` (profildagi `version` — tahrirlanadigan maydonlar va pochtaning barmoq izi; mos kelmasa **412**. Amalga oshirishda: `updated_at` emas — `students` dagi trigger uni har UPDATE da, jumladan worker vektor belgisini tozalaganda ham suradi; 409 band ID/email uchun qoldi):

| Guruh | Maydonlar | Tekshiruv |
|---|---|---|
| Shaxs | `first_name`, `last_name`, `student_id_number`, `birth_date`, `gender` | ID shakli (`StudentOnboarding` bilan bir xil) va yagonaligi (409) |
| Aloqa | `phone_number`, `email` (`users.corporate_email`) | email yagonaligi (409), faqat `@turin.uz` (422); xodim qo'ygan pochta **tasdiqlangan** (`email_verified = true`, xodim hisoblari kabi) — yakuniy review: `false` bo'lsa eski parolli hisob `/auth/register` orqali qayta da'vo qilinib parol almashtirilardi |
| O'quv | `program_id`, `region_id` (katalog, 422), `course` (→ `cohort_year`, `academic`), `graduation_year`, `current_gpa` (0–5), `language_level` | |
| Boshqa | `bio`, `work_mode`, `available_from`, `portfolio_url`, `share_with_employers` | |

**Ro'yxatlar:**
- `POST /admin/students/{id}/skills` `{name, verified}`; `PATCH …/skills/{skill_id}` `{verified}`; `DELETE …/skills/{skill_id}`
- `POST …/languages` `{code, level, verified}`; `PATCH …/languages/{id}`; `DELETE …/languages/{id}`
- `POST …/projects` `{title, description?, url?, skills[]}`; `PATCH …/projects/{id}`; `DELETE …/projects/{id}`

**Bandlik holati** — `POST …/employment` `{status, company_name?, position?}` → yangi
`EmploymentSurvey` (`source = SURVEY`, `recorded_by` ustuni = xodim, `answers = {"via": "staff"}`).
Eskilari tarix bo'lib qoladi. Yangi enum qiymati YO'Q — hisobotlar va qaror LA o'zgarmaydi.

**Tahrirlanmaydi:** arizalar, hujjatlar, ro'yxat bo'yicha rozilik yozuvlari (rozilikni faqat
talaba beradi — mavjud qoida).

## 4. Yon ta'sirlar (har saqlashda, bitta tranzaksiyada)

1. **Jurnal:** `audit.record(action="student.edit", meta={"changes": {field: [eski, yangi]}})`;
   ro'yxatlar uchun `student.skill_add` / `skill_remove` / `skill_verify`, `language_*`, `project_*`,
   `student.employment`.
2. **Vektor:** har tahrirda `student_service.refresh_embedding` (saralash uchun); matn o'zgarmagan
   bo'lsa worker AI'ga chiqmaydi (amalga oshirishda soddalashtirildi).
3. **Reestr** — shaxs maydonlari (ID, ism, familiya, tug'ilgan sana) o'zgarsa:
   - talaba avval tasdiqlangan bo'lsa — tasdiqlangan qoladi, `registry_verified_by = xodim`
     (xodim qo'lda tasdiqlagan deb yoziladi; imlo tuzatish bot menyusini yopmaydi);
   - tasdiqlanmagan bo'lsa — `registry_service.lookup` bilan qayta solishtiriladi, mos kelsa
     avtomatik tasdiqlanadi.
4. **Talabaga xabar** (§5).
5. **Login:** talaba ID o'zgarsa web login (0017) yangi ID'ga ergashadi; yangi nom band bo'lsa eskisi qoladi
   (amalga oshirishda qo'shildi).
6. **Jurnal maxfiyligi:** `CANDIDATE_READ` siz ko'ruvchi (texnik admin) faoliyat jurnalida talaba
   qatorlarining qiymatlarini emas, faqat maydon nomlarini ko'radi (yakuniy review).

## 5. Talabaga umumiy xabar (debounce)

- Shablon `notify.profile_edited` `{fields}` (uz/ru/en, KS ohangi): "Karyera markazi
  profilingizdagi ma'lumotlarni yangiladi: {fields}. Xato bo'lsa, iltimos, Karyera markaziga
  murojaat qiling." Maydon nomlari talaba tilida; QIYMATLAR yozilmaydi.
- Talabaning yuborilmagan (`PENDING`, `attempts = 0`) `notify.profile_edited` xabari bo'lsa —
  o'sha qatorga maydon qo'shiladi va `next_attempt_at = now + 10 daqiqa` ga suriladi (qator
  `FOR UPDATE`); bo'lmasa yangi qator (`dedup_key = profile_edit:<student>:<uuid>`,
  `next_attempt_at = now + 10 daqiqa`). Kanallar — mavjud outbox qoidasi bilan (Telegram + sayt).
- Drenaj `next_attempt_at` ni allaqachon hisobga oladi (`notification_tasks.py:164`).

## 6. Admin UI — joyida tahrirlash ("Talaba profili")

Faqat `STUDENT_EDIT` bo'lsa; aks holda hozirgidek faqat o'qish.

- Asosiy maydonlar: ustiga borilganda qalam; bosilganda o'sha joyda tahrirlash maydoni (matn,
  sana, raqam, katalog tanlovi, enum tanlovi, almashtirgich). Enter/✓ — saqlash, Esc/✕ — bekor.
  Saqlanganda qisqa "Saqlandi"; xato maydon tagida (qanday tuzatish bilan); 412 —
  "Ma'lumot yangilandi — qayta ko'ring" va sahifa yangilanadi.
- Ko'nikmalar/tillar: belgilar, ✕ (o'chirish), "tasdiqlangan" belgisini bosish, "+ qo'shish"
  (ko'nikma — `/catalog/SKILL/options` taklifi; til — kod + CEFR).
- Loyihalar: maydonlar joyida, ✕, "+ loyiha".
- Bandlik: "Holatni o'zgartirish" — tanlov + ixtiyoriy korxona va lavozim + "Saqlash".
- Shaxs maydonlarini saqlashda bir qatorli eslatma: reestr bilan solishtiriladi, talaba
  tasdiqlangan holatda qoladi va siz tasdiqlagan deb yoziladi.
- Matnlar uz/ru/en.

## 7. Xatolar

| Holat | Javob |
|---|---|
| Format (ID, GPA, sana, URL) | 422 — maydon va qanday tuzatish |
| Talaba ID yoki email band | 409 |
| `expected_version` mos emas | 412 |
| Katalogda yo'q yo'nalish/hudud | 422 |
| Talaba, texnik admin | 403 |
| Arxivlangan talaba | 409 |

## 8. Testlar (`test_m59`)

- Ruxsat: koordinator va rahbar 200; talaba va texnik admin 403.
- Har maydon guruhi saqlanadi; jurnalda eski → yangi; mazmunli maydonda vektor eskiradi.
- Shaxs maydonlari: tasdiqlangan qoladi va `registry_verified_by = xodim`; tasdiqlanmagan + reestrga
  mos → avtomatik tasdiqlanadi.
- 412: boshqa xodim o'zgartirgan; 409: band ID, band email, arxivlangan talaba.
- Ro'yxatlar: qo'shish, o'chirish, tasdiq belgisi.
- Bandlik: yangi `SURVEY` qator `via=staff` bilan, eski tarixda.
- Xabar: 3 ta tahrir → 1 xabar, 3 maydon; yuborilgandan keyingi tahrir → yangi xabar; matnda qiymat yo'q.
- Tillar mosligi (backend + admin), KS testi, admin build; jonli brauzer tekshiruvi (dev).

## 9. Doiradan tashqari

Talabaning o'zi tahrirlaydigan maydonlarni kengaytirish; ommaviy (bir nechta talaba) tahrirlash;
o'zgarishni ortga qaytarish tugmasi; arizalar, hujjatlar va rozilikni tahrirlash.
