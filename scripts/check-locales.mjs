#!/usr/bin/env node
/**
 * Tarjima kalitlari paritetini tekshiradi: uz.json, ru.json, en.json bir xil
 * kalitlar to'plamiga ega bo'lishi kerak.
 *
 * NEGA BUILD ICHIDA, TEST EMAS: frontend lokallari backend test konteyneriga
 * mount QILINMAGAN (`docker-compose.yml`: faqat `.:/app`), ya'ni pytest ularni
 * ko'rmaydi. Hech qachon ishlamaydigan test yo'q qoplamadan yomonroq — u bor
 * ko'rinadi. `npm run build` esa har safar ishlaydi.
 *
 * Nega muhim: i18n `fallbackLng: "uz"` bilan sozlangan, shuning uchun faqat
 * uz.json ga qo'shilgan kalit RU/EN foydalanuvchiga JIMGINA o'zbekcha matn
 * ko'rsatadi — xato ham, ogohlantirish ham chiqmaydi.
 *
 *   node ../scripts/check-locales.mjs src/locales
 */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

const dir = process.argv[2];
if (!dir) {
  console.error("foydalanish: check-locales.mjs <locales-katalogi>");
  process.exit(2);
}

const files = readdirSync(dir).filter((f) => f.endsWith(".json"));
const catalogs = new Map(
  files.map((f) => [f.replace(/\.json$/, ""), new Set(Object.keys(JSON.parse(readFileSync(join(dir, f), "utf8"))))]),
);

const expected = ["uz", "ru", "en"];
const missingFiles = expected.filter((l) => !catalogs.has(l));
if (missingFiles.length) {
  console.error(`locales: til fayli yetishmaydi: ${missingFiles.join(", ")}`);
  process.exit(1);
}

const base = catalogs.get("uz");
let failed = false;
for (const lang of ["ru", "en"]) {
  const keys = catalogs.get(lang);
  const missing = [...base].filter((k) => !keys.has(k));
  const extra = [...keys].filter((k) => !base.has(k));
  if (missing.length) {
    console.error(`locales/${lang}.json da YETISHMAYDI (${missing.length}): ${missing.sort().join(", ")}`);
    failed = true;
  }
  if (extra.length) {
    console.error(`locales/${lang}.json da ORTIQCHA (${extra.length}): ${extra.sort().join(", ")}`);
    failed = true;
  }
}
if (failed) process.exit(1);
console.log(`locales: ${base.size} kalit × ${expected.length} til — paritet OK`);
