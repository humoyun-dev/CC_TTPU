#!/bin/sh
# Ko'chirish uchun eski baza manzili — parol eski .env dan, URL-kodlangan.
PW=$(grep -E '^POSTGRES_PASSWORD=' /home/giga/ttpu_crm/server/.env | cut -d= -f2-)
export LEGACY_DATABASE_URL="postgresql+asyncpg://crm_user:$(python3 -c 'import sys,urllib.parse;print(urllib.parse.quote(sys.argv[1],safe=""))' "$PW")@127.0.0.1:5432/crm_server"
export LEGACY_MEDIA_ROOT=/home/giga/ttpu_crm/server/media
exec /home/giga/ttpu_placement/bin/run.sh "$@"
