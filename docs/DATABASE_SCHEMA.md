# Database Schema

Engine: SQLite (file: `backend/cost_optimizer.db`), accessed exclusively
through SQLAlchemy ORM (`backend/app/models.py`), schema owned by Alembic
(`backend/alembic/`). The app never calls `Base.metadata.create_all()`
against its own runtime database -- only migrations create/alter tables.

## Entity-relationship diagram

```
┌─────────────────────┐
│  ingestion_batches   │
│  ───────────────     │
│  id  PK               │
│  provider, filename,    │
│  file_format,             │
│  record_count,               │
│  uploaded_at                    │
└──────────┬──────────┘
           │ 1
           │
           │ N
           ▼
┌─────────────────────┐
│   billing_records     │
│  ───────────────       │
│  id  PK                  │
│  batch_id  FK ────────────▶ ingestion_batches.id
│  provider, resource_id,       │
│  resource_type, service,         │
│  account_id, region, state,         │
│  attached, cpu_utilization_pct,        │
│  last_used_date, monthly_cost,            │
│  billing_period, usage_type,                 │
│  tags_json, raw_row_json                        │
└──────────┬──────────┘
           │ 1
           │
           │ 0..1
           ▼
┌─────────────────────┐
│  orphaned_resources   │
│  ───────────────       │
│  id  PK                  │
│  billing_record_id  FK, UNIQUE ─▶ billing_records.id
│  provider, resource_id,       │
│  resource_type, region,          │
│  rule_code, reason,                 │
│  risk_level,                           │
│  estimated_monthly_savings,               │
│  detected_at, status                         │
└──────────┬──────────┘
           │ 1
           │
           │ 0..1
           ▼
┌─────────────────────┐
│  remediation_actions  │
│  ───────────────       │
│  id  PK                  │
│  orphaned_resource_id  FK, UNIQUE ─▶ orphaned_resources.id
│  cli_command, api_logic,      │
│  warning, generated_at           │
└─────────────────────┘
```

One `IngestionBatch` has many `BillingRecord`s; each `BillingRecord` has at
most one `OrphanedResource` finding (1:0..1); each `OrphanedResource` has at
most one `RemediationAction` (1:0..1). Every edge is a cascade-delete
relationship: deleting a parent deletes its children, enforced both at the
SQLAlchemy ORM level and, since FK enforcement is turned on, at the SQLite
level too.

## Tables

### `ingestion_batches`

One row per file upload -- an audit trail of what was ingested, when.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | Integer | PK | |
| `provider` | String(16) | NOT NULL | `AWS` or `AZURE`, validated at the ORM layer (`@validates`) |
| `filename` | String(255) | NOT NULL | original uploaded filename |
| `file_format` | String(8) | NOT NULL | `csv` or `json` |
| `record_count` | Integer | default 0 | rows successfully parsed from this file |
| `uploaded_at` | DateTime | default now (UTC) | |

### `billing_records`

One row per normalized resource line-item from a billing export -- the
full scanned inventory, not just orphaned resources.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | Integer | PK | |
| `batch_id` | Integer | FK → `ingestion_batches.id`, NOT NULL, **indexed** | |
| `provider` | String(16) | NOT NULL, indexed | validated |
| `resource_id` | String(255) | NOT NULL, indexed | cloud resource identifier |
| `resource_type` | String(64) | NOT NULL, indexed | normalized, e.g. `EBS_VOLUME` |
| `service` | String(128) | nullable | e.g. `AmazonEC2` |
| `account_id` | String(64) | nullable | AWS account ID, or `subscription_id/resource_group` for Azure |
| `region` | String(64) | nullable | |
| `state` | String(64) | nullable | `running`, `stopped`, `available`, `in-use`, ... |
| `attached` | Boolean | nullable | tri-state: `true`/`false`/unknown |
| `cpu_utilization_pct` | Float | nullable | |
| `last_used_date` | Date | nullable | |
| `monthly_cost` | Float | default 0.0 | USD |
| `billing_period` | String(16) | nullable | e.g. `2026-06` |
| `usage_type` | String(255) | nullable | |
| `tags_json` | Text | nullable | raw tags, JSON-encoded string |
| `raw_row_json` | Text | nullable | original source row, for audit/debug |

### `orphaned_resources`

One row per `BillingRecord` flagged by the detection engine.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | Integer | PK | |
| `billing_record_id` | Integer | FK → `billing_records.id`, NOT NULL, **UNIQUE** (implies index) | at most one finding per billing record |
| `provider` | String(16) | NOT NULL, indexed | validated |
| `resource_id` | String(255) | NOT NULL, indexed | |
| `resource_type` | String(64) | NOT NULL, indexed | |
| `region` | String(64) | nullable | |
| `rule_code` | String(64) | NOT NULL | e.g. `UNATTACHED_DISK` -- see [ARCHITECTURE.md](ARCHITECTURE.md) |
| `reason` | Text | NOT NULL | human-readable explanation |
| `risk_level` | String(16) | default `LOW` | `LOW`/`MEDIUM`/`HIGH`, validated |
| `estimated_monthly_savings` | Float | default 0.0 | USD |
| `detected_at` | DateTime | default now (UTC) | |
| `status` | String(16) | default `OPEN` | `OPEN`/`DISMISSED`/`REMEDIATED`, validated |

**Composite index**: `ix_orphaned_resources_status_provider` on
`(status, provider)` -- the dashboard's most common filter combination.

### `remediation_actions`

One row per `OrphanedResource`'s generated remediation.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | Integer | PK | |
| `orphaned_resource_id` | Integer | FK → `orphaned_resources.id`, NOT NULL, **UNIQUE** | |
| `cli_command` | Text | NOT NULL | exact AWS CLI / Azure CLI command(s) |
| `api_logic` | Text | NOT NULL | equivalent boto3 / azure-mgmt SDK call, as descriptive text |
| `warning` | Text | nullable | risk/irreversibility note |
| `generated_at` | DateTime | default now (UTC) | |

## SQLite-specific settings

Set once per connection via a SQLAlchemy `connect` event listener
(`app/database.py`):

```sql
PRAGMA foreign_keys=ON;    -- SQLite disables FK enforcement by default
PRAGMA journal_mode=WAL;   -- readers don't block on an in-progress write
```

Without the first, cascade deletes and FK constraints would only be
enforced by the Python ORM, not the database itself -- see
`tests/test_database.py` for tests that prove real FK violations are
rejected, not just that the PRAGMA reads back correctly.

## Migrations (`backend/alembic/versions/`)

| Revision | Adds |
|---|---|
| `4f71c9d61561_initial_schema.py` | All four tables, their PKs/FKs, and single-column indexes |
| `332fe0cbdd26_add_composite_index_on_orphaned_.py` | `(status, provider)` composite index on `orphaned_resources` |
| `a8ea587f2502_add_index_on_billing_records_batch_id.py` | Index on the `billing_records.batch_id` foreign key (missing from the initial schema) |

Migrations run automatically at app startup (`run_migrations()` in
`database.py` calls `alembic upgrade head` programmatically) -- there is no
separate manual migration step for local development. To create a new
migration after changing a model:

```bash
cd backend
alembic revision --autogenerate -m "describe the change"
alembic upgrade head
```

`tests/test_database.py::test_migrations_upgrade_downgrade_upgrade_round_trip`
runs every migration's `upgrade()` **and** `downgrade()` against a scratch
database on every test run, so a broken `downgrade()` (a common blind spot)
fails CI immediately.
