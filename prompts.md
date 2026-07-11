# Prompt Audit Log

This file records every prompt used to drive the build of the Cloud Cost Optimizer & Remediation Engine, in order, verbatim.

---

## Prompt 1 — 2026-07-10 01:09 IST

```
Lead Architect mode: ON. We are building a Python-based, API-first Project 1: Cloud Cost Optimizer & Remediation Engine
Focus: FinOps. Build an application that ingests AWS/Azure billing exports (JSON/CSV) to identify
"orphaned" resources (e.g., unattached disks, idle VMs). The tool must generate the specific CLI
commands or API logic required to decommission the waste.

using a free database and a dashboard.
Rules:
● No Manual Edits: You provide all logic and fixes. I will not edit any code.
● Audit Log: You must maintain a file named prompts.md. After every turn, update that file (or
provide the text block) with the prompt I just used.
● Time-Check: Start a timer. Goal is an MVP in 4-6 hours (Max window: 16h). Report 'Elapsed
Time' at the end of every response. Acknowledge and let's start

You must select one of the three projects below. Your solution must be Python-based, API-first,
and utilize a free-tier database (e.g., SQLite, Postgres, or SQL Server Express)
```

**Response summary:** Acknowledged Lead Architect mode. Timer started at 2026-07-10 01:09:10 IST. Selected architecture: FastAPI (API-first backend) + SQLite (SQLAlchemy ORM, free/zero-config) + Streamlit dashboard (Python-only, consumes the API) + pandas-based ingestion for AWS CUR-style and Azure billing-style CSV/JSON exports + rule-based orphan-detection engine + remediation module generating exact AWS CLI / Azure CLI decommission commands. Scaffolding project structure and building MVP.

Delivered: SQLite models, AWS/Azure CSV+JSON parsers, 6-rule detection engine, per-resource-type CLI/API remediation generator, all REST endpoints, Streamlit dashboard, sample data, README. Verified end-to-end: ingested 40 records, found 25 orphaned resources ($743.40/mo waste). Elapsed at end of turn: 18 minutes.

---

## Prompt 2 — 2026-07-11 20:04 IST

```
Review everything generated so far.

Identify what has already been completed, what remains to be built to satisfy the assignment, and create a prioritized implementation plan. Then continue implementing the remaining milestones. Update prompts.md and report the elapsed time.
```

**Response summary:** Reviewed the codebase after a ~43h gap since Prompt 1 (session resumed on a new day; no work happened during the gap). Confirmed all prior work was intact and still functional.

Gap analysis against the brief found: zero automated tests, no bundled/downloadable remediation artifact (commands only viewable one-at-a-time), ingestion silently defaulting malformed rows instead of validating them, hardcoded (non-configurable) detection thresholds, and no stakeholder-facing findings export.

Prioritized plan: (P1) test suite -> remediation script export -> ingestion validation, (P2) configurable thresholds -> findings CSV export, then full re-verification. Implemented in that order:

- **Test suite**: 44 pytest tests across `tests/test_aws_parser.py`, `test_azure_parser.py`, `test_rules.py` (all 6 rules, positive/negative), `test_remediation.py` (all provider/type/rule command templates + fallback), `test_api.py`, `test_export.py` (full API integration via `TestClient` with isolated in-memory SQLite per test). All passing.
- Fixed two deprecation warnings surfaced by the tests: `@app.on_event("startup")` -> FastAPI `lifespan` context manager; `datetime.utcnow()` -> a tz-aware `utcnow()` helper in `database.py`.
- **Remediation script export** (`GET /api/export/remediation-script`): downloadable annotated `.sh` bundling every OPEN finding's exact CLI command, filterable by provider/status, with a header disclaimer (nothing auto-executes). Wired into the dashboard as a download button.
- **Findings CSV export** (`GET /api/export/findings-csv`): stakeholder-facing report of all findings. Dashboard download button added alongside the script export.
- **Ingestion robustness**: `aws_parser.parse` / `azure_parser.parse` now return `(rows, skipped_count)` and skip rows with no `resource_id` instead of defaulting to `"UNKNOWN"`; `IngestionResult.skipped_rows` surfaces the count via the API and as a dashboard warning.
- **Configurable thresholds**: `IDLE_CPU_THRESHOLD_PCT`, `IDLE_DAYS_THRESHOLD`, `SNAPSHOT_AGE_THRESHOLD_DAYS` now read from env vars (`COST_OPT_*`) at import time, defaults unchanged; exposed at runtime via `GET /api/config`.
- Re-verified end-to-end: reset DB, re-ingested all 3 sample files through the updated pipeline (identical results: 40 records, 25 orphaned, $743.40/mo waste, `skipped_rows: 0`), confirmed both export endpoints produce correct output via curl, and confirmed the dashboard renders the new Export section and downloads the script without console errors.
- Updated README (project layout, test instructions, threshold table, expanded API surface table, ingestion-robustness and known-limitations notes).

