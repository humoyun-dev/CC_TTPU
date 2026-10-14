#!/bin/bash
# Yangi tizim .env — sirlar shu yerda yaratiladi, ekranga chiqmaydi.
# Ishlatish: TELEGRAM_BOT_TOKEN=... GEMINI_API_KEY=... [ANTHROPIC_API_KEY=...] bash mkenv.sh
set -euo pipefail
cd ~/ttpu_placement
[ -s .env ] && { echo ".env allaqachon bor — o'zgartirilmadi"; exit 0; }
umask 077
DBPW=$(cut -d= -f2 .db.secret)
BOT="${TELEGRAM_BOT_TOKEN:?TELEGRAM_BOT_TOKEN bering}"
GEM="${GEMINI_API_KEY:?GEMINI_API_KEY bering}"
BOTNAME=$(curl -s --max-time 10 "https://api.telegram.org/bot${BOT}/getMe" | python3 -c "import sys,json; print(json.load(sys.stdin)['result']['username'])")
MUSER="ttpu_$(openssl rand -hex 6)"; MPASS=$(openssl rand -hex 24)
cat > .env <<ENV
ENVIRONMENT=staging
DEBUG=false
BACKEND_CORS_ORIGINS=
DATABASE_URL=postgresql+asyncpg://ttpu_app:${DBPW}@127.0.0.1:5432/ttpu_placement
POSTGRES_USER=ttpu_app
POSTGRES_PASSWORD=${DBPW}
POSTGRES_DB=ttpu_placement
REDIS_URL=redis://127.0.0.1:6379/7
MINIO_ENDPOINT=127.0.0.1:9107
MINIO_PUBLIC_ENDPOINT=marketing.polito.uz
MINIO_SECURE=false
MINIO_PUBLIC_SECURE=true
MINIO_ACCESS_KEY=${MUSER}
MINIO_SECRET_KEY=${MPASS}
MINIO_ROOT_USER=${MUSER}
MINIO_ROOT_PASSWORD=${MPASS}
MINIO_BUCKET=student-documents
MINIO_KMS_SECRET_KEY=ttpu-kms:$(openssl rand -base64 32)
JWT_SECRET_KEY=$(openssl rand -hex 32)
TELEGRAM_BOT_TOKEN=${BOT}
TELEGRAM_BOT_USERNAME=${BOTNAME}
RUN_BOT=false
PUBLIC_BASE_URL=https://marketing.polito.uz
BACKEND_INTERNAL_URL=http://127.0.0.1:9106
AI_PROVIDER=gemini
GEMINI_API_KEY=${GEM}
ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY:-}
UVICORN_WORKERS=2
DB_POOL_SIZE=5
DB_MAX_OVERFLOW=5
ENV
chmod 600 .env
echo "bot: @${BOTNAME}"; cut -d= -f1 .env | tr '\n' ' '; echo
