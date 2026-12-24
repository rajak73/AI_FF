# SkillMatch architecture

This guide describes how the code in this repository works today. File paths
are relative to the repository root.

## Overview

SkillMatch is a job and internship discovery app: users build a profile
(optionally from an uploaded resume), jobs are ingested from public job boards,
and each user's profile is scored against every live job. The README lists
Phase P0 (data model, phone OTP and Google sign-in) and Phase P1 (resume
parsing, skill taxonomy, Greenhouse ingestion) as implemented, and names the
matching engine, payments and a full admin UI as later phases (P2+). The code
already contains a first matching engine (`MODEL_VERSION = "p2-v1"` in
`apps/api/app/models/match.py`) and P3 modules for alerts and identity
verification; payments are not present.

## System diagram

```mermaid
flowchart LR
    browser["Browser: Next.js web app (apps/web)"]
    api["FastAPI API (apps/api/app/main.py)"]
    pg[("PostgreSQL 16 + pgvector")]
    redis[("Redis 7")]
    worker["RQ worker (app/worker.py)"]
    scheduler["Scheduler loop (app/scheduler.py)"]
    gh["Greenhouse public job-board API"]
    uploads[("Local uploads/ folder (resumes, selfies)")]

    browser -- "REST /api/v1, bearer JWT" --> api
    api -- "SQLAlchemy async (asyncpg)" --> pg
    api -- "OTP codes, rate limits" --> redis
    api -- "enqueue jobs on 'matching' / 'alerts' queues" --> redis
    api -- "save_resume_file / save_selfie_file" --> uploads
    api -- "admin-triggered source run (httpx)" --> gh
    scheduler -- "enqueue periodic jobs" --> redis
    redis -- "dequeue" --> worker
    worker -- "compute matches, write notifications" --> pg
```

All four Python processes (API, worker, scheduler) are built from the same
`apps/api` image and are separate services in `docker-compose.yml`. Notification
channels (email, push, WhatsApp) only write log lines in this build
(`apps/api/app/services/alerts/channels.py`); there is no real provider.

## Request flow: resume upload to skill-fit feed

```mermaid
sequenceDiagram
    actor U as User
    participant W as "Web (app/profile/page.tsx)"
    participant A as FastAPI
    participant P as "resume_parser.py"
    participant DB as PostgreSQL
    participant Q as "Redis (RQ 'matching' queue)"
    participant K as "RQ worker"

    U->>W: Choose PDF or DOCX
    W->>A: POST /api/v1/profile/resume (multipart)
    A->>A: Check extension and 5 MB limit
    A->>P: parse_resume(filename, bytes)
    P-->>A: Draft fields, each with "high"/"low" confidence
    A->>A: save_resume_file() to uploads/resumes
    A-->>W: Draft + resume_ref (nothing saved to the profile)
    U->>W: Review and edit draft
    W->>A: PUT /api/v1/profile
    A->>DB: Update profile, replace user_skills (taxonomy match)
    A->>Q: enqueue compute_matches_for_user(user_id)
    A-->>W: Saved profile
    Q->>K: Job
    K->>DB: Score every live job, upsert matches
    K->>Q: enqueue send_instant_alerts if any job became "strong"
    W->>A: GET /api/v1/feed
    A->>DB: Read precomputed matches joined to live jobs
    A-->>W: Items sorted by bucket, score, recency
```

Sources: `apps/api/app/routers/profile.py`, `apps/api/app/services/profile_service.py`,
`apps/api/app/tasks/matching_tasks.py`, `apps/api/app/routers/matches.py`.

## Data model

Key tables only. Other tables include `preferences`, `saved_jobs`,
`job_eligibility`, `identities`, `notifications`, `alert_preferences`,
`refresh_tokens`, `audit_logs`, `abuse_cases` and `institution_domains`
(`apps/api/app/models/`, migrations in `apps/api/alembic/versions/`).

```mermaid
erDiagram
    users ||--o| profiles : has
    users ||--o{ user_skills : has
    skills ||--o{ user_skills : "referenced by"
    companies ||--o{ jobs : posts
    jobs ||--o{ job_skills : lists
    skills ||--o{ job_skills : "referenced by"
    jobs ||--o{ job_sources : "seen in"
    sources ||--o{ job_sources : yields
    users ||--o{ matches : gets
    jobs ||--o{ matches : "scored in"

    users {
        uuid id PK
        string phone_number
        string email
        enum status
        bool is_admin
        datetime last_active_at
    }
    profiles {
        uuid id PK
        uuid user_id
        jsonb education
        jsonb experience
        int total_experience_years
        int profile_strength
        string resume_ref
    }
    skills {
        uuid id PK
        string canonical_name
        jsonb aliases
        enum status "canonical or pending_review"
    }
    user_skills {
        uuid user_id FK
        uuid skill_id FK
        enum proficiency
        enum source
    }
    companies {
        uuid id PK
        string name
        string normalised_name
    }
    jobs {
        uuid id PK
        uuid company_id FK
        string title
        jsonb location
        enum job_type
        enum status
        datetime first_seen_at
        datetime last_seen_at
    }
    job_skills {
        uuid job_id FK
        uuid skill_id FK
        enum requirement_type "required or preferred"
        float weight
    }
    sources {
        uuid id PK
        enum type
        jsonb config
        enum health
        int consecutive_failures
    }
    job_sources {
        uuid job_id FK
        uuid source_id FK
        string external_id
        datetime fetched_at
    }
    matches {
        uuid user_id FK
        uuid job_id FK
        float score
        enum bucket
        jsonb breakdown_json
        string model_version
    }
```