**Time-check note:** wall-clock time between Prompt 1 and Prompt 2 was ~43 hours (session was idle overnight, not active work) -- this exceeds the stated 16h max window purely due to elapsed calendar time, not work performed. Active build time this turn was ~10 minutes.

---

## Prompt 3 — 2026-07-11 20:18 IST

```
Continue implementing the remaining backend.

Requirements:
- Use FastAPI.
- Use SQLite as the database.
- Use SQLAlchemy and Alembic for database access and migrations.
- Complete the database models.
- Implement billing CSV/JSON ingestion.
- Detect orphaned AWS resources such as unattached EBS volumes, idle EC2 instances, unused Elastic IPs, and unused Load Balancers.
- Calculate estimated monthly cost savings.
- Generate AWS CLI remediation commands (do not execute them).
- Implement proper logging, validation, and error handling.
- Generate all required code and files.

Update prompts.md and report the elapsed time.
```

**Response summary:** Checked the requirement list against the existing codebase: FastAPI, SQLite, SQLAlchemy, all four named AWS orphan categories, savings calc, and AWS CLI remediation were already built and working. The genuine gaps were **Alembic** (not set up at all), **structured logging** (none), and **global error handling/validation** (only scattered per-endpoint try/except). Closed all three, plus a model-completeness pass:

- **Alembic migrations**: installed, scaffolded `alembic/`, wired `alembic/env.py` to import `app.database.Base`/`DATABASE_URL` and `app.models` (single source of truth, no hand-duplicated DB URL). Deleted the old ad-hoc `create_all()`-created DB, autogenerated an initial migration (all 4 tables + indexes, verified column-for-column against `models.py`), applied it. `app/database.py` now exposes `run_migrations()` (runs `alembic upgrade head` programmatically) and `main.py`'s lifespan calls it on startup instead of `create_all()` -- Alembic is now the single source of schema truth, with zero-friction `uvicorn app.main:app` still "just working."
- **Database models completed**: added `@validates` hooks on `provider`/`risk_level`/`status` (ORM-level defense-in-depth beyond Pydantic), `__repr__` on all four models, and a composite index `(status, provider)` on `orphaned_resources` (the dashboard's most common filter combination) -- captured as its own migration.
- **Structured logging**: new `app/logging_config.py` (console + rotating file handler, env-configurable level/file-toggle), a request-logging middleware in `main.py`, and loggers added through `services.py`, `routers/ingest.py`, and `remediation/generator.py` (ingestion start/complete/skipped-rows, rejected requests, unmapped-remediation-template fallback usage).
- **Found and fixed a real bug while verifying logging live**: Alembic's `env.py` calls `logging.config.fileConfig()` for its own CLI output, which internally calls `logging.shutdown()` and *closes* already-open log handlers as a side effect -- since migrations now run programmatically at app startup (after the app's own logging was configured), every log line after the first startup was silently going nowhere. Fixed by having `alembic/env.py` skip `fileConfig()` whenever it detects the app's logging is already active (`app.logging_config.is_configured()`). Added a regression test (`tests/test_migrations_logging.py`) that calls the real `run_migrations()` and asserts the app's logging handlers survive. Verified live against a running server: full structured logs now flow correctly for the entire request lifecycle.
- **Global error handling & validation**: three exception handlers registered on the FastAPI app -- `RequestValidationError` -> 422 `{"detail","errors"}`, `HTTPException` -> preserves status/detail, and a catch-all `Exception` handler -> logs full traceback server-side, returns a generic 500 with no internals leaked to the client. `routers/ingest.py` updated to log (not just swallow) unexpected parse failures.
- **AWS orphan-detection coverage verified explicitly** against the requirement's exact wording: added the two missing AWS-specific remediation-command unit tests (unused Elastic IP, unused Load Balancer) and one end-to-end test (`test_aws_orphan_detection.py`) that ingests a CSV covering all four named categories in one file and asserts each is detected with the correct rule code, correct savings total, and an `aws `-prefixed CLI command -- while confirming legit (attached/healthy/high-CPU) resources are never flagged.
- Test suite grew from 44 -> 57, all passing. Re-verified end-to-end against live `uvicorn`/Streamlit servers after every change: reset -> re-ingest all 3 sample files -> identical results to prior turns (40 records, 25 orphaned, $743.40/mo waste) -> confirmed `/api/config`, both export endpoints, and the dashboard all still work.
- README updated: project layout, migration workflow, logging config/gotcha, error-handling contract, updated test count/description.

