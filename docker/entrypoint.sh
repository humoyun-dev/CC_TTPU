#!/usr/bin/env bash
# Bitta konteyner — tartibli boshlang'ich sozlash, keyin supervisord.
#
# Bu skript FAQAT bir martalik ishlarni bajaradi va idempotent:
#   1. compose xost nomlarini loopback'ga bog'lash
#   2. kataloglar + huquqlar
#   3. bo'sh bo'lsa initdb (volume qaror qiladi, image emas)
#   4. postgres'ni VAQTINCHA ko'tarish -> bazani yaratish -> migratsiya -> seed -> to'xtatish
#   5. exec supervisord (u 7 ta doimiy jarayonni boshqaradi)
#
# Migratsiya supervisord'dan OLDIN bajariladi: shunda api/worker/bot birinchi
# sekundadan boshlab tayyor sxemani ko'radi, qayta-qayta yiqilib restart bo'lmaydi.
set -euo pipefail

PG_USER="${POSTGRES_USER:-ttpu}"
PG_PASS="${POSTGRES_PASSWORD:-ttpu_secret}"
PG_DB="${POSTGRES_DB:-ttpu_placement}"
: "${PGDATA:=/var/lib/postgresql/data}"

log() { echo "[entrypoint] $*"; }

# ── 1. Xost nomlari ─────────────────────────────────────────────────────────
# backend/.env dan ko'chirilgan `@db:5432` / `redis://redis:6379` / `minio:9000`
# kabi compose nomlari shu konteynerda ham ishlayversin.
grep -q '127.0.0.1 db redis minio api' /etc/hosts 2>/dev/null \
  || echo '127.0.0.1 db redis minio api' >> /etc/hosts

# ── 2. Kataloglar ───────────────────────────────────────────────────────────
mkdir -p "$PGDATA" /data /run/postgresql /var/log/supervisor
# Volume image'dagi egalikni bekor qiladi — chown HAR SAFAR runtime'da.
chown -R postgres:postgres /var/lib/postgresql /run/postgresql
chmod 700 "$PGDATA"

# Konteyner endigina ko'tarildi — bu PID-makonda hech qanday postgres ishlamaydi,
# demak qolgan postmaster.pid ALBATTA eskirgan (oldingi konteyner qo'pol
# to'xtatilgan). Tozalamasak pg_ctl "another server might be running" deydi.
rm -f "$PGDATA/postmaster.pid"

# ── 3. initdb (faqat bo'sh volume'da) ───────────────────────────────────────
if [ ! -s "$PGDATA/PG_VERSION" ]; then
  log "bo'sh volume — initdb bajarilmoqda…"
  pwfile=$(mktemp)
  printf '%s' "$PG_PASS" > "$pwfile"
  chown postgres "$pwfile"; chmod 600 "$pwfile"
  # -U "$PG_USER": ilova roli bootstrap SUPERUSER bo'ladi. Bu SHART —
  # alembic 0001 `CREATE EXTENSION vector` qiladi, `vector` esa trusted emas
  # (pgcrypto/uuid-ossp dan farqli), ya'ni superuser talab qiladi.
  su postgres -c "initdb -D '$PGDATA' -U '$PG_USER' --pwfile='$pwfile' \
      --encoding=UTF8 --locale=en_US.UTF-8 \
      --auth-local=trust --auth-host=scram-sha-256" >/dev/null
  rm -f "$pwfile"
  log "initdb tayyor"
else
  log "mavjud klaster topildi — qayta ishlatiladi"
fi

# ── 4. Vaqtincha postgres: baza + migratsiya + seed ────────────────────────
log "postgres vaqtincha ko'tarilmoqda…"
su postgres -c "pg_ctl -D '$PGDATA' -o '-c listen_addresses=127.0.0.1' -w -t 60 start" >/dev/null

# Bazani yaratish (mavjud bo'lsa jim o'tamiz).
# `-d postgres` SHART: -d siz psql foydalanuvchi nomidagi bazaga ('ttpu') ulanadi,
# u esa yo'q -> "FATAL: database \"ttpu\" does not exist".
if ! su postgres -c "psql -U '$PG_USER' -d postgres -tAc \"SELECT 1 FROM pg_database WHERE datname='$PG_DB'\"" | grep -q 1; then
  su postgres -c "createdb -U '$PG_USER' -O '$PG_USER' '$PG_DB'"
  log "'$PG_DB' bazasi yaratildi"
else
  log "'$PG_DB' bazasi mavjud"
fi

log "alembic upgrade head…"
(cd /app/backend && alembic upgrade head)

if [ "${SEED_ON_START:-true}" = "true" ]; then
  log "boshlang'ich ma'lumot (idempotent)…"
  (cd /app/backend && python -m scripts.seed)
fi

# Toza (fast) to'xtatish — aks holda keyingi ishga tushishda crash recovery.
su postgres -c "pg_ctl -D '$PGDATA' -m fast -w stop" >/dev/null
log "boshlang'ich sozlash tugadi — supervisord topshirilmoqda"

exec "$@"
