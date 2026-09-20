# syntax=docker/dockerfile:1
# TTPU Talabalar Bandligi Tizimi — BUTUN STEK BITTA KONTEYNERDA.
#
# Ichida: PostgreSQL 16 + pgvector · Redis 7 · MinIO · FastAPI (uvicorn) ·
#         Celery worker · Aiogram bot (ixtiyoriy) · nginx + ikkala SPA.
# Tashqariga faqat BITTA port chiqadi: 80 (compose uni 8080 ga bog'laydi).
#
# Qurish:  docker compose build
# Ishga:   docker compose up -d

# ─────────────────────────────────────────────────────────────────────────────
# 1-bosqich — ikkala React SPA'ni qurish
# ─────────────────────────────────────────────────────────────────────────────
FROM node:22-bookworm-slim AS web
WORKDIR /web

# Bitta origin: API nisbiy yo'l bo'ladi -> CORS umuman kerak emas.
# Bu BUILD-TIME almashtirish (import.meta.env), runtime'da o'zgartirib bo'lmaydi.
ENV VITE_API_URL=/api/v1

COPY student/package.json student/package-lock.json ./student/
COPY admin/package.json   admin/package-lock.json   ./admin/
RUN npm ci --prefix student && npm ci --prefix admin

COPY student/ ./student/
COPY admin/   ./admin/

# TARTIB MUHIM: student BIRINCHI — uning --emptyOutDir'i /srv/www/admin'ni o'chirib yuboradi.
# `npm run build` EMAS: u `tsc --noEmit` ni image qurish yo'liga qo'yadi (ixtiyoriy tekshiruv
# image build'ini yiqitmasligi kerak). Vite'da `--root` yo'q — shuning uchun `cd`.
RUN cd /web/student && npx vite build --outDir /srv/www       --emptyOutDir \
 && cd /web/admin   && npx vite build --outDir /srv/www/admin --base=/admin/ --emptyOutDir

# ─────────────────────────────────────────────────────────────────────────────
# 2-bosqich — MinIO binari
# dl.min.io endi 410 Gone qaytaradi va Docker Hub'dagi minio/minio o'chirilgan.
# quay.io hozircha yagona tirik manba; relizni QAT'IY pin qilamiz.
# ─────────────────────────────────────────────────────────────────────────────
FROM quay.io/minio/minio:RELEASE.2025-09-07T16-13-09Z AS minio

# ─────────────────────────────────────────────────────────────────────────────
# 3-bosqich — ishchi image
# ─────────────────────────────────────────────────────────────────────────────
# DIQQAT: `-bookworm` suffiksi SHART. Yalang'och `python:3.11-slim` endi Debian 13
# (trixie), u bilan quyidagi `bookworm-pgdg` apt suite'i mos kelmaydi.
FROM python:3.11-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    LANG=en_US.utf8 \
    UVICORN_WORKERS=4 \
    PGDATA=/var/lib/postgresql/data \
    PATH=/usr/lib/postgresql/16/bin:$PATH

RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends ca-certificates curl gnupg locales; \
    # PostgreSQL klasteri en_US.utf8 bilan initdb qilinadi. Locale bo'lmasa server
    # "configuration file contains errors" bilan ishga tushmaydi (~4 MB turadi).
    localedef -i en_US -c -f UTF-8 -A /usr/share/locale/locale.alias en_US.UTF-8; \
    # Debian bookworm main'da faqat PostgreSQL 15 bor — PGDG repo MAJBURIY.
    install -d /usr/share/postgresql-common/pgdg; \
    curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc \
      -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc; \
    echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt bookworm-pgdg main" \
      > /etc/apt/sources.list.d/pgdg.list; \
    # postgresql-16 postinst BUILD paytida klaster yaratadi — bizga kerak emas
    # (data dir runtime'da volume'dan keladi).
    mkdir -p /etc/postgresql-common; \
    echo 'create_main_cluster = false' > /etc/postgresql-common/createcluster.conf; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
        postgresql-16 postgresql-16-pgvector \
        redis-server \
        nginx \
        supervisor; \
    rm -rf /var/lib/apt/lists/*

# Barcha 78 bog'liqlik arm64/amd64 uchun tayyor wheel'ga tushadi —
# build-essential/libpq-dev kerak emas (asyncpg libpq'siz ishlaydi).
COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --only-binary=:all: -r /tmp/requirements.txt

COPY --from=minio /usr/bin/minio /usr/local/bin/minio

COPY backend/ /app/backend/
COPY --from=web /srv/www /srv/www

COPY docker/nginx.conf       /etc/nginx/nginx.conf
COPY docker/supervisord.conf /etc/supervisor/supervisord.conf
COPY docker/entrypoint.sh    /usr/local/bin/entrypoint.sh
COPY docker/wait-for.sh      /usr/local/bin/wait-for.sh
RUN chmod +x /usr/local/bin/entrypoint.sh /usr/local/bin/wait-for.sh

WORKDIR /app/backend

# 80 — nginx (student `/`, admin `/admin/`, API `/api/`, MinIO `/student-documents/`).
# Postgres/Redis/MinIO faqat 127.0.0.1 da, tashqariga CHIQMAYDI.
EXPOSE 80

VOLUME ["/var/lib/postgresql/data", "/data"]

HEALTHCHECK --interval=15s --timeout=5s --start-period=120s --retries=5 \
  CMD curl -fsS -o /dev/null http://127.0.0.1/health || exit 1

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["/usr/bin/supervisord", "-c", "/etc/supervisor/supervisord.conf"]
