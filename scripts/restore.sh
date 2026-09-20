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

TARGET="$DB_NAME"
if [ "$DRY" = "--dry-run" ]; then
  TARGET="${DB_NAME}_restore_test"
  echo "MASHQ rejimi -> $TARGET (ishlaydigan baza tegilmaydi)"
else
  # Bu AMAL QAYTARIB BO'LMAYDI: joriy baza butunlay o'chadi.
  printf 'DIQQAT: "%s" bazasi O\x27CHIRILADI va zaxiradan tiklanadi.\n' "$DB_NAME"
  printf 'Davom etish uchun "ha" deb yozing: '
  read -r ans
  [ "$ans" = "ha" ] || { echo "bekor qilindi"; exit 1; }
fi

echo "1/3 baza tayyorlanmoqda..."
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
  echo "TIKLANDI."
  echo
  echo "OBYEKTLARNI HAM TIKLANG (aks holda hujjat qatorlari mavjud"
  echo "bo'lmagan fayllarga ishora qiladi va korxona havolasi 500 beradi):"
  echo "  $COMPOSE stop minio"
  echo "  docker run --rm -v <minio-volume>:/data -v \"\$PWD/$SRC:/in\" \\"
  echo "    alpine sh -c 'rm -rf /data/* && tar xzf /in/objects.tgz -C /data'"
  echo "  $COMPOSE start minio"
fi
