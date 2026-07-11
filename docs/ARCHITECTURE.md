# Architecture

## Overview

The Cloud Cost Optimizer & Remediation Engine is a **API-first, layered
Python application**: a FastAPI backend owns every piece of business logic
and is the single source of truth; the Streamlit dashboard is a thin client
that only calls the API and renders what it gets back. Nothing runs, is
computed, or is stored anywhere except inside the backend.

```
┌─────────────────────┐          HTTP/JSON           ┌──────────────────────────┐
│  Streamlit Dashboard │ ─────────────────────────── ▶│      FastAPI Backend      │
│  (dashboard/)        │ ◀─────────────────────────── │      (backend/app/)       │
│  pure API client,    │                               │  all business logic here  │
│  zero business logic │                               └──────────────┬───────────┘
└─────────────────────┘                                               │
                                                                        ▼
                                                          ┌──────────────────────────┐
                                                          │   SQLite (cost_optimizer.db) │
                                                          │   schema owned by Alembic    │
                                                          └──────────────────────────┘
```

Anyone could build a second client (a CLI, a Slack bot, another web app)
against the same API without touching a line of backend code -- that's the
test for "API-first" this project holds itself to.

## Layers (backend/app/)

```
routers/        HTTP boundary only: parse request, call services, shape response
    │             (ingest.py, resources.py, orphaned.py, summary.py, export.py)
    ▼
services.py     Orchestration: ties ingestion -> detection -> remediation
    │             together inside one DB transaction; builds export artifacts
    ├──▶ ingestion/       aws_parser.py, azure_parser.py, common.py
    │       Parses CSV/JSON into normalized dicts. Pure functions, no I/O
    │       beyond reading the bytes handed to them.
    │
    ├──▶ detection/rules.py
    │       Pure functions: one normalized record in, one finding (or None)
    │       out. No side effects, no DB access -- trivially unit-testable.
    │
    └──▶ remediation/generator.py
            Pure function: (provider, resource_type, rule_code, record) ->
            {cli_command, api_logic, warning}. A lookup table, not a
            template engine -- every combination is an explicit, readable
            entry.
    ▼
models.py       SQLAlchemy ORM models -- the only thing that touches the DB
    ▼
database.py     Engine/session setup, SQLite PRAGMAs, Alembic migration runner
```

Everything below `services.py` is intentionally **pure and DB-free** except
`models.py` itself: parsers, rules, and the remediation generator all take
plain dicts in and return plain dicts out. That's why `tests/test_rules.py`,
`test_remediation.py`, `test_aws_parser.py`, and `test_azure_parser.py` need
no database fixture at all -- they call the functions directly.

Cross-cutting concerns live in their own single-purpose modules rather than
being scattered:

| Module | Responsibility |
|---|---|
| `config.py` | Every env-configurable setting, in one `Settings` object |
| `logging_config.py` | Structured logging setup (console + rotating file) |
| `security.py` | Optional `X-API-Key` gate for mutating endpoints |

## Request lifecycle: uploading a billing file

1. `POST /api/ingest/aws` hits `routers/ingest.py`. It validates the
   provider name, file extension, and size (see [API.md](API.md)), then
   hands the raw bytes to `services.ingest_file()`.
2. `services.ingest_file()` picks the right parser (`ingestion/aws_parser.py`
   or `azure_parser.py`), which returns `(normalized_rows, skipped_count)`.
3. For each row: a `BillingRecord` is inserted; `detection/rules.py::evaluate()`
   is run against the normalized dict; if it matches, an `OrphanedResource`
   is inserted and `remediation/generator.py::generate()` produces the
   CLI/SDK text, stored as a `RemediationAction`.
4. The whole batch commits in a single transaction (`db.commit()` once, at
   the end) -- a parse error partway through a file leaves the database
   exactly as it was before the request, never half-ingested.
5. The router returns counts and totals; the dashboard's sidebar renders
   them directly from that response.

## Design decisions

| Decision | Why |
|---|---|
| **SQLite + SQLAlchemy + Alembic**, not Postgres | Free-tier, zero-config, matches the brief exactly ("SQLite, Postgres, or SQL Server Express"). Because all data access goes through the SQLAlchemy ORM with no SQLite-specific query syntax, migrating to Postgres later is a connection-string change, not a rewrite -- see [FUTURE_ENHANCEMENTS.md](FUTURE_ENHANCEMENTS.md). |
| **Rules engine**, not ML/heuristic scoring | Orphan detection needs to be *explainable* -- a FinOps engineer reviewing a decommission recommendation needs to see exactly why a resource was flagged (`rules.py`'s `reason` string) and be able to tune the threshold that triggered it, not trust a black-box score. |
| **Alembic-managed schema**, not `create_all()` | Schema changes are versioned, reviewable, and reversible (`upgrade`/`downgrade`), and the same migrations that ran in development are exactly what would run in any other environment. |
| **Streamlit dashboard**, not a JS SPA | Fastest path to a working, interactive, chart-capable UI in pure Python, keeping the whole stack in one language -- appropriate for this project's scope. It talks to the API over plain HTTP, so nothing stops a future React/Vue frontend from replacing it without touching the backend. |
| **Generated commands, never executed** | The brief asks for CLI *generation*, not automation. Executing destructive cloud commands from a tool with no auth-by-default and no cloud credential handling would be a real safety hazard -- the tool's entire value is a human-reviewable recommendation, not an autonomous actor. |
| **CSV/JSON file upload**, not live billing API polling | Matches the brief's ingestion model directly and keeps the tool credential-free -- it never needs AWS/Azure API keys, only export files a human already has. |

## Architecture review (self-assessment)

A systematic review across eight dimensions was performed as part of this
project's development (see [prompts.md](../prompts.md), Prompt 5, for the
full session). Summary:

