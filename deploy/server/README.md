# Production server — marketing.polito.uz (Docker'siz, qaror LC)

Server `10.10.2.215` (`turin-social`, Ubuntu 24.04) **umumiy**: unda boshqa
loyihalar ham ishlaydi. Yangi tizim faqat o'z papkasi, bazasi, Redis raqami va
portlari bilan ishlaydi; umumiy Postgres/Redis/nginx'ning boshqa qismlariga
tegilmaydi.

| Nima | Qayerda |
|---|---|
| Kod | `/home/giga/ttpu_placement/app/backend`, frontendlar `…/www` (admin `…/www/admin`) |
| Muhit | `/home/giga/ttpu_placement/.env` (600; sirlar `mkenv.sh` bilan serverda yaratilgan) |
| Python | `/home/giga/ttpu_placement/venv` (3.12) |
| Baza | umumiy Postgres 16: `ttpu_placement`, rol `ttpu_app`, pgvector 0.6 (`prep_db.sh`) |
| Redis | umumiy, **7-baza** |
| MinIO | `127.0.0.1:9107` (konsol 9108), ma'lumot `…/minio-data`, KMS kaliti `.env` da — **zaxira bilan birga saqlang** |
| API | `127.0.0.1:9106` (uvicorn, 2 worker) |
| Xizmatlar | supervisor guruhi `ttpu-new` (`supervisor-ttpu-new.conf`), jurnallar `…/logs/` |
| nginx | `conf.d/ttpu-new.conf` (http ta'riflari — sites'dan OLDIN o'qilishi shart), `snippets/ttpu-new-app.conf`, `sites-available/marketing` (8084) va sinov `ttpu-new` (9109) |

TLS universitet shlyuzida tugaydi (https → 8084). Shuning uchun `.env` da
`MINIO_SECURE=false` (ichki), `MINIO_PUBLIC_SECURE=true` (brauzerga havola).

## Kodni yangilash

```bash
# lokal: frontendlar Dockerfile bayroqlari bilan
(cd student && VITE_API_URL=/api/v1 npx vite build --outDir <tmp>/www)
(cd admin && VITE_API_URL=/api/v1 npx vite build --base=/admin/ --outDir <tmp>/www/admin)
COPYFILE_DISABLE=1 tar czf backend.tgz $(git ls-files backend)   # ._* fayllar bo'lmasin!
# server:
tar xzf backend.tgz -C ~/ttpu_placement/app && find ~/ttpu_placement/app -name '._*' -delete
~/ttpu_placement/venv/bin/pip install -r ~/ttpu_placement/app/backend/requirements.txt
~/ttpu_placement/bin/run.sh alembic upgrade head
sudo supervisorctl restart ttpu-new:*
```

`seed` ni prodda ishga TUSHIRMANG (demo talabalar va xodimlar yaratadi).
Xodim: `run.sh python -m scripts.create_superadmin --username …` → parol havolasi.

## Eski tizimdan o'tish (2026-10-06)

`cutover.sh` bir marta bajarilgan: eski `ttpu-bot2` to'xtatildi (autostart
o'chirilgan), eski baza yakuniy zaxirasi olindi, `scripts.import_legacy`
bilan ko'chirildi (sonlar va fayl xeshlari tekshirilgan), `marketing` sayti
yangi tizimga o'tkazildi. Zaxiralar: `/home/giga/backups/ttpu_crm_*`,
`/home/giga/backups/ttpu_cutover_*` (eski nginx/supervisor sozlamalari bilan).

**Qaytish:** `bash ~/ttpu_placement/rollback.sh` — eski nginx sozlamasi va
eski bot2 qaytadi (eski `ttpu_crm` va `ttpu-dashboard` ishlab turibdi).

Eski tizimda qolgan, yangisiga ko'chirilmagan: qabul boti (`bot1_*`
jadvallari), induction baholari (`q1`), audit va AI xarajat jurnallari — eski
`crm_server` bazasida va zaxirada.
