# Cloud Cost Optimizer & Remediation Engine

A FinOps tool that ingests AWS/Azure billing + inventory exports (CSV/JSON),
detects orphaned/idle resources with a transparent rules engine, calculates
estimated monthly savings, and generates the exact CLI commands (plus
equivalent SDK calls) needed to decommission the waste. **Nothing is ever
auto-executed against a real cloud account** -- the tool only generates
commands for a human (or a separately-gated pipeline) to review and run.

**Stack:** FastAPI (API-first backend) + SQLite/SQLAlchemy + Alembic (schema
migrations, free-tier DB) + Streamlit (dashboard, talks only to the API).

## Documentation

This README is the quick-start entry point. Full documentation lives in
[`docs/`](docs/):

| Document | What's in it |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | Layers, data flow, design decisions, tech-stack rationale, self-assessed architecture review |
| [API Reference](docs/API.md) | Every endpoint, request/response examples, auth, pagination, error format |
| [Database Schema](docs/DATABASE_SCHEMA.md) | ER diagram, table-by-table columns/constraints/indexes, migration workflow |
| [Installation Guide](docs/INSTALLATION.md) | Step-by-step setup, verification, troubleshooting |
| [Usage Guide](docs/USAGE.md) | Full walkthrough: ingest, explore, triage, export |
| [Assumptions](docs/ASSUMPTIONS.md) | Decisions made where the brief left room for interpretation |
| [Limitations](docs/LIMITATIONS.md) | Known gaps, by design and otherwise |
| [Future Enhancements](docs/FUTURE_ENHANCEMENTS.md) | Roadmap, ordered by which limitation it closes |
| [prompts.md](prompts.md) | Audit log of every prompt used to build this project, with elapsed time per turn |

## Key features

