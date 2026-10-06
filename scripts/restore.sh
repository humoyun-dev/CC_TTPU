#!/usr/bin/env bash
# TTPU zaxiradan tiklash — BITTA buyruq.
#
#   ./scripts/restore.sh backups/2026-09-21_1200            # AYNI bazaga
#   ./scripts/restore.sh backups/2026-09-21_1200 --dry-run  # SINOV bazasiga
#
# `--dry-run` — MASHQ: ma'lumot vaqtinchalik bazaga tiklanadi va manifest
# bilan solishtiriladi, ishlaydigan baza TEGILMAYDI. Zaxira "bor" bilan
# "tiklanadi" BIR XIL EMAS: buzuq dumpni faqat hodisa kuni bilib qolish
# eng qimmat variant, shuning uchun mashqni muntazam bajaring.
set -euo pipefail

SRC="${1:?foydalanish: restore.sh <zaxira-katalogi> [--dry-run]}"
DRY="${2:-}"
COMPOSE="${COMPOSE:-docker compose}"
DB_SERVICE="${DB_SERVICE:-db}"
DB_USER="${DB_USER:-ttpu}"
DB_NAME="${DB_NAME:-ttpu_placement}"

[ -f "$SRC/db.dump" ] || { echo "xato: $SRC/db.dump topilmadi" >&2; exit 1; }
[ -f "$SRC/manifest.txt" ] || { echo "xato: $SRC/manifest.txt topilmadi" >&2; exit 1; }
if [ -n "$DRY" ] && [ "$DRY" != "--dry-run" ]; then
  # Xato yozilgan `--dryrun` jimgina HAQIQIY tiklashga o'tib ketmasin.
  echo "xato: noma'lum argument '$DRY' (faqat --dry-run)" >&2; exit 1
fi

# HAR IKKI rejimda avval VAQTINCHALIK bazaga tiklanadi va tekshiriladi.
# Ilgari haqiqiy tiklash ishlaydigan bazani ENG BOSHIDA o'chirardi: buzuq
# dump yoki mos kelmagan manifest bazasiz va nusxasiz qoldirardi. Endi
# ishlaydigan baza faqat tekshiruvdan KEYIN almashtiriladi — va o'chirilmaydi,
# `<baza>_before_restore_<vaqt>` nomi bilan saqlanadi.
TARGET="${DB_NAME}_restore_test"
if [ "$DRY" = "--dry-run" ]; then
  echo "MASHQ rejimi -> $TARGET (ishlaydigan baza tegilmaydi)"
else
  printf 'DIQQAT: "%s" bazasi zaxiradagi bilan ALMASHTIRILADI (eskisi saqlanadi).\n' "$DB_NAME"
  printf 'Avval api/worker/bot ni to\x27xtating. Davom etish uchun "ha" deb yozing: '
  read -r ans
  [ "$ans" = "ha" ] || { echo "bekor qilindi"; exit 1; }
fi

echo "0/3 dump tekshirilmoqda..."
$COMPOSE exec -T "$DB_SERVICE" pg_restore -l < "$SRC/db.dump" >/dev/null \
  || { echo "XATO: $SRC/db.dump o'qilmadi (buzuq yoki to'liq emas)" >&2; exit 1; }

echo "1/3 vaqtinchalik baza tayyorlanmoqda..."
$COMPOSE exec -T "$DB_SERVICE" psql -U "$DB_USER" -d postgres -c \
  "DROP DATABASE IF EXISTS \"$TARGET\" WITH (FORCE);" >/dev/null
$COMPOSE exec -T "$DB_SERVICE" psql -U "$DB_USER" -d postgres -c \
  "CREATE DATABASE \"$TARGET\";" >/dev/null

echo "2/3 ma'lumot tiklanmoqda..."
# `--no-owner`: zaxira boshqa muhitda olingan bo'lsa egasi mavjud
# bo'lmasligi mumkin va butun tiklash shu sababdan yiqilardi.
$COMPOSE exec -T "$DB_SERVICE" pg_restore -U "$DB_USER" -d "$TARGET" --no-owner < "$SRC/db.dump"

echo "3/3 solishtirilmoqda..."
NOW="$($COMPOSE exec -T "$DB_SERVICE" psql -U "$DB_USER" -d "$TARGET" -tAc \
  "SELECT 'users=' || (SELECT count(*) FROM users) ||
          ' students=' || (SELECT count(*) FROM students) ||
          ' jobs=' || (SELECT count(*) FROM jobs) ||
          ' documents=' || (SELECT count(*) FROM student_documents);" | tr -d ' ')"