| Dimension | Verdict |
|---|---|
| API-first | Solid -- dashboard has zero business logic |
| SQLite design | FK enforcement (`PRAGMA foreign_keys=ON`) and WAL mode enabled at connect time; all FK columns indexed |
| FastAPI best practices | Centralized settings, lifespan-based startup, three global exception handlers, response models on every endpoint |
| Clean structure | Layered as described above; each module has one job |
| Scalability | Pagination (`offset` + `X-Total-Count`) on list endpoints; SQLite is documented as an MVP choice with a clear Postgres migration path |
| Security | Optional API-key gate, upload size cap, configurable CORS, no stack traces ever leaked -- see [LIMITATIONS.md](LIMITATIONS.md) for what's deliberately not implemented |
| Performance | FK indexes added; per-row flush during ingestion is fine at this project's data volumes (documented tradeoff, not "fixed blindly") |
| Maintainability | 109 automated tests, typed throughout, every module documented |

## Observability, error handling & security mechanisms

**Logging** (`app/logging_config.py`): the root logger is configured once
at process start (console + rotating file handler at `backend/logs/app.log`,
format `%(asctime)s | %(levelname)s | %(name)s | %(message)s`). Every layer
logs through `app.*` loggers: request method/path/status/duration (the
middleware in `main.py`), ingestion start/completion/skipped-row counts
(`services.py`), rejected requests (`routers/ingest.py`), and remediation-
template fallback usage (`remediation/generator.py`).

**A non-obvious gotcha this project hit and now guards against**: Alembic's
`env.py` calls `logging.config.fileConfig()` for its own CLI output, which
internally calls `logging.shutdown()` and **closes** any already-open log
handlers as a side effect. Since migrations run programmatically at app
startup -- *after* the app's own logging is configured -- that call would
silently discard the app's handlers, and every log line after the first
startup would go dark. `alembic/env.py` now skips `fileConfig()` whenever it
detects the app's logging is already active
(`app.logging_config.is_configured()`), while standalone `alembic upgrade
head` from a terminal still gets Alembic's normal CLI output. See
`tests/test_migrations_logging.py` and `tests/test_database.py`'s migration
round-trip test for the regression coverage.

**Error handling**: three global exception handlers in `main.py` guarantee
every error response is `{"detail": ...}` JSON, never a raw stack trace --
`RequestValidationError` → 422 with `{"detail", "errors"}`,
`HTTPException` → preserves the raised status/detail, any other unhandled
exception → logged with full traceback server-side, generic 500 to the
client. SQLAlchemy model `@validates` hooks reject invalid `provider` /
`risk_level` / `status` values at the ORM layer too, as defense in depth
beyond Pydantic's request-schema validation.

**Security mechanisms** (`app/security.py`, `app/config.py`; full rationale
in [LIMITATIONS.md](LIMITATIONS.md)):
- Optional `X-API-Key` gate on mutating endpoints only (ingest, reset,
  status change) -- off by default, enabled by setting `COST_OPT_API_KEY`.
- Upload size cap: reads at most `COST_OPT_MAX_UPLOAD_SIZE_MB` (default
  25MB) regardless of the client-supplied `Content-Length` header, closing
  a memory-exhaustion vector.
- CORS origins configurable via `COST_OPT_CORS_ORIGINS`, defaulting to `*`
  for local-dev convenience.

## Data flow: detection to remediation

```
BillingRecord (normalized row)
      │
      ▼
detection/rules.py :: evaluate(record, today)
      │  first matching rule wins (a resource is waste for one
      │  clear reason, or it isn't)
      ▼
finding = {rule_code, reason, risk_level, estimated_monthly_savings}
      │
      ├──▶ stored as OrphanedResource
      │
      ▼
remediation/generator.py :: generate(provider, resource_type, rule_code, record)
      │  dict lookup keyed by (provider, resource_type, rule_code);
      │  unmapped combinations get a "manual review" fallback, never a crash
      ▼
{cli_command, api_logic, warning}
      │
      ▼
stored as RemediationAction, surfaced via /api/orphaned and the dashboard
```