**Time-check note:** wall-clock elapsed since the original timer start (2026-07-10 01:09:10 IST) is now ~43h25m, still reflecting the one long idle gap between Prompt 1 and Prompt 2 -- there was no further idle gap between Prompt 2 and Prompt 3. Active build time this turn was ~15 minutes; total active build time across all three turns is ~43 minutes.

---

## Prompt 4 — 2026-07-11 20:35 IST

```
Implement the dashboard.

Requirements:
- Display total resources scanned.
- Display orphaned resources grouped by resource type.
- Show estimated monthly savings.
- Display generated AWS CLI remediation commands.
- Include charts for resource distribution and estimated savings.
- Provide filtering and search functionality.
- Make the dashboard clean, responsive, and easy to use.

Update prompts.md and report the elapsed time.
```

**Response summary:** The existing dashboard already had KPI metrics, a couple of bar charts, and a flat filterable orphaned-resources list -- but was missing a fleet-wide resource-distribution chart, grouped-by-type browsing, and a free-text search box, and its single-column layout wasn't as clean as it could be. Rebuilt it against every bullet explicitly:

- **Backend**: added `total_resources_by_type` to `GET /api/summary` (counts across *all* scanned records, not just orphaned ones -- needed for the fleet distribution chart, distinct from the existing orphaned-only `by_resource_type` savings breakdown). Added `region` and free-text `q` (substring match on `resource_id`/`reason`, case-insensitive via SQLAlchemy `.ilike()`) query params to `GET /api/orphaned`, making search/filter a first-class API capability rather than a client-side-only hack. New tests for both; suite grew 57 -> 59.
- **Dashboard rebuilt** (`dashboard/streamlit_app.py`) around a persistent KPI row (Total Resources Scanned, Orphaned Resources, Estimated Monthly Savings, Waste % of Spend) above three tabs:
  - **Overview**: Plotly donut of resource distribution (all scanned resources by type) + Plotly bar of estimated savings by resource type (orphaned only) + spend-by-provider and waste-by-rule bar charts -- two distinct charts for "resource distribution" and "estimated savings" as asked, plus two bonus ones.
  - **Orphaned Resources & Remediation**: provider/status/rule filters plus the new free-text search box, an optional "group by resource type" view (subheader per type showing count + $/mo subtotal, matching the "grouped by resource type" requirement literally), each resource still expandable to its full AWS/Azure CLI remediation command, equivalent SDK call, risk warning, and triage buttons.
  - **All Scanned Records**: full raw inventory, filterable/searchable, for verifying what was actually ingested.
  - Added light CSS (rounded metric cards, wrapped code blocks) so long CLI commands don't force horizontal scroll on narrow viewports; Streamlit's column layout reflows natively on mobile.
- Added `plotly` to `dashboard/requirements.txt`, installed it, and verified everything live: reset -> re-ingested all 3 sample files (identical totals: 40 scanned, 25 orphaned, $743.40/mo) -> confirmed all four Overview charts render with correct data, confirmed grouped view shows correct per-type counts/subtotals (e.g. "EBS_VOLUME · 4 resource(s) · $87.45/mo"), typed "idle" into the search box and watched the list live-filter from 25 -> 3 matching resources with regrouped subtotals, and confirmed the page still renders correctly at 375px mobile width.
- README updated with a dedicated Dashboard section and the new `/api/orphaned` filter params.

