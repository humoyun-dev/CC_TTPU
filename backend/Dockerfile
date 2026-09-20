FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Tizim bog'liqliklari (asyncpg, cryptography, Pillow uchun)
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential libpq-dev curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY . .

EXPOSE 8000

# Bitta jarayon mashinaning BITTA yadrosini ishlatadi (GIL). Son
# `UVICORN_WORKERS` bilan boshqariladi; `DB_POOL_SIZE` hisobi shunga
# bog'liq (`app/core/config.py` dagi izohga qarang).
ENV UVICORN_WORKERS=4
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port 8000 --workers ${UVICORN_WORKERS} --proxy-headers --forwarded-allow-ips='*'"]
