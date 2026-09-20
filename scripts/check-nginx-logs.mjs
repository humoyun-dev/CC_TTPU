/**
 * Nginx access logida korxona TOKENI maskalanganini tekshiradi.
 *
 * NEGA BU YERDA, pytest ichida emas: backend konteyneri faqat `backend/`
 * ni mount qiladi, ya'ni `docker/nginx.conf` ni O'QIY OLMAYDI. Repo
 * darajasidagi tekshiruv repo darajasida yashashi kerak.
 *
 * NIMANI HIMOYA QILADI: korxona havolasidagi token — PAROLSIZ kirish
 * kaliti. `log_format` ichida xom `$request` yozilsa, token to'liq holda
 * access logga tushadi va u devops, jurnal yig'gich va zaxira nusxalar
 * orqali kengroq o'qiladi. Uvicorn tomonini `main._MaskEmployerToken`
 * yopadi (`tests/test_m27.py` qulflaydi).
 *
 *   node scripts/check-nginx-logs.mjs
 */
import { readFileSync } from "node:fs";

const CONFS = ["docker/nginx.conf", "backend/gateway/nginx.conf"];
let failed = false;

for (const conf of CONFS) {
  let src;
  try {
    src = readFileSync(conf, "utf8");
  } catch {
    console.error(`nginx qo'riqchisi: ${conf} topilmadi`);
    failed = true;
    continue;
  }
  const fmt = src.match(/log_format\s+edge\s+'([^']*)'/);
  if (!fmt) {
    console.error(`nginx qo'riqchisi BUZILDI — ${conf}: \`log_format edge\` yo'q`);
    failed = true;
    continue;
  }
  if (/\$request(?![_a-z])/.test(fmt[1])) {
    console.error(
      `nginx qo'riqchisi BUZILDI — ${conf}\n` +
        "  `log_format edge` xom `$request` yozmoqda: korxona havolasidagi\n" +
        "  token to'liq holda access logga tushadi. `$request_masked` ishlating."
    );
    failed = true;
  }
  if (!src.includes("map $request $request_masked")) {
    console.error(
      `nginx qo'riqchisi BUZILDI — ${conf}: \`map $request $request_masked\` bloki yo'q`
    );
    failed = true;
  }
}
if (failed) process.exit(1);
console.log(`nginx loglari: ${CONFS.length} ta konfiguratsiya — token maskalangan`);