**Time-check note:** wall-clock elapsed since the original timer start (2026-07-10 01:09:10 IST) is now ~43h36m, still reflecting only the one overnight gap between Prompt 1 and Prompt 2 -- no further idle gaps since. Active build time this turn was ~9 minutes; total active build time across all four turns is ~52 minutes.

---

## Prompt 5 — 2026-07-11 21:11 IST

```
Review the entire project from a senior software architect perspective.

Verify:
- API-first architecture.
- SQLite database design.
- FastAPI best practices.
- Clean project structure.
- Scalability.
- Security.
- Performance.
- Maintainability.

Implement any improvements you recommend.

Update prompts.md and report the elapsed time.
```

**Response summary:** Read every backend source file fresh (not from memory) and scored all eight dimensions. API-first architecture and project structure were already solid. Found and fixed concrete gaps in the rest:

- **SQLite design (3 fixes)**: SQLite ships with `PRAGMA foreign_keys` OFF by default -- FK constraints were only ever enforced by the ORM's Python-level cascades, not the database itself. Enabled via a `connect` event listener on the engine. Also enabled `journal_mode=WAL` (the default rollback-journal mode takes an exclusive lock that blocks concurrent readers, e.g. the dashboard polling `/api/summary` mid-ingestion). Found `billing_records.batch_id` (a foreign key) had no index at all -- added one via a new Alembic migration. All three verified against the *real* engine (not the isolated in-memory test DB) in `tests/test_database_config.py`, and live: confirmed `PRAGMA foreign_keys`/`journal_mode` return the expected values and `.db-wal`/`.db-shm` files actually appear on disk during ingestion.
- **FastAPI best practices / maintainability**: configuration was scattered as ad hoc `os.environ.get()` calls across `database.py`, `logging_config.py`, and `detection/rules.py`. Consolidated into one `app/config.py` `Settings` object; all three modules now read from it. This is also what made the new API-key and upload-size settings below trivial to wire in one place.
- **Security (2 fixes)**: `await file.read()` in the ingest endpoint had no size cap -- any client could exhaust server memory with a huge upload. Fixed by reading at most `max_upload_size_bytes + 1` (default 25MB) regardless of the client-supplied, spoofable `Content-Length` header, returning 413 over the limit. Added an optional `X-API-Key` gate (`app/security.py`) on every mutating endpoint (ingest, reset, status-change) -- **off by default** so the existing no-auth demo flow is unaffected, but settable via `COST_OPT_API_KEY` for anyone who wants to lock it down; verified at the real-process level (not just mocked) with a second `uvicorn` instance on port 8001: 401 with no/wrong key, 200 with the right one, GETs always open regardless. CORS origins are now configurable (`COST_OPT_CORS_ORIGINS`) instead of hardcoded, though the default stays permissive since there's no real deployment origin yet to restrict it to -- documented as a must-fix-before-deployment item rather than guessed at.
- **Scalability**: list endpoints (`/api/records`, `/api/orphaned`) had a `limit` but no way to page past it. Added `offset` plus an `X-Total-Count` response header to both (non-breaking -- response body shape is unchanged), and bounded `limit`/`offset` with `ge=1`/`ge=0` (previously `limit=0` or negative was accepted and would have hit SQLAlchemy with an invalid `.limit()` call).
- **Performance**: the FK index above was the one concrete, low-risk win. Deliberately did *not* rewrite ingestion's per-row `flush()` pattern into a bulk/async pipeline -- it's needed as-is to chain FK ids (batch -> record -> orphaned -> remediation) and is fine at this project's actual data volumes (tens of rows); a real multi-million-row CUR file would need that rework, but attempting it here risked introducing a subtle bulk-insert bug for no benefit at current scale. Documented as flagged future work instead of half-done now.
- Test suite grew 59 -> 71 (`test_database_config.py`, `test_security.py`, `test_pagination.py`, plus assertions added to existing files). Full live re-verification: reset -> re-ingested all 3 sample files -> identical totals (40 scanned, 25 orphaned, $743.40/mo) -> dashboard renders correctly with zero code changes needed on that side (auth stays disabled by default, so the existing `api_get` helper needed no header changes).
- README gained a `Configuration` section (every env var in one table), a `Security` section, and an `Architecture review` section documenting the verdict and action taken for all eight dimensions plus what was consciously deferred and why (full auth/RBAC, rate limiting, Postgres migration, async ingestion pipeline, API versioning, CI pipeline).

