#!/bin/sh
# Yangi tizim xizmatlari uchun: .env ni yuklab, backend papkasida buyruqni ishga tushiradi.
set -a; . /home/giga/ttpu_placement/.env; set +a
export PATH=/home/giga/ttpu_placement/venv/bin:/home/giga/ttpu_placement/bin:/usr/bin:/bin PYTHONUNBUFFERED=1
cd /home/giga/ttpu_placement/app/backend
exec "$@"
