# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

TTPU (Turin Polytechnic University in Tashkent) student employment / placement CRM. Three apps in one repo:

- `backend/` — FastAPI (Python 3.11, async SQLAlchemy 2.0), PostgreSQL 16 + pgvector, Celery + Redis, MinIO, Aiogram 3 Telegram bot, Gemini AI behind an adapter.
- `student/` — React 19 + Vite + Tailwind 4 SPA served at `/`.
- `admin/` — same stack, staff SPA served at `/admin/`.

Code comments, docs, commit messages and UI copy are in **Uzbek** — keep writing them in Uzbek. Commits use conventional prefixes with Uzbek text, e.g. `fix(bot): ...`, `feat(ro'yxat): ... (qaror KR)`.

## Commands

### Run the stack

- **All-in-one container (default):** from repo root, `cp .env.example .env && docker compose up -d --build` → student `http://localhost:8080/`, admin `/admin/`. The image contains Postgres, Redis, MinIO, API, worker, beat, bot (only if `RUN_BOT=true`) and nginx under supervisord (`docker/supervisord.conf`). `docker/entrypoint.sh` runs `alembic upgrade head` and `scripts.seed` on start. No bind mount — code changes need a rebuild or `docker cp`.
- **Multi-container dev stack (live reload):** `backend/docker-compose.yml` (db/redis/minio/api/worker/bot/gateway, `.:/app` mounted).
  - On this machine the work project's containers already hold ports 6379/8000. Don't stop them; start with an override file that sets `ports: !reset []` on `redis` and `api`: `docker compose -f docker-compose.yml -f <override>.yml up -d db redis api`.

### Backend (from `backend/`)

Tests hit a real Postgres (default host `db`), so run them inside the dev `api` container:

```bash
docker compose exec -T api python -m pytest -q                       # full suite
docker compose exec -T api python -m pytest -q tests/test_m41.py     # one file
docker compose exec -T api python -m pytest -q tests/test_m41.py -k polite   # one test
ruff check app tests scripts main.py
alembic upgrade head
alembic downgrade -1 && alembic upgrade head   # CI checks every new migration round-trips
python -m scripts.seed                         # must be idempotent (CI runs it twice)
docker compose exec -T api python scripts/pilot.py   # 38-step end-to-end flow
```

Test files are named by milestone (`test_m0.py` … `test_m41.py`), not by module. `test_m9` downgrades the schema to 0004 and back — never run it against a DB with a live worker attached (it deadlocks).

### Frontends (from `student/` or `admin/`)

- `npm run dev` — Vite dev server.
- `npm run build` — this is the **check**: `check:locales` (uz/ru/en key parity), `check:guards` (source guards in `scripts/check-guards.mjs`), `tsc --noEmit`, then vite build. There is no frontend test framework.
- **Deploying into the running `ttpu` container** must use the Dockerfile's flags, not `npm run build` output (that produces `/assets/` paths and points at `localhost:8000`):
  - admin: `VITE_API_URL=/api/v1 npx vite build --base=/admin/ --outDir <tmp>` → `docker cp <tmp>/. ttpu:/srv/www/admin/`
  - student: `VITE_API_URL=/api/v1 npx vite build --outDir <tmp>` → `docker cp <tmp>/. ttpu:/srv/www/`
  - Verify: the bundle contains no `localhost:8000`, admin `index.html` references `/admin/assets/`.

### CI (`.github/workflows/ci.yml`)

Nginx log guard (`node scripts/check-nginx-logs.mjs`) → ruff → compileall → migration head + last-step round trip → seed ×2 → pytest → `scripts.prune` dry run; plus `npm run build` for both apps. Branch protection requires the aggregate `ci-ok` job. `main` is protected: work goes branch → PR → auto-merge. To reproduce CI locally, run under `env -i` with only the variables from `ci.yml` (`ENVIRONMENT=staging`, fake `GEMINI_API_KEY`, etc.) — the container's own env has hidden failures before.

## Architecture

### Backend layering

`api/v1/endpoints/*` (thin routers, aggregated in `api/v1/api.py`) → `services/*_service.py` (all business logic) → `models/*` (ORM). `schemas/` holds Pydantic DTOs. `core/` holds cross-cutting pieces: `config` (pydantic settings), `database`, `security` (JWT, Telegram auth, `get_acting_user`), `permissions` (the `Perm` enum + role→permission matrix), `audit`, `i18n`, `storage` (MinIO), `delivery`/`notifications`/`mailer`, `ratelimit`, `tokens`, `academic` (course year from cohort year).