**Time-check note:** wall-clock elapsed since the original timer start (2026-07-10 01:09:10 IST) is now ~44h12m, still reflecting only the one overnight gap between Prompt 1 and Prompt 2. Active build time this turn was ~10 minutes; total active build time across all five turns is ~62 minutes.

---

## Prompt 6 — 2026-07-11 21:26 IST

```
Generate comprehensive automated tests.

Include:
- API endpoint tests.
- SQLite database tests.
- Billing parser tests.
- Orphaned resource detection tests.
- Cost savings calculation tests.
- AWS CLI remediation command generation tests.

Ensure the project passes all tests.

Update prompts.md and report the elapsed time.
```

**Response summary:** Audited the existing 71-test suite against these six categories before writing anything. API endpoints, billing parsers, and orphaned-resource detection were already comprehensively covered. Found three concrete gaps and closed them:

- **AWS CLI remediation generation**: `generator.py` maps 12 `(provider, resource_type, rule_code)` combinations, but only 5 of the 6 AWS ones and 3 of the 6 Azure ones had a dedicated test -- AWS `SNAPSHOT`/`ORPHANED_SNAPSHOT` had no test at all. Added a parametrized test iterating all 12 mapped combinations (asserting each returns a real, provider-prefixed command containing the resource ID and never falls back to the "manual review" placeholder), plus individual tests for each previously-untested combination and an edge case (region omitted from the command when not provided). This means a future mapping added to `generator.py` without a matching test entry now shows up as a coverage gap instead of silently passing.
- **SQLite database tests**: the existing `test_database_config.py` only checked that PRAGMA *settings* read back correctly -- nothing proved the database actually *behaves* accordingly. Added `tests/test_database.py`: cascade deletes (batch -> records -> orphans -> remediation, and orphan -> remediation alone), unique-constraint rejection (`billing_record_id` on `orphaned_resources`), NOT NULL rejection (`resource_id`, `cli_command`), a real foreign-key-violation rejection against the *actual* app engine (not just reading `PRAGMA foreign_keys` back as `1`), and -- the most valuable one -- a full migration `upgrade -> downgrade -> upgrade` round-trip on a scratch database, which caught that `alembic/env.py` always re-reads `app.database.DATABASE_URL` as its single source of truth regardless of what's passed into a programmatic `Config` object (by design, from an earlier turn) -- meaning the test's first attempt silently operated on nothing because it tried to override the URL the "normal" way. Fixed by monkeypatching `app.database.DATABASE_URL` itself, which env.py re-imports fresh on every alembic invocation. This test now proves every migration's `downgrade()` function actually works, not just `upgrade()` -- a common blind spot in real projects.
- **Cost savings calculation**: savings math existed only as incidental assertions inside rule tests and one API-flow test. Added `tests/test_cost_calculations.py`, unit-testing `services.compute_summary`'s aggregation directly (bypassing the API layer for full control): the empty-database zero-division guard, waste-percentage arithmetic, monetary rounding to 2dp, OPEN-only filtering for orphaned totals (while confirming scanned-resource totals are unaffected by orphan status), per-provider spend breakdown, per-type/per-rule savings breakdown, and top-10 ordering/limit enforcement.
- Test suite grew 71 -> 105 (94 test functions; the remediation matrix parametrization accounts for the other 11). Full suite run clean on the first pass except the migration round-trip test, which was fixed as described above. Verified the fix didn't touch the real dev database (`sqlite_master` still shows exactly the 4 app tables + `alembic_version` after the test run) and re-ran a full live ingest cycle against the real API afterward -- identical totals to every prior turn (40 scanned, 25 orphaned, $743.40/mo).
- README's test section rewritten as a table mapping each of the six requested categories to its file(s) and what's covered.

**Time-check note:** wall-clock elapsed since the original timer start (2026-07-10 01:09:10 IST) is now ~44h23m, still reflecting only the one overnight gap between Prompt 1 and Prompt 2. Active build time this turn was ~6 minutes; total active build time across all six turns is ~68 minutes.

