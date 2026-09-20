#!/usr/bin/env bash
# TTPU zaxira nusxasi — BITTA buyruq.
#
#   ./scripts/backup.sh [chiqish-katalogi]
#
# NEGA SKRIPT, RUNBOOK EMAS: zaxira olish odatda hodisa paytida, shoshilib
# bajariladi. Qo'lda ko'chiriladigan besh qatorli buyruqda bitta bayroqni
# unutish yetarli — va buni faqat TIKLASH paytida bilib qolasan.
#
# IKKALASI BIRGA olinadi: DB va obyektlar ombori. Faqat DB tiklansa
# `student_documents` qatorlari MAVJUD BO'LMAGAN fayllarga ishora qiladi va
# korxona havolasi orqali yuklab olish 500 beradi.
set -euo pipefail

OUT="${1:-backups/$(date +%Y-%m-%d_%H%M)}"
COMPOSE="${COMPOSE:-docker compose}"
DB_SERVICE="${DB_SERVICE:-db}"
DB_USER="${DB_USER:-ttpu}"
DB_NAME="${DB_NAME:-ttpu_placement}"
BUCKET="${BUCKET:-ttpu-documents}"

mkdir -p "$OUT"
echo "zaxira -> $OUT"

# ── 1. Ma'lumotlar bazasi ───────────────────────────────────────────────
# `-Fc` (custom format): `pg_restore` bilan tanlab tiklash va parallel
# yuklash mumkin; oddiy SQL matnida bu imkoniyat yo'q.
$COMPOSE exec -T "$DB_SERVICE" pg_dump -U "$DB_USER" -Fc "$DB_NAME" > "$OUT/db.dump"
echo "  DB: $(du -h "$OUT/db.dump" | cut -f1)"

# ── 2. Obyektlar ombori ─────────────────────────────────────────────────
# VOLUME ARXIVI, `mc mirror` EMAS.
#
# Runbookdagi `minio/mc` usuli TEKSHIRUVDA ISHLAMADI: obrazni tortib
# bo'lmadi ("pull access denied"). Zaxira vositasi tashqi obrazga bog'liq
# bo'lishi — hodisa paytida eng yomon vaqtda bilinadigan xavf.
#
# `alpine` esa deyarli har yerda keshda bor va volume arxivi butun
# omborni (bucket sozlamalari bilan birga) oladi.
MINIO_VOL="$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}' \
  "$($COMPOSE ps -q minio 2>/dev/null || true)" 2>/dev/null || true)"
if [ -n "$MINIO_VOL" ]; then
  docker run --rm -v "$MINIO_VOL:/data:ro" -v "$(cd "$OUT" && pwd):/out" \
    alpine tar czf /out/objects.tgz -C /data .
  echo "  obyektlar: $(du -h "$OUT/objects.tgz" | cut -f1) ($MINIO_VOL)"
else
  echo "  OGOHLANTIRISH: minio volume topilmadi — obyektlar zaxirasi YO'Q" >&2
fi

# ── 3. SHIFRLASH KALITI haqida ogohlantirish ────────────────────────────
# Obyektlar `MINIO_KMS_SECRET_KEY` bilan shifrlanadi. Volume arxivi
# SHIFRLANGAN fayllarni oladi — kalitsiz ular FOYDASIZ.
#
# Kalitning O'ZI zaxiraga YOZILMAYDI (u bilan birga saqlansa, zaxirani
# qo'lga kiritgan odam hujjatlarni ham o'qiy oladi). Manifestga faqat
# BARMOQ IZI yoziladi: tiklashda kalit o'sha-o'shami — shuni tekshirish
# uchun yetarli.
if [ -n "${MINIO_KMS_SECRET_KEY:-}" ]; then
  echo "kms_fingerprint=$(printf '%s' "$MINIO_KMS_SECRET_KEY" | shasum -a 256 | cut -c1-16)" \
    > "$OUT/kms.txt"
  echo "  kalit barmoq izi: $(cut -d= -f2 "$OUT/kms.txt")"
else
  echo "  OGOHLANTIRISH: MINIO_KMS_SECRET_KEY o'rnatilmagan — tiklashda" >&2
  echo "                 hujjatlar o'qilmasligi mumkin" >&2
fi

# ── 4. Yaxlitlik belgisi ────────────────────────────────────────────────
# Tiklashdan keyin SOLISHTIRISH uchun: DB'dagi hujjat qatorlari soni va
# omborda haqiqatan yotgan fayllar soni.
$COMPOSE exec -T "$DB_SERVICE" psql -U "$DB_USER" -d "$DB_NAME" -tAc \
  "SELECT 'users=' || (SELECT count(*) FROM users) ||
          ' students=' || (SELECT count(*) FROM students) ||
          ' jobs=' || (SELECT count(*) FROM jobs) ||
          ' documents=' || (SELECT count(*) FROM student_documents);" \
  | tr -d ' ' > "$OUT/manifest.txt"
echo "  manifest: $(cat "$OUT/manifest.txt")"
echo "TAYYOR."
