#!/usr/bin/env bash
# Postgres + Redis + MinIO tayyor bo'lguncha kutadi, so'ng buyruqni exec qiladi.
#
# supervisord `priority` faqat ishga tushirish TARTIBINI beradi, TAYYORLIKNI emas.
# Shu sabab api/worker/bot shu qobiq orqali startlanadi — aks holda ular
# birinchi sekundlarda ulanolmay yiqilib, restart bo'roniga tushardi.
set -euo pipefail

for _ in $(seq 1 120); do
  if pg_isready -q -h 127.0.0.1 -p 5432 -U "${POSTGRES_USER:-ttpu}" \
     && redis-cli -h 127.0.0.1 ping >/dev/null 2>&1 \
     && curl -fsS -o /dev/null http://127.0.0.1:9000/minio/health/live; then
    exec "$@"
  fi
  sleep 1
done

echo "wait-for: bog'liqliklar 120 s ichida tayyor bo'lmadi" >&2
exit 1
