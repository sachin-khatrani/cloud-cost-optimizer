# Future Enhancements

Roadmap items, roughly ordered by how directly they address a documented
[limitation](LIMITATIONS.md). None of these are started -- listed here so
scope/priority is explicit rather than implied.

## Near-term (would do before any production deployment)

- **Full authentication & RBAC.** Replace the optional shared API key with
  real user accounts (OAuth2/JWT), and attribute every status change
  (`OPEN`→`DISMISSED`/`REMEDIATED`) to the user who made it.
- **Postgres migration.** The codebase's SQLAlchemy-ORM-only data access
  (no raw SQLite-specific query syntax anywhere) means this is a connection
  -string and a couple of Alembic-dialect-generic-type changes, not a
  rewrite. Would unlock real multi-writer concurrency.
- **Rate limiting** (e.g. `slowapi`) and **HTTPS termination** (reverse
  proxy config, e.g. Caddy/nginx/an API gateway) for any internet-facing
  deployment.
- **CI pipeline** (GitHub Actions) running the full pytest suite, and
  ideally a lint/type-check step, on every push -- straightforward to add
  once this project has a git remote.

## Ingestion & scale

- **Async/background ingestion pipeline** for real multi-million-row CUR
  files -- bulk-insert the billing records first, then process detection/
  remediation in a background task (FastAPI `BackgroundTasks`, or a real
  queue like Celery/RQ for very large files), returning a batch ID
  immediately instead of blocking the HTTP request.
- **Deduplication across ingestions** -- detect when a re-uploaded file
  covers a billing period already ingested and offer to replace rather
  than append, instead of requiring a manual `POST /api/reset`.
- **Live billing API polling** -- pull directly from AWS Cost Explorer /
  Cost & Usage Reports and Azure Cost Management APIs on a schedule,
  removing the manual file-upload step entirely (would need the
  join-against-inventory step from [ASSUMPTIONS.md](ASSUMPTIONS.md) to be
  built, since raw CUR/Cost Management data alone lacks attachment/idle
  state).

## Detection

- **ML-assisted anomaly detection** alongside (not replacing) the
  explainable rules engine -- e.g. flag unusual month-over-month spend
  spikes the fixed thresholds wouldn't catch.
- **Richer idle signals** -- network I/O, disk I/O, memory, application
  health checks -- once available in the assumed input schema.
- **Cross-resource reasoning** -- e.g. correlate an idle load balancer with
  its (also idle) target instances into one recommendation instead of two
  independent findings.
- **GCP support**, extending the existing provider-abstraction pattern
  (`ingestion/`, `detection/rules.py`'s resource-type constants,
  `remediation/generator.py`'s lookup table) to a third cloud.

## Product

- **Historical/trend dashboard** -- track total waste over time across
  ingestions instead of only the latest cumulative snapshot, to show
  whether remediation is actually reducing spend month over month.
- **Alerting** -- Slack/email/webhook notification when a new high-value
  orphaned resource is detected, instead of requiring someone to check the
  dashboard.
- **Bulk triage** -- select multiple orphaned resources in the dashboard
  and dismiss/mark-remediated together, instead of one at a time.
- **Pagination UI** in the dashboard itself, using the `offset`/
  `X-Total-Count` support the API already has.
- **API versioning** (`/v1` prefix) once there's a second consumer that
  needs the old shape preserved during a breaking change.
- **Gated remediation execution** -- an opt-in, heavily audited,
  double-confirmation workflow that actually runs a generated command
  against the target account, instead of only ever generating text. Would
  need real credential handling, which is explicitly out of scope today.
- **Docker Compose packaging** for one-command startup of both services,
  instead of two manually-activated virtualenvs.
