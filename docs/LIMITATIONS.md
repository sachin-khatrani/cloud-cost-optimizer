# Limitations

Known gaps, stated plainly rather than discovered the hard way. Several are
deliberate scope decisions (see [ASSUMPTIONS.md](ASSUMPTIONS.md)); others
are honest gaps that would need work before production use beyond a single
FinOps engineer's local/internal use.

## By design (not planned to change without a scope change)

- **Nothing is ever executed against a real cloud account.** The tool
  generates CLI commands and SDK call descriptions; running them is always
  a separate, human-initiated step. There is no "execute" button anywhere
  in this codebase.
- **No live billing API integration.** Ingestion is file-upload only (CSV/
  JSON). The tool never holds AWS/Azure credentials.
- **No multi-currency support.** All monetary values are assumed USD.

## Security

- **No full authentication/authorization.** An optional shared-secret
  `X-API-Key` gate exists on mutating endpoints (off by default), but
  there's no user accounts, sessions, OAuth2/JWT, or role-based access
  control. Anyone who can reach the API can read everything, and can
  mutate it too if no key is configured.
- **No per-user attribution.** Status changes (`OPEN`→`DISMISSED`/
  `REMEDIATED`) aren't tied to who made them -- there's no user concept at
  all.
- **CORS defaults to `*`.** Configurable (`COST_OPT_CORS_ORIGINS`), but the
  out-of-the-box default is permissive and must be tightened before any
  internet-facing deployment.
- **No rate limiting.** A client can hit any endpoint as fast as it wants.
- **No HTTPS termination.** This is a plain HTTP application; TLS would be
  handled by a reverse proxy/load balancer in front of it, which this
  project doesn't include.

## Scalability

- **SQLite is single-writer.** Fine for one FinOps engineer's local/demo
  use; concurrent writers under real load would serialize and could
  contend. See [ARCHITECTURE.md](ARCHITECTURE.md#design-decisions) for why
  SQLite was chosen anyway and how a Postgres migration would work.
- **Ingestion is synchronous and processes rows one at a time** (needed to
  chain foreign keys within one transaction -- see
  [ASSUMPTIONS.md](ASSUMPTIONS.md#data-volume)). A real multi-million-row
  CUR file would be slow and could time out the HTTP request; this hasn't
  been rewritten into a background/async/bulk pipeline.
- **No deduplication across repeated ingestions.** Re-uploading the same
  file (or a new export covering the same billing period) creates a second
  batch and double-counts spend/waste. `POST /api/reset` is the only way to
  start clean.
- **No historical/trend view.** Every ingestion is a point-in-time
  snapshot; there's no time-series tracking of "waste over the last 6
  months," only the latest cumulative totals across whatever batches
  haven't been reset.
- **Dashboard doesn't expose pagination controls.** The API supports
  `limit`/`offset` and returns `X-Total-Count`, but the Streamlit dashboard
  currently just requests a large page (up to 5000 records) rather than
  offering "next page" UI -- fine at demo scale, would need dashboard work
  for a genuinely huge dataset.

## Detection accuracy

- **Rule-based, not ML-based.** Detection is transparent and tunable
  (explicit thresholds, explicit reasons) but can't learn organization-
  specific usage patterns. A batch job that's legitimately idle 350 days a
  year and runs hard for 2 weeks would false-positive on the idle-VM rule.
- **CPU utilization is the only idle signal for VMs.** Network I/O, disk
  I/O, memory, and application-level health aren't considered, because
  those fields aren't part of this project's assumed input schema.
- **No cross-resource reasoning.** Each resource is evaluated independently
  -- the tool doesn't, for example, notice that an "idle" load balancer's
  only target is also flagged as an idle VM and correlate the two.

## Operational

- **No alerting.** Nothing pushes a notification (Slack, email, webhook)
  when new high-value waste is detected -- a human has to open the
  dashboard or poll the API.
- **No CI/CD pipeline configured** in this repository (no git remote was
  set up for it) -- the 109-test suite exists and passes, but nothing runs
  it automatically on every change yet.
- **Single-region deployment assumption.** Nothing in the architecture
  prevents multi-region deployment, but nothing sets it up either (no
  container orchestration, no infra-as-code).

See [FUTURE_ENHANCEMENTS.md](FUTURE_ENHANCEMENTS.md) for what would close
each of these gaps.