WAS="$(tr -d ' \n' < "$SRC/manifest.txt")"
echo "  zaxirada: $WAS"
echo "  tiklandi: $NOW"
[ "$WAS" = "$NOW" ] || { echo "XATO: qatorlar soni MOS KELMADI" >&2; exit 1; }

# ── Shifrlash kaliti MOS KELADIMI ───────────────────────────────────────
# Qatorlar tiklandi degani hujjatlar O'QILADI degani EMAS: obyektlar
# `MINIO_KMS_SECRET_KEY` bilan shifrlangan va kalit o'zgargan bo'lsa
# bucket joyida turadi, lekin hech bir fayl ochilmaydi.
#
# Bu birinchi mashqda O'TKAZIB YUBORILGAN edi — faqat qatorlar sanalgan.
if [ -f "$SRC/kms.txt" ] && [ -n "${MINIO_KMS_SECRET_KEY:-}" ]; then
  WAS_KMS="$(cut -d= -f2 "$SRC/kms.txt")"
  NOW_KMS="$(printf '%s' "$MINIO_KMS_SECRET_KEY" | shasum -a 256 | cut -c1-16)"
  if [ "$WAS_KMS" = "$NOW_KMS" ]; then
    echo "  shifrlash kaliti: MOS"
  else
    echo "  XATO: shifrlash kaliti BOSHQA ($WAS_KMS -> $NOW_KMS)." >&2
    echo "        Hujjatlar O'QILMAYDI. Zaxira olingandagi kalitni tiklang." >&2
    exit 1
  fi
elif [ -f "$SRC/kms.txt" ]; then
  echo "  OGOHLANTIRISH: MINIO_KMS_SECRET_KEY o'rnatilmagan — kalit" >&2
  echo "                 mosligini tekshirib bo'lmadi" >&2
fi

if [ "$DRY" = "--dry-run" ]; then
  $COMPOSE exec -T "$DB_SERVICE" psql -U "$DB_USER" -d postgres -c \
    "DROP DATABASE IF EXISTS \"$TARGET\" WITH (FORCE);" >/dev/null
  echo "MASHQ MUVAFFAQIYATLI — sinov bazasi o'chirildi."
else
  OLD="${DB_NAME}_before_restore_$(date +%Y%m%d_%H%M%S)"
  echo "almashtirilmoqda: $DB_NAME -> $OLD, $TARGET -> $DB_NAME"
  pg() { $COMPOSE exec -T "$DB_SERVICE" psql -U "$DB_USER" -d postgres -v ON_ERROR_STOP=1 -qc "$1" >/dev/null; }
  # Yangi ulanishlar YOPILADI: aks holda uzish va RENAME orasida qayta
  # ulanib ulgurgan jarayon RENAME ni yiqitardi.
  pg "ALTER DATABASE \"$DB_NAME\" WITH ALLOW_CONNECTIONS false;"
  if ! { pg "SELECT pg_terminate_backend(pid) FROM pg_stat_activity
              WHERE datname = '$DB_NAME' AND pid <> pg_backend_pid();" \
         && pg "ALTER DATABASE \"$DB_NAME\" RENAME TO \"$OLD\";"; }; then
    pg "ALTER DATABASE \"$DB_NAME\" WITH ALLOW_CONNECTIONS true;" || true
    echo "XATO: almashtirib bo'lmadi — ishlaydigan baza JOYIDA. Tiklangan nusxa: $TARGET" >&2
    exit 1
  fi
  pg "ALTER DATABASE \"$OLD\" WITH ALLOW_CONNECTIONS true;"
  if ! pg "ALTER DATABASE \"$TARGET\" RENAME TO \"$DB_NAME\";"; then
    echo "XATO: tiklangan nusxa nomlanmadi. Eskisini qaytarish:" >&2
    echo "  ALTER DATABASE \"$OLD\" RENAME TO \"$DB_NAME\";" >&2
    exit 1
  fi
  echo "TIKLANDI. Eski baza saqlandi: $OLD"
  echo "  Tekshirib bo'lgach: DROP DATABASE \"$OLD\";"
  echo
  echo "OBYEKTLARNI HAM TIKLANG (aks holda hujjat qatorlari mavjud"
  echo "bo'lmagan fayllarga ishora qiladi va korxona havolasi 500 beradi):"
  echo "  $COMPOSE stop minio"
  echo "  docker run --rm -v <minio-volume>:/data -v \"\$PWD/$SRC:/in\" \\"
  echo "    alpine sh -c 'rm -rf /data/* && tar xzf /in/objects.tgz -C /data'"
  echo "  $COMPOSE start minio"
fi
