# Production server — marketing.polito.uz (Docker'siz, qaror LC)

Server `10.10.2.215` (`turin-social`, Ubuntu 24.04) **umumiy**: unda boshqa
loyihalar ham ishlaydi. Yangi tizim faqat o'z papkasi, bazasi, Redis raqami va
portlari bilan ishlaydi; umumiy Postgres/Redis/nginx'ning boshqa qismlariga
tegilmaydi.

| Nima | Qayerda |
|---|---|
| Kod | `/home/giga/ttpu_placement/app/backend`, frontendlar `…/www` (admin `…/www/admin`) |
| Muhit | `/home/giga/ttpu_placement/.env` (600; sirlar `mkenv.sh` bilan serverda yaratiladi — bot tokeni va Gemini kaliti muhitdan) |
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

**Claude zaxirasi (qaror LI):** mavjud `.env` ga `ANTHROPIC_API_KEY=<kalit>` qatorini qo'shing
(`chmod 600` saqlanadi) va xizmatlarni qayta ishga tushiring. Kalit bo'lmasa AI faqat Gemini'da
ishlaydi. Sarf: admin "Ops" → "AI sarfi" (javob bergan modellar, Claude ≈ $).

`seed` ni prodda ishga TUSHIRMANG (demo talabalar va xodimlar yaratadi).
Xodim: `run.sh python -m scripts.create_superadmin --username …` → parol havolasi.

## Holat (2026-10-06)

- Prod `marketing.polito.uz` — shu tizim; bot `@ttpu_career_center_bot`.
- `ENVIRONMENT=staging`: production rejimi `SMTP_HOST` siz ishga tushmaydi. SMTP
  ma'lumoti kelgach `.env` da `ENVIRONMENT=production` + `SMTP_*` va
  `sudo supervisorctl restart ttpu-new:*`.
- Xodimlar: faqat `super` (SUPER_ADMIN). Ishchi hisoblar "Xodimlar" bo'limida
  yaratiladi (parol havolasi, birinchi kirishda 2FA).

## Eski tizim (ttpu_crm) — o'chirilgan

Eski Django tizimidan ko'chirish bir marta bajarilgan (qaror LC): eski bot2
to'xtatildi, yakuniy zaxira olindi, `scripts.import_legacy` bilan ko'chirildi
(manba va yangi baza sonlari teng, fayl xeshlari tekshirilgan), `marketing`
sayti shu tizimga o'tkazildi. Keyin egasining so'rovi bilan eski kod
(`/home/giga/ttpu_crm`), uning supervisor dasturlari va GitHub runner
o'chirildi — **qaytish skripti yo'q**; eski kod GitHub'da (`humoyun-dev/ttpu_crm`).

Saqlangan:

| Nima | Qayerda |
|---|---|
| Eski baza | umumiy Postgres: `crm_server` (rol `crm_user`) — o'zgartirilmagan |
| Baza dump'lari, media (195 MB) | `/home/giga/backups/ttpu_crm_*`, `/home/giga/backups/ttpu_cutover_*` |
| Git'da bo'lmagan fayllar (eski `.env` — `crm_user` paroli, `db.sqlite3`), eski supervisor sozlamalari | `/home/giga/backups/ttpu_crm_code_*/untracked.tgz` |
| O'chirilgan eski xodim hisoblari (JSON) | `/home/giga/backups/ttpu_cutover_*/deleted_staff_*.json` |

Yangi tizimga ko'chirilmagan (mosi yo'q) — `crm_server` da: qabul boti
(`bot1_*`), induction baholari (`q1`), audit va AI xarajat jurnallari.

Qayta ko'chirish kerak bo'lsa: arxivdagi `.env` dan `crm_user` paroli va
`media.tar.gz` ochilgan papka bilan
`LEGACY_DATABASE_URL=… LEGACY_MEDIA_ROOT=… run.sh python -m scripts.import_legacy --dry-run`
(idempotent; avval quruq yugurish).
