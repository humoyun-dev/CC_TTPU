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

const dir = process.argv[2];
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
];

let failed = false;
for (const g of GUARDS) {
  let src;
  try {
    src = readFileSync(`${dir}/${g.file}`, "utf8");
  } catch {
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
console.log(`qo'riqchilar: ${GUARDS.length} ta shart — OK`);
