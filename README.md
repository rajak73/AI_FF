# SkillMatch

[![CI](https://github.com/rajak73/AI_FF/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/rajak73/AI_FF/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
![FastAPI](https://img.shields.io/badge/FastAPI-Python-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-cache-DC382D?logo=redis&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-frontend-000000?logo=nextdotjs&logoColor=white)
[![CodeQL](https://github.com/rajak73/AI_FF/actions/workflows/codeql.yml/badge.svg?branch=main)](https://github.com/rajak73/AI_FF/actions/workflows/codeql.yml)
[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/rajak73/AI_FF/badge)](https://securityscorecards.dev/viewer/?uri=github.com/rajak73/AI_FF)

📐 **Architecture:** see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for diagrams, the data model and key design decisions.

Job & internship discovery + skill-fit platform. See the BRD for full product context.

This repo currently implements:
- **Phase P0 — Foundations**: repo scaffolding, the core data model, and the
  auth skeleton (phone OTP + Google OAuth).
- **Phase P1 — Profile & Supply**: deterministic resume parsing (no LLM call),
  a domain-agnostic skill taxonomy with alias/fuzzy matching, guided profile
  entry, and a live job-ingestion pipeline against the real Greenhouse public
  job-board API (17 real companies seeded, ~3,000 real live jobs ingested and
  verified idempotent on repeat fetch).
- **Phase P2 — Matching**: a deterministic fit score per user and job
  (strong/good/stretch/weak, with a "why this score" breakdown), the ranked
  feed, saved jobs and a three-step onboarding for new accounts.
- **Phase P3 — Trust & alerts**: liveness + face-embedding dedupe, college
  email verification, session/device limits, job alerts (with a history of
  sent alerts at `/alerts`) and an admin abuse queue.

Payments and the wider admin UI are not built yet.

## Stack
- API: FastAPI (Python 3.11), SQLAlchemy 2.0 (async), Alembic, PostgreSQL + pgvector, Redis
- Web: Next.js (App Router), TypeScript, Tailwind
- Local dev: Docker Compose

## Local setup

```bash
cp apps/api/.env.example apps/api/.env
cp apps/web/.env.example apps/web/.env

docker compose up -d postgres redis

cd apps/api
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
python -m app.db.seed   # starter skill taxonomy + candidate Greenhouse sources
uvicorn app.main:app --reload

# in another terminal
cd apps/web
npm install
npm run dev
```

Or run everything through Compose (API, worker, scheduler, web, postgres, redis):

```bash
docker compose up -d --build
docker compose exec api alembic upgrade head
docker compose exec api python -m app.db.seed
```

- API: http://localhost:8000 (docs at `/docs`)
- Web: http://localhost:3000

Google sign-in is optional. The login and signup pages show a Google button once
`NEXT_PUBLIC_GOOGLE_CLIENT_ID` in `apps/web/.env` holds a real OAuth web client ID. Put the
same ID in `GOOGLE_CLIENT_ID` in `apps/api/.env`, add the web origin
(`http://localhost:3000` locally) to the client's Authorized JavaScript origins in Google
Cloud Console, and restart the web app (Next.js reads `NEXT_PUBLIC_` values when it starts
or builds). Without them the button stays hidden and the API answers Google sign-in with
"Google sign-in is not set up on this server."

The `worker` service processes on-demand jobs (e.g. recompute a single
user's matches right after a profile edit). The `scheduler` service
(`docker compose up -d scheduler`, `app/scheduler.py`) is what actually
drives the periodic jobs on a loop — nightly match recompute, daily/weekly
digest emails, deadline reminders, and the 90-day selfie-retention purge
(BRD US-2.1 AC4) — by enqueueing them onto the same queues the worker
consumes. Without the `scheduler` service running, none of those periodic
jobs fire on their own. For a one-off manual run of any of them outside
the schedule, see the `docker compose run worker python -m app.tasks...`
commands documented in `app/tasks/matching_tasks.py` and
`app/tasks/alert_tasks.py`.

In development, OTPs are logged to the API console rather than sent via SMS
(`OTP_DEV_LOG_ONLY=true` in `.env`) — no SMS provider is wired up yet. Codes
are only logged when `ENV=development`; in any other environment they are
never written to logs.

## What is simulated in this build

No outside provider is wired in yet, so these parts work end to end but
deliver nothing:

- **Phone OTP**: there is no SMS sender. With `OTP_DEV_LOG_ONLY=true` and
  `ENV=development` the code is written to the API log; anywhere else it is
  not delivered.
- **College email codes** (US-2.3): generated and checked, but never emailed.
  Like phone OTPs, they appear in the log only in development.
- **Face checks**: `FACE_PROVIDER=dev` is the only provider. `DevFaceProvider`
  derives the embedding from the image bytes (or a `FACE:<token>` marker), so
  the duplicate-face block can be tested, but no real face is analysed.
- **Alerts**: the email, push and WhatsApp channels only log the message while
  `ALERTS_DEV_LOG_ONLY=true` (and mark it sent); with it off they mark it
  failed. Notifications are still stored, and `GET /api/v1/alerts/notifications`
  lists them.

The API logs a warning at start-up in production while any of these is on.

## Production configuration

- `ENV=production` makes the API refuse to start unless `JWT_SECRET` is a
  random value of at least 32 characters (the default placeholder is rejected).
  It also logs a warning while `OTP_DEV_LOG_ONLY`, `FACE_PROVIDER=dev` or
  `ALERTS_DEV_LOG_ONLY` are still on, since those are dev stand-ins.
- `CORS_ORIGINS`: comma-separated list of the web app's origins.
- `TRUSTED_PROXY_HOPS`: number of reverse proxies in front of the API. The
  client IP for OTP rate limits and session checks is taken from
  `X-Forwarded-For` only for that many hops (default 0 = socket address).
- Login hardening: each OTP (and institution email code) allows
  `OTP_MAX_VERIFY_ATTEMPTS` wrong guesses (default 5) before it is burned;
  refresh-token rotation locks the token row, so a token can be exchanged once.
- The API image installs runtime dependencies only and runs as a non-root
  user. The Compose file is for local development (bind-mounted source,
  `--reload`) and runs those containers as root so the mounted folder is
  writable.

## Tests

One-time setup, from the repo root with the Compose Postgres running — the tests default to a `skillmatch_test` database that Compose does not create, and they build the schema with `create_all`, which needs the `vector` extension:

```bash
docker compose exec postgres createdb -U skillmatch skillmatch_test
docker compose exec postgres psql -U skillmatch -d skillmatch_test -c "CREATE EXTENSION IF NOT EXISTS vector"
```

> **Warning:** the tests drop every table in the database `TEST_DATABASE_URL` points at, so it must never point at the dev database.

```bash
cd apps/api
ruff check .
mypy app
pytest
```

Most tests need the Compose Postgres (with the `pgvector` extension) on port 5433. The tests use fakeredis for the async Redis client, but `PUT /api/v1/profile` and `PUT /api/v1/profile/preferences` enqueue through RQ on a real connection, so the Compose Redis must be up too — otherwise `tests/test_profile_api.py` fails with a Redis `ConnectionError`. CI (`.github/workflows/ci.yml`)
runs ruff, mypy, migrations and pytest for the API, and lint, typecheck and
build for the web app.

## Auth flow implemented
- `POST /api/v1/auth/otp/request` — request an OTP for a phone number (rate-limited)
- `POST /api/v1/auth/otp/verify` — verify OTP, creates account on first use or logs in on repeat use
- `POST /api/v1/auth/google` — Google ID token sign-in, creates or links by verified email
- `POST /api/v1/auth/refresh` — rotates refresh token
- `POST /api/v1/auth/logout` — revokes a refresh token
- `GET /api/v1/auth/me` — current user (requires bearer access token)

## Profile & jobs (P1)
- `POST /api/v1/profile/resume` — upload PDF/DOCX (≤5MB), returns a draft with
  a confidence flag per field for the user to review — nothing is persisted yet
- `PUT /api/v1/profile` — persists a confirmed profile (also the guided
  manual-entry save path); replaces the user's skill set and remaps free-text
  skill names against the taxonomy
- `GET /api/v1/profile`, `GET /api/v1/profile/strength`, `PUT /api/v1/profile/preferences`
- `GET /api/v1/jobs` — keyword/location/job-type filtered list, newest first;
  a signed-in caller can also filter by fit bucket (`fit_bucket=strong` etc.)
- `GET /api/v1/admin/*` — source health, job moderation list, pending-skill
  promotion, the abuse queue and institution domains; gated by
  `users.is_admin`. Only the abuse queue and institution domains have a page
  (`/admin/abuse`). The
  moderation list shows `quarantined` jobs, but nothing sets that status yet,
  so it is empty.

Job ingestion pulls live from the real Greenhouse public job-board API
(`app/services/ingestion/`) — a pluggable `Connector` interface so
Lever/Ashby/etc. can be added later. Re-fetch idempotency is keyed off each
connector's own `external_id` (not fuzzy text matching, which is reserved for
genuine cross-source duplicate detection — see `ingestion/dedupe.py`).

## Repo layout
```
apps/api/   FastAPI service (app/, alembic/, tests/)
apps/web/   Next.js PWA (app/, lib/)
```

## Decisions log
Open BRD decisions (D1–D7) were accepted at the BRD's own recommended defaults
for this build (no Aadhaar/KYC in V1; liveness + face-embedding dedupe instead;
single city/college cluster launch; B2B2C cohort module planned; PWA-first).
Legal/DPDP sign-off is still a real prerequisite before any identity or
biometric data collection ships to real users.

## Contributing

Pull requests are welcome. Issues labelled [good first issue](https://github.com/rajak73/AI_FF/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22) touch a few files and
say where to start and how to test; [help wanted](https://github.com/rajak73/AI_FF/issues?q=is%3Aissue+is%3Aopen+label%3A%22help+wanted%22) issues are bigger and come with a
suggested approach. Comment on one to claim it, then follow [CONTRIBUTING.md](CONTRIBUTING.md). Found a bug or have an idea? Open an issue.