- **Roles** are `STUDENT`, `PLACEMENT_OFFICER`, `DEPARTMENT_HEAD`, `SUPER_ADMIN`. Authorization checks go through explicit `Perm` values in `core/permissions.py`. `SUPER_ADMIN` is a technical role and deliberately does not get business permissions implicitly.
- **Migrations** live in `backend/alembic/versions/` as sequential `00NN_*.py`. ORM models must match them. Values that change yearly (programmes/majors, regions, skills) are rows in `catalog_items`, never PG enums.

### Telegram bot (`app/bot/`)

- The bot is the primary registration channel. It does **not** touch the DB. It calls the backend over HTTP via `bot/api_client.py` with `Authorization: Bearer <TELEGRAM_BOT_TOKEN>` + `X-Telegram-Id`, and the backend acts as that user.
- Router order in `bot_instance.build_dispatcher()` matters: `registration` first, the stale-button catch-all last. Tests share one dispatcher instance (`tests/_helpers.dispatcher()`), because aiogram routers can't be attached twice.
- Registration is one server-driven survey. Step order is defined **only** in `registration_service.next_step()`; handlers ask whatever the server returns next. The main menu is shown only to students verified against the dean's registry (`registry_service`; staff upload it on the admin "Talabalar reestri" page from the template, or the server script `scripts/import_registry.py` reads the dean's raw Excel — both write through `registry_import.replace_snapshot`, qaror LH).
- A button left on screen after its step is treated as a bug. Use `close_buttons` / `clear_prompt` from `bot/texts.py`.

### Texts and i18n

- Backend and bot share one catalog: `backend/app/locales/{uz,ru,en}.json`, accessed via `core.i18n.t()` (`tr` in the bot). Don't hardcode strings in the bot. `test_locale_files_have_identical_keys` and `test_student_texts_are_polite_and_translated` enforce this.
- Frontends have their own `src/locales/{uz,ru,en}.json`, parity checked at build. i18n falls back to `uz` silently, so a key added in one language only shows Uzbek to everyone else.
- Tone toward students (decision KS): warm and formal, using "siz", "iltimos", "rahmat". No caps for emphasis. Error messages say how to fix the problem instead of blaming the student. Keep the same tone in all three languages.

### Notifications: transactional outbox

Never send Telegram or email messages directly from business code. `outbox_service.enqueue()` adds a `notification_outbox` row in the **caller's transaction** and does not commit. The Celery beat task drains the outbox after commit. Delivery returns `core.delivery.SendResult` (falsy on failure, with an `ambiguous` flag for timeouts). Delivery is at-least-once. `dedup_key` only stops internal duplicates. The `PLATFORM` channel is never sent (it's shown in the in-app list). Telegram 429s are retried after the flood wait.

### Workers (`app/workers/`)

Celery queues are `verification`, `shortlisting`, `default`. Beat runs outbox drain, follow-ups and the embedding backfill.

- **Path A — document verification:** MinIO → PII mask → Gemini → confidence thresholds (`DOC_VERIFY_*`).
- **Path B — shortlisting:** SQL filter → pgvector HNSW cosine search → LLM score, weighted by the `MATCH_W_*` settings, with explanations from `services/match_explain.py`.

### AI pipeline (`app/ai_pipeline/`)

- Every AI call goes through `get_ai_provider()` (`factory.py`). With `AI_PROVIDER=gemini` and `ANTHROPIC_API_KEY` set it returns a fallback chain (qaror LI): Gemini (its own model chain) → Claude Haiku (`claude-haiku-5-5`) → Claude Sonnet (last resort, daily-capped). Without the key it is Gemini only; `AI_PROVIDER=local` uses an OpenAI-compatible vLLM or Ollama server. Embeddings are Gemini/local only — never Claude.
- PII such as names, phone numbers and passport data stays in Postgres. The model only sees anonymous tokens (`pii_masker.py`). The external AI policy is to send content, not attribution.
- Embeddings are `vector(768)`, tied to `EMBEDDING_DIM`. Changing providers or dimensions requires a migration plus `scripts/reembed.py`.
- **Tests never call real AI.** `tests/conftest.py` autouse-patches `get_ai_provider` in every module listed in `AI_CALL_SITES`. If you add a new module that imports `get_ai_provider`, add it to that tuple. A test fails otherwise.

### Employer access

Companies view candidate lists through tokenized, passwordless links (`/api/v1/employer/<token>`). The token is masked in uvicorn logs (`main._MaskEmployerToken`) and in nginx `log_format` (CI guard). Errors on that path render as HTML, not JSON.

## Design record

- **Decisions** are lettered codes (A … KS, cited in commits and comments as "qaror X"). They are recorded with their rationale in `docs/employment-crm-spec.md` §4. Check there before changing established behavior.
- **Progress** per milestone and the status table live in `docs/implementation-progress.md`. The current roadmap is `docs/12-haftalik-reja.md`.
- **Guards** in `scripts/check-guards.mjs` and the regression tests each document the real defect that motivated them. If a guard fails, read its `why` text before changing it.
