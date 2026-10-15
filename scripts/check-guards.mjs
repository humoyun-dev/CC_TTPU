/**
 * Manba darajasidagi qo'riqchilar — `check-locales.mjs` bilan bir naqshda,
 * ikkala ilovaning `npm run build` ida ishlaydi.
 *
 * NEGA BU YERDA, backend testida emas: backend konteyneri faqat `backend/`
 * ni mount qiladi, ya'ni `tests/` frontend manbasini O'QIY OLMAYDI.
 * Frontend uchun test freymvorki (vitest) esa repoda yo'q va bitta
 * tekshiruv uchun uni kiritish ortiqcha bo'lardi.
 *
 * Har qo'riqchi HAQIQIY nuqsondan keyin qo'shiladi va nuqsonni izohlaydi —
 * shart o'zgartirilsa xato matni nima buzilganini aytadi.
 */
import { readFileSync } from "node:fs";
import { basename } from "node:path";

const dir = process.argv[2];
// Qaysi ilova ichida turibmiz — ba'zi qo'riqchilar faqat bittasiga
// tegishli (masalan `OnboardingBody` talaba ilovasida, adminda YO'Q).
const app = basename(process.cwd());
if (!dir) {
  console.error("foydalanish: check-guards.mjs <src-katalogi>");
  process.exit(2);
}

const GUARDS = [
  {
    file: "pages/Notifications.tsx",
    must: 'n.channel === "TELEGRAM" && n.delivery_status === "SKIPPED"',
    why:
      "`PLATFORM` qatori ham SKIPPED bo'ladi (yuborish kerak emas — u\n" +
      "  ro'yxatda ko'rinishi bilan yetkazilgan). Kanalni tekshirmasak,\n" +
      "  foydalanuvchiga \"botni bog'lang\" degan YOLG'ON maslahat chiqadi:\n" +
      "  u botni bog'lab ham hech narsa o'zgarmaydi.",
  },
  {
    file: "pages/Assistant.tsx",
    must: "<Markdown text={m.content} />",
    why:
      "AI javobi Markdown bilan keladi (`**qalin**`, `* ro'yxat`). Xom\n" +
      "  matn sifatida chizilsa talaba har javobda yulduzchalarni ko'radi.\n" +
      "  Markdown komponenti React ELEMENTLARINI quradi, HTML satrini emas —\n" +
      "  ya'ni `dangerouslySetInnerHTML` yo'q va XSS yuzasi tug'ilmaydi.",
    optional: true,
  },
  {
    file: "lib/api.ts",
    must: "detailToText(raw)",
    why:
      "FastAPI validatsiya xatosida `detail` OBYEKTLAR MASSIVI bo'ladi.\n" +
      "  `String(detail)` qilinsa foydalanuvchi `[object Object]` ni\n" +
      "  ko'radi va qaysi maydon xato ekanini bilmaydi — bu ilovaning\n" +
      "  BARCHA formalariga tegishli.",
  },
  {
    file: "lib/api.ts",
    apps: ["student"],
    must: "employment_status: string;",
    why:
      "`OnboardingBody` backend TALAB QILGAN har maydonni yuborishi shart.\n" +
      "  `employment_status` (EmploymentSurvey javobi) tushib qolgan edi va\n" +
      "  HAR BIR yangi talaba onboardingni tugata olmasdi: server 422\n" +
      "  qaytarardi. Sxema tomonini backend testi qulflaydi\n" +
      "  (`test_onboarding_required_fields_are_known`).",
  },
  {
    file: "pages/Requests.tsx",
    apps: ["student"],
    must: "await api.saveDraft(",
    why:
      "Web formasi FAQAT React state'da yashardi: sahifa yangilansa yoki\n" +
      "  brauzer yopilsa talaba yozgan hamma narsa yo'qolardi. Bot esa har\n" +
      "  javobdan keyin serverga saqlaydi — ikki kanal bir xil bo'lishi\n" +
      "  kerak (reja §6). `saveDraft` tugmasi o'sha yo'l.",
  },
  {
    file: "pages/Requests.tsx",
    apps: ["student"],
    must: "disabled={busy || !hasChanges}",
    why:
      "Saqlash tugmasi O'ZGARISH borligiga qarashi kerak, formada qiymat\n" +
      "  borligiga EMAS. Aks holda talaba hamma maydonni o'chirsa tugma\n" +
      "  o'chib qolar va eski qoralama serverda qolaverardi — qoralamani\n" +
      "  butunlay bo'shatib bo'lmasdi.",
  },
  {
    file: "components/InlineEdit.tsx",
    apps: ["admin"],
    must: 'className="text-muted-foreground/70 hover:text-foreground',
    why:
      "Joyida tahrirlash qalami DOIM ko'rinishi kerak. U `opacity-0` + `group-hover` edi:\n" +
      "  xodim qalamni topa olmadi va \"talabani tahrirlab bo'lmaydi\" deb o'yladi (egasi,\n" +
      "  2026-10-15), sensorli ekranda hover umuman yo'q. Tahrir o'zi ishlardi.",
  },
];

let failed = false;
let checked = 0;
for (const g of GUARDS) {
  if (g.apps && !g.apps.includes(app)) continue;
  checked++;
  let src;
  try {
    src = readFileSync(`${dir}/${g.file}`, "utf8");
  } catch {
    // `optional` — bu qo'riqchi FAQAT fayl bor ilovada tekshiriladi
    // (masalan `Assistant.tsx` talaba ilovasida bor, adminda yo'q).
    if (g.optional) continue;
    console.error(`qo'riqchi: ${g.file} topilmadi`);
    failed = true;
    continue;
  }
  if (!src.includes(g.must)) {
    console.error(`qo'riqchi BUZILDI — ${g.file}\n  kutilgan: ${g.must}\n  sabab: ${g.why}`);
    failed = true;
  }
}
if (failed) process.exit(1);
console.log(`qoʻriqchilar: ${checked} ta shart — OK`);