---

## Prompt 7 — 2026-07-11 21:35 IST

```
Perform an end-to-end validation of the project.

Verify the following workflow:
1. Upload a billing CSV or JSON file.
2. Store the processed data in SQLite.
3. Detect orphaned resources.
4. Calculate estimated monthly savings.
5. Generate AWS CLI remediation commands.
6. Display all results in the dashboard.

Fix any issues that prevent the workflow from functioning correctly.

Update prompts.md and report the elapsed time.
```

**Response summary:** Ran the pytest baseline clean (105/105) first, then drove the actual six-step workflow live against real running `uvicorn` + `streamlit` processes, resetting to a genuinely empty database first rather than trusting prior state.

- **Step 1 (upload)**: attempted to drive the real OS file-picker through the dashboard's file-uploader widget via browser automation first; confirmed this is a hard tooling limitation (browsers block programmatic `.value` assignment on `<input type="file">` for security -- verified with a direct `form_input` attempt, which threw `InvalidStateError` as expected). Since Streamlit's uploader does nothing more than `requests.post(files=...)` -- identical to what a human's file-picker selection would send -- validated the upload via direct multipart POST against `/api/ingest/aws`, the same code path either way.
- **Step 2 (SQLite storage)**: bypassed the API entirely and queried `cost_optimizer.db` directly with `sqlite3` -- confirmed 20 `billing_records`, 12 `orphaned_resources`, 12 `remediation_actions` rows with correct field values, proving persistence independent of the API layer reporting it back correctly.
- **Steps 3-5 (detection, savings, remediation)**: cross-checked `/api/summary`'s full output arithmetically -- e.g. `IDLE_VM` savings matched the 90%-of-cost rule exactly ($120.00 -> $108.00, $72.00 -> $64.80), all six `by_rule` subtotals summed to the reported total waste ($306.25), and every orphaned resource had a correctly AWS-prefixed remediation command (`stop-instances` for idle VMs, `terminate-instances` for stopped-but-billed, `create-snapshot`+`delete-volume` for unattached disks, etc.).
- **Step 6 (dashboard display)**: navigated the live dashboard in-browser -- KPI row, all four Overview charts, and the grouped Orphaned Resources view all matched the API numbers exactly (12 matching resources, correct per-type subtotals like "EBS_VOLUME - 3 resource(s) - $65.70/mo"); expanded a resource panel and confirmed the exact CLI commands and SDK logic render correctly in the UI.
- Repeated the workflow with the JSON sample file and a second Azure CSV to cover both formats and both providers named in the brief -- verified via direct SQLite inspection that all three ingestion batches persisted with correct `file_format` values (`csv`, `json`, `csv`), and the dashboard's combined totals (40 scanned, 25 orphaned, $743.40/mo) matched every prior turn's numbers exactly.
- **No functional bugs found** -- the workflow already worked correctly end-to-end across every step, format, and provider tested. The only anomaly observed was generic `[object Object]` console warnings in the headless browser (consistent with prior turns' Streamlit/Vega-Lite chart-rendering noise in this specific automation environment, uncorrelated with any incorrect data or behavior) -- not an application defect, so left as-is rather than "fixed" speculatively.
- Final pytest run stayed at 105/105 passing (no code changes were needed this turn, so no new tests were added either).

**Time-check note:** wall-clock elapsed since the original timer start (2026-07-10 01:09:10 IST) is now ~44h31m, still reflecting only the one overnight gap between Prompt 1 and Prompt 2. Active build time this turn was ~5 minutes; total active build time across all seven turns is ~73 minutes.

---

## Prompt 8 — 2026-07-12 00:32 IST

```
Prepare the project for submission.

Generate:
- README.md
- Architecture documentation
- API documentation
- Database schema documentation
- Installation guide
- Usage guide
- Sample billing CSV and JSON files
- Project assumptions
- Limitations
- Future enhancements

Update prompts.md and report the elapsed time.
```

**Response summary:** Restructured the project's documentation from one 314-line monolithic README into a proper documentation set: README.md as a lean front door plus a `docs/` folder with eight dedicated documents, all cross-linked.

- **Sample data gap closed first**: `backend/sample_data/` had AWS CSV, AWS JSON, and Azure CSV, but no Azure JSON -- added `azure_billing_sample.json` (4 records: unattached disk, deallocated VM, unused public IP, legit high-CPU VM) matching `azure_parser.py`'s expected schema. Verified it parses and detects correctly (`UNATTACHED_DISK`, `STOPPED_INSTANCE_WASTE`, `UNASSOCIATED_IP`, and the legit VM correctly *not* flagged) before writing any docs referencing it. Added `tests/test_sample_data.py` -- a parametrized test that ingests all four shipped sample files (both formats, both providers) through the real API and asserts exact record/orphan counts, catching future drift between the sample data and the parsers/rules that consume it. Suite grew 105 → 109.
- **`docs/ARCHITECTURE.md`**: layer-by-layer breakdown (routers → services → detection/remediation/ingestion → models → database), an ASCII data-flow diagram, a request-lifecycle walkthrough, a design-decisions table with rationale for each major choice (SQLite+Alembic, rules engine over ML, Streamlit, generate-don't-execute), the architecture-review table from Prompt 5's session, and a new "Observability, error handling & security mechanisms" section -- this last one specifically to preserve the Alembic `fileConfig()`/`logging.shutdown()` gotcha writeup and the three-global-exception-handler / security-mechanism detail that would otherwise have been lost when the old README was cut down.
- **`docs/API.md`**: every endpoint with real request/response examples pulled from actual live runs (not fabricated), the pagination contract (`offset` + `X-Total-Count`), the auth contract (🔒 markers, exact 401 shape), and the three-tier error-format table.
- **`docs/DATABASE_SCHEMA.md`**: a table-by-table column/constraint/index reference and an ER diagram. First attempt at the diagram used four side-by-side ASCII boxes, which rendered ragged (box widths can't stay aligned when column-name lists vary in length per table) -- redone as a vertical top-to-bottom flow instead, which doesn't have that alignment problem regardless of monospace font. Also documents the migration history (all 3 revisions) and the `upgrade()`/`downgrade()` round-trip test.
- **`docs/INSTALLATION.md`** and **`docs/USAGE.md`**: step-by-step setup with a troubleshooting table, and a full usage walkthrough keyed to the sample data (ingest → read Overview → investigate orphaned resources → export → browse raw inventory → reset), plus the exact sequence the Prompt-7 E2E validation exercised, written down so it's repeatable by a reader rather than only having happened once in a session.
- **`docs/ASSUMPTIONS.md`, `LIMITATIONS.md`, `FUTURE_ENHANCEMENTS.md`**: assumptions written as "why the tool behaves this way" (the billing-export-is-already-joined-with-inventory assumption, why CPU% is the only idle signal, why thresholds are the defaults they are); limitations organized as by-design vs. security vs. scalability vs. detection-accuracy vs. operational, each honestly stated rather than hedged; future enhancements ordered by which limitation each one closes rather than as an unordered wishlist.
- **README.md rewritten** as a genuine front door: overview, key features, a documentation-index table linking everything above, a condensed quick start, project structure, the detection-rules table (kept here since it's the core value proposition), the full configuration env-var table (kept as the canonical reference other docs link back to), and a trimmed testing section -- with the detailed Logging/Error-handling/Security/Architecture-review prose moved into `ARCHITECTURE.md` rather than duplicated.
- **Verification**: before finalizing, grepped every markdown link across README + docs/ and manually confirmed each target file and heading-anchor (`#configuration`, `#testing`, `#design-decisions`, `#data-volume`) actually exists post-restructure -- catching link rot from the reorganization would have been a real risk otherwise. Ran the full pytest suite (109/109) and one more live smoke test including the new Azure JSON sample (ingested cleanly, 3/4 orphaned, $38.25/mo, matching the pre-write rule-evaluation check exactly).

**Time-check note:** wall-clock elapsed since the original timer start (2026-07-10 01:09:10 IST) is now ~47h33m -- there was a second idle gap this time (~2h52m between Prompt 7 ending and Prompt 8 starting), on top of the original overnight gap between Prompt 1 and Prompt 2. Active build time this turn was ~10 minutes; total active build time across all eight turns is ~83 minutes.

---
