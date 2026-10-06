#!/bin/bash
set -euo pipefail
sudo_() { sudo "$@"; }
echo "pgvector pkg: $(dpkg -s postgresql-16-pgvector 2>/dev/null | grep -c '^Status: install ok')"
if [ "$(dpkg -s postgresql-16-pgvector 2>/dev/null | grep -c '^Status: install ok')" != 1 ]; then
  sudo_ apt-get install -y -q postgresql-16-pgvector >/tmp/pgv.log 2>&1 && echo "pgvector installed"
fi
exists=$(sudo_ -u postgres psql -At -c "select count(*) from pg_database where datname='ttpu_placement'")
role=$(sudo_ -u postgres psql -At -c "select count(*) from pg_roles where rolname='ttpu_app'")
echo "db exists=$exists role exists=$role"
umask 077
[ -s ~/ttpu_placement/.db.secret ] || printf "POSTGRES_PASSWORD=%s\n" "$(openssl rand -hex 24)" > ~/ttpu_placement/.db.secret
PW=$(cut -d= -f2 ~/ttpu_placement/.db.secret)
if [ "$role" = 0 ]; then
  sudo_ -u postgres psql -v ON_ERROR_STOP=1 -q -c "CREATE ROLE ttpu_app LOGIN PASSWORD '$PW'"
  echo "role created"
fi
if [ "$exists" = 0 ]; then
  sudo_ -u postgres psql -v ON_ERROR_STOP=1 -q -c "CREATE DATABASE ttpu_placement OWNER ttpu_app ENCODING 'UTF8' TEMPLATE template0"
  sudo_ -u postgres psql -v ON_ERROR_STOP=1 -q -d ttpu_placement -c "CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS pgcrypto"
  echo "db created"
fi
PGPASSWORD="$PW" psql -h localhost -U ttpu_app -d ttpu_placement -At -c "select extname||' '||extversion from pg_extension order by 1"