- **Ingests** AWS and Azure billing exports, CSV or JSON, via `POST /api/ingest/{aws|azure}`
- **Detects** 6 categories of waste (unattached disks, idle VMs, stopped-but-billed
  instances, unassociated IPs, orphaned snapshots, idle load balancers) with
  human-readable, tunable-threshold reasons -- see [ARCHITECTURE.md](docs/ARCHITECTURE.md#design-decisions)
- **Calculates** estimated monthly savings per resource and in aggregate,
  with live dashboard charts
- **Generates** exact AWS CLI / Azure CLI remediation commands (plus
  equivalent boto3/azure-mgmt SDK calls) for every finding -- generation
  only, never execution
- **Dashboard**: KPIs, resource-distribution and savings charts, filterable/
  searchable/groupable orphaned-resource browser, CSV/script export
- **109 automated tests**, SQLite FK enforcement + WAL mode, Alembic-managed
  schema, structured logging, global error handling, optional API-key auth

## Quick start

```bash
# 1. Backend
cd backend
python -m venv .venv && .venv\Scripts\activate      # Windows; source .venv/bin/activate on macOS/Linux
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# 2. Dashboard (second terminal)
cd dashboard
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
streamlit run streamlit_app.py

# 3. Try it (third terminal)
curl -F "file=@backend/sample_data/aws_billing_sample.csv" http://localhost:8000/api/ingest/aws
```

Open http://localhost:8501 -- you should see 20 scanned resources, 12
orphaned, ~$306/mo estimated savings. Full walkthrough:
[docs/USAGE.md](docs/USAGE.md). Detailed setup and troubleshooting:
[docs/INSTALLATION.md](docs/INSTALLATION.md).

## Project structure

```
backend/
  app/
    main.py            FastAPI app, lifespan (runs Alembic migrations on startup),
                        request-logging middleware, global exception handlers
    config.py            centralized Settings -- every env-configurable knob
    database.py            SQLite engine/session, connect-time PRAGMAs, migrations
    security.py               optional X-API-Key gate for mutating endpoints
    logging_config.py           structured logging (console + rotating file)
    models.py                     SQLAlchemy models
    schemas.py                      Pydantic response schemas
    services.py                       ingest -> detect -> generate-remediation pipeline
    ingestion/                          aws_parser.py, azure_parser.py, common.py
    detection/                            rules.py (orphan/idle detection rules)
    remediation/                            generator.py (CLI/API command templates)
    routers/                                  ingest.py, resources.py, orphaned.py,
                                               summary.py, export.py
  alembic/                  migration scripts
  tests/                    109-test pytest suite (see Testing below)
  sample_data/            AWS/Azure billing exports, CSV and JSON, both providers
  requirements.txt / requirements-dev.txt / pytest.ini / alembic.ini
dashboard/
  streamlit_app.py       pure API client -- Overview / Orphaned Resources &
                          Remediation / All Scanned Records tabs
  requirements.txt
docs/                    full documentation set (see table above)
prompts.md                audit log of every prompt used to build this project
```

## Detection rules

| Rule code | Trigger | Risk |
|---|---|---|
| `UNATTACHED_DISK` | EBS volume / Managed Disk not attached to any instance | MEDIUM |
| `STOPPED_INSTANCE_WASTE` | VM stopped/deallocated but still billing (attached storage) | LOW |
| `IDLE_VM` | VM running with <5% CPU for >=14 days | MEDIUM |
| `UNASSOCIATED_IP` | Elastic IP / Public IP not associated with anything | LOW |
| `ORPHANED_SNAPSHOT` | Snapshot with no source volume, >=90 days old | LOW |
| `IDLE_LOAD_BALANCER` | Load balancer with no healthy targets | MEDIUM |

Thresholds are configurable (see below) and visible at runtime via
`GET /api/config`. Full rationale for each rule in
[docs/ASSUMPTIONS.md](docs/ASSUMPTIONS.md).

## Configuration

Every tunable knob lives in one `Settings` object
(`backend/app/config.py`), sourced from env vars:

| Env var | Default | Controls |
|---|---|---|
| `COST_OPT_DB_PATH` | `backend/cost_optimizer.db` | SQLite file location |
| `COST_OPT_CORS_ORIGINS` | `*` | Comma-separated allowed origins -- restrict before any real deployment |
| `LOG_LEVEL` | `INFO` | Root logger level |
| `COST_OPT_LOG_TO_FILE` | `true` | Also write to `backend/logs/app.log` (rotating) |
| `COST_OPT_IDLE_CPU_THRESHOLD_PCT` | `5.0` | Max CPU% to count a running VM as idle |
| `COST_OPT_IDLE_DAYS_THRESHOLD` | `14` | Days of low activity before an idle VM is flagged |
| `COST_OPT_SNAPSHOT_AGE_THRESHOLD_DAYS` | `90` | Age before an unattached snapshot is flagged |
| `COST_OPT_API_KEY` | unset (no auth) | If set, requires a matching `X-API-Key` header on ingest/reset/status-change |
| `COST_OPT_MAX_UPLOAD_SIZE_MB` | `25` | Rejects larger ingest uploads with `413` |

## Testing

```bash
cd backend
.venv\Scripts\activate
pip install -r requirements-dev.txt
pytest -v
```

109 tests, organized around six areas:

| Area | File(s) | Covers |
|---|---|---|
| API endpoints | `test_api.py`, `test_pagination.py`, `test_export.py`, `test_error_handling.py`, `test_security.py` | Full ingest → summary → orphaned → status → reset flows, filters, pagination, export, all three global exception handlers, the optional API-key gate |
| SQLite database | `test_database_config.py`, `test_database.py` | PRAGMAs and indexes actually taking effect; cascade deletes; constraint enforcement; real FK-violation rejection; migration `upgrade()`/`downgrade()` round-trip |
| Billing parsers | `test_aws_parser.py`, `test_azure_parser.py` | CSV/JSON, column aliasing, normalization, malformed-row skipping |
| Orphaned resource detection | `test_rules.py`, `test_aws_orphan_detection.py` | Every rule positive/negative, plus all four AWS categories detected together |
| Cost savings calculation | `test_cost_calculations.py` | Aggregation math: zero-division guard, waste %, rounding, status filtering, breakdowns, ordering |
| AWS CLI remediation generation | `test_remediation.py` | All 12 `(provider, resource_type, rule_code)` combinations, parametrized so a new mapping without a test is a visible gap |

Plus `test_models.py`, `test_migrations_logging.py`, and
`test_sample_data.py` (proves every file in `backend/sample_data/` actually
ingests cleanly through the real API).

## License

Built as a project submission. See [prompts.md](prompts.md) for full build
history and [docs/LIMITATIONS.md](docs/LIMITATIONS.md) for what's
consciously out of scope.
