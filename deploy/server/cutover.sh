#!/bin/bash
# Eski ttpu_crm -> yangi tizimga ALMASHTIRISH. Har qadam log'ga; xatoda to'xtaydi.
# Ishlatish: bash ~/ttpu_placement/cutover.sh <superadmin_username> "<To'liq ism>"
set -euo pipefail
SU_USER="$1"; SU_NAME="$2"
S() { sudo "$@"; }
TS=$(date +%Y%m%d_%H%M%S); B=/home/giga/backups/ttpu_cutover_$TS; mkdir -p $B; chmod 700 $B
echo "$B" > /home/giga/backups/LATEST_CUTOVER
log() { echo "[$(date +%H:%M:%S)] $*"; }
fail() {
  log "XATO: $* — eski tizim tiklanmoqda"
  if [ -f $B/nginx-marketing.before ]; then S cp $B/nginx-marketing.before /etc/nginx/sites-available/marketing && S nginx -t && S systemctl reload nginx || true; fi
  S supervisorctl stop ttpu-new:ttpu-new-bot || true
  S supervisorctl start ttpu-bot2 || true
  exit 1
}
trap 'fail "qadam yiqildi (qator $LINENO)"' ERR

log "1. Eski bot2 to'xtatiladi (ma'lumot muzlatiladi)"
S supervisorctl stop ttpu-bot2
log "2. Eski bazaning yakuniy zaxirasi"
PGPASSWORD="$(grep -E '^POSTGRES_PASSWORD=' /home/giga/ttpu_crm/server/.env | cut -d= -f2-)" \
  pg_dump -h localhost -U crm_user -d crm_server -Fc -f $B/crm_server.final.dump
pg_restore -l $B/crm_server.final.dump > /dev/null && sha256sum $B/crm_server.final.dump > $B/SHA256SUMS
log "3. Yangi tizim to'xtatiladi, baza/ombor/redis(7) tozalanadi"
S supervisorctl stop ttpu-new:ttpu-new-api ttpu-new:ttpu-new-worker ttpu-new:ttpu-new-beat ttpu-new:ttpu-new-bot ttpu-new:ttpu-new-minio
S -u postgres psql -v ON_ERROR_STOP=1 -q -c "DROP DATABASE IF EXISTS ttpu_placement WITH (FORCE)"
S -u postgres psql -v ON_ERROR_STOP=1 -q -c "CREATE DATABASE ttpu_placement OWNER ttpu_app ENCODING 'UTF8' TEMPLATE template0"
S -u postgres psql -v ON_ERROR_STOP=1 -q -d ttpu_placement -c "CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS pgcrypto"
rm -rf /home/giga/ttpu_placement/minio-data && mkdir -m 700 /home/giga/ttpu_placement/minio-data
redis-cli -n 7 FLUSHDB > /dev/null
S supervisorctl start ttpu-new:ttpu-new-minio
/home/giga/ttpu_placement/bin/run.sh alembic upgrade head 2>&1 | tail -1
log "4. Ko'chirish (haqiqiy) + fayllar xeshi tekshiruvi"
S supervisorctl start ttpu-new:ttpu-new-api; sleep 6
~/ttpu_placement/legacy_env.sh python -m scripts.import_legacy --verify-files 2>&1 | grep -v sqlalchemy.engine | tee $B/import_report.txt
log "5. Texnik admin"
/home/giga/ttpu_placement/bin/run.sh python -m scripts.create_superadmin --username "$SU_USER" --full-name "$SU_NAME" > $B/superadmin.txt
chmod 600 $B/superadmin.txt
log "6. Worker va beat"
S supervisorctl start ttpu-new:ttpu-new-worker ttpu-new:ttpu-new-beat
log "7. nginx: marketing -> yangi tizim (eski fayl zaxirada)"
S cp /etc/nginx/sites-available/marketing $B/nginx-marketing.before
cat > /tmp/ttpu-marketing.conf <<'NGX'
# marketing.polito.uz -> yangi TTPU bandlik tizimi (CC_TTPU). Eski sozlama:
# /home/giga/backups/ttpu_cutover_*/nginx-marketing.before
server {
    listen 8084;
    server_name marketing.polito.uz www.marketing.polito.uz;
    include /etc/nginx/snippets/ttpu-new-app.conf;
}
NGX
S cp /tmp/ttpu-marketing.conf /etc/nginx/sites-available/marketing
if ! S nginx -t 2>/dev/null; then S cp $B/nginx-marketing.before /etc/nginx/sites-available/marketing; fail "nginx -t o'tmadi"; fi
S systemctl reload nginx
log "8. Yangi bot"
S supervisorctl start ttpu-new:ttpu-new-bot
trap - ERR
sleep 8
log "9. Tekshiruv"
curl -s -o /dev/null -w "local 8084 /health: %{http_code}\n" -H "Host: marketing.polito.uz" http://127.0.0.1:8084/health
S supervisorctl status | grep -E "ttpu"
log "TAYYOR. Zaxira: $B"