`matches` has a unique constraint on `(user_id, job_id)`
(`apps/api/app/models/match.py`).

## Matching approach

Scoring lives in `apps/api/app/services/matching_service.py`.
`score_job_for_profile()` is a pure function over two snapshots (profile and
job), so it can be unit-tested without a database.

- **Skills:** set overlap of skill IDs. Required-skill coverage is worth 60% and
  preferred-skill coverage 15%. If a job has fewer than 3 required skills, the
  whole 75% moves to preferred coverage. Ingestion currently stores every
  extracted job skill as `preferred` with low confidence
  (`apps/api/app/services/ingestion/pipeline.py`), so ingested jobs are scored
  on preferred coverage.
- **Experience (10%):** 1.0 inside the job's range, 0.8 above the maximum, a
  linear penalty below the minimum, 0 when unknown.
- **Eligibility (10%):** share of rules passed. Only `degree` and `experience`
  rules are actually checked; unknown rule types pass. A failed hard rule caps
  the bucket at `stretch` but leaves the score unchanged.
- **Preferences (5%):** location (or remote), job type and compensation overlap.
  A user with no preferences gets full marks for this part.
- **Buckets:** strong ≥ 75, good ≥ 55, stretch ≥ 35, otherwise weak.

The per-component breakdown (matched and missing skills, eligibility flags,
preference notes) is stored in `matches.breakdown_json` and returned by
`GET /api/v1/jobs/{job_id}/match`.

Skills reach the scorer through the taxonomy in
`apps/api/app/services/skill_service.py`: profile skills are matched by exact
name or alias, then by `rapidfuzz` ratio ≥ 88; anything else is stored as a
`pending_review` skill. Job skills come from scanning the description for
mentions of `canonical` skills only
(`apps/api/app/services/ingestion/normalizer.py`).

Matches are recomputed by the RQ worker after `PUT /profile` and
`PUT /profile/preferences`, after an admin source run that upserted or expired
jobs (`apps/api/app/routers/admin.py`), and once every 24 hours from
`apps/api/app/scheduler.py`.

## Key design decisions

- **Deterministic resume parsing, user confirms.** `resume_parser.py` uses
  `pdfplumber`, `python-docx` and regular expressions with no LLM call; the
  upload endpoint returns a draft and only `PUT /profile` writes to the profile
  (`apps/api/app/routers/profile.py`, README).
- **Matches are materialised, not computed per request.** The worker writes
  `matches`; `GET /feed` only reads them (`apps/api/app/models/match.py`,
  `apps/api/app/routers/matches.py`).
- **No embeddings in matching.** The BRD's 15% semantic-similarity component was
  dropped and folded into required-skill coverage (comment at the top of
  `matching_service.py`). pgvector is used only for 128-dimension face
  embeddings in identity dedupe (`apps/api/app/models/identity.py`,
  `apps/api/app/services/verification/service.py`).
- **Idempotent ingestion keyed by source and external ID.** A re-fetch finds the
  same job through `job_sources (source_id, external_id)`; fuzzy description
  matching (`rapidfuzz` ≥ 85) is used only for a first sighting, to catch the
  same vacancy from another source (`ingestion/pipeline.py`, `ingestion/dedupe.py`).
  Connectors share one `Connector` interface (`ingestion/base.py`); Greenhouse is
  the only one implemented.
- **Unmapped skills are kept, not dropped.** They become `pending_review` rows
  that an admin can promote via `POST /api/v1/admin/skills/{skill_id}/promote`
  (`apps/api/app/models/skill.py`, `apps/api/app/routers/admin.py`).
- **A small scheduler instead of Celery beat or rq-scheduler.** One loop wakes
  every `SCHEDULER_TICK_SECONDS` and enqueues due jobs onto the existing RQ
  queues; last-run times are kept in memory only (`apps/api/app/scheduler.py`).

## Testing and CI

API tests are in `apps/api/tests/` (24 test modules). They cover auth (OTP,
Google, refresh tokens, session and device limits), resume parsing, the skill
taxonomy, ingestion (normalizer, dedupe, eligibility extraction, pipeline),
the pure scoring function, match orchestration, the queue and task wrappers,
the jobs, profile, matches, admin and alerts APIs, and identity verification.
Most tests need a PostgreSQL database with pgvector (`TEST_DATABASE_URL`) and
use `fakeredis` in place of Redis (`apps/api/tests/conftest.py`). The web app
has no test suite.

`.github/workflows/ci.yml` runs on pushes to `main` and on pull requests:

- **api job** (Python 3.11, with `pgvector/pgvector:pg16` and `redis:7-alpine`
  service containers): `pip install -e ".[dev]"`, `ruff check .`, `mypy app`,
  `alembic upgrade head`, `pytest`.
- **web job** (Node 20): `npm ci`, `npm run lint`, `npm run typecheck`,
  `npm run build`.
