# Usage Guide

This walks through a full session using the shipped sample data. Assumes
both the API (`:8000`) and dashboard (`:8501`) are running --
see [INSTALLATION.md](INSTALLATION.md) if not.

## 1. Ingest a billing export

**Via the dashboard**: open the sidebar, choose a **Provider** (`aws` or
`azure`), then drag a file into **CSV or JSON billing export** (or click
**Browse files**). Click **Ingest file**. A success message reports records
ingested, orphaned resources found, and estimated monthly waste; a warning
appears if any rows were skipped (missing `resource_id`).

**Via the API** (identical result -- the dashboard calls the same endpoint):

```bash
curl -F "file=@backend/sample_data/aws_billing_sample.csv" http://localhost:8000/api/ingest/aws
curl -F "file=@backend/sample_data/azure_billing_sample.csv" http://localhost:8000/api/ingest/azure
```

Both CSV and JSON are accepted for both providers -- try
`aws_billing_sample.json` / `azure_billing_sample.json` too. See
[../backend/app/ingestion/aws_parser.py](../backend/app/ingestion/aws_parser.py)
and `azure_parser.py` docstrings for the exact expected column names (also
summarized in [ARCHITECTURE.md](ARCHITECTURE.md) and
[ASSUMPTIONS.md](ASSUMPTIONS.md)).

Each upload is additive (a new batch), so ingesting all four sample files
accumulates to 40 scanned resources / 25 orphaned / ~$743/mo -- use **Reset
all data** in the sidebar between independent demo runs if you want a clean
slate instead.

## 2. Read the Overview tab

Four KPIs are always visible above the tabs: **Total Resources Scanned**,
**Orphaned Resources**, **Estimated Monthly Savings**, **Waste % of Spend**.

The **Overview** tab charts:
- **Resource Distribution** -- a donut of *every* scanned resource by type
  (the whole fleet, not just waste).
- **Estimated Savings by Resource Type** -- a bar chart, orphaned resources
  only.
- **Monthly Spend by Provider**, **Waste by Detection Rule** -- two more
  bars for a quick read on where the money is.

## 3. Investigate orphaned resources

Switch to **Orphaned Resources & Remediation**:

- Filter by **Provider**, **Status** (defaults to `OPEN`), **Rule**, or type
  into **Search** (matches resource ID or the reason text, e.g. searching
  `idle` finds every idle-VM and idle-load-balancer finding).
- Toggle **Group by resource type** to see resources clustered under a
  subtotal header, e.g. `EBS_VOLUME · 3 resource(s) · $65.70/mo`.
- Expand any resource to see:
  - **Reason** -- exactly why it was flagged (the specific threshold it crossed)
  - **Remediation -- AWS/Azure CLI command(s)** -- the exact command(s) to run
  - **Equivalent SDK / API logic** -- the boto3/azure-mgmt call, for scripting
  - A **risk warning** (e.g. "Irreversible once deleted -- a safety snapshot is created first")
  - **Mark Remediated** / **Dismiss** / **Reopen** buttons to triage it

Triage state (`OPEN` → `DISMISSED`/`REMEDIATED`) is stored server-side and
persists across dashboard reloads; `DISMISSED`/`REMEDIATED` resources drop
out of `total_estimated_monthly_waste` on the KPI row and out of the
default `OPEN`-status filter.

## 4. Export for offline review or execution

Sidebar **Export** section, scoped by provider:

- **Download remediation script (.sh)** -- every `OPEN` finding's exact CLI
  command, one file, with a header disclaimer and inline comments (reason,
  savings, risk, warning) above each command block.
  **Review every line before running it against a real account** -- nothing
  in this tool ever executes a command itself; the script is a
  recommendation, not automation.
- **Download findings report (.csv)** -- a stakeholder-friendly table of
  every finding, for import into a spreadsheet or ticketing system.

Both are also directly reachable via the API:
`GET /api/export/remediation-script?provider=aws`,
`GET /api/export/findings-csv` -- see [API.md](API.md).

## 5. Browse the full scanned inventory

**All Scanned Records** tab shows every ingested resource (not just
orphaned ones) -- filter by provider, resource type substring, or resource
ID, useful for confirming a specific resource was actually picked up by
ingestion and checking what raw values it parsed to.

## 6. Reset between demos

Sidebar **Reset all data** clears every table (`POST /api/reset`). If
`COST_OPT_API_KEY` is configured, this (and ingest, and status-change)
requires the `X-API-Key` header -- the dashboard has no UI for entering one,
since the tool's default posture is unauthenticated local/demo use (see
[LIMITATIONS.md](LIMITATIONS.md)).

## Typical end-to-end sequence (what the automated E2E validation exercises)

1. Reset → confirm zero state.
2. Ingest `aws_billing_sample.csv` → confirm counts in the success message.
3. Query `sqlite3 backend/cost_optimizer.db "select count(*) from billing_records"` (or just trust the API) to confirm persistence.
4. Check `/api/summary` → confirm `total_estimated_monthly_waste` and the `by_rule` breakdown sum correctly.
5. Expand a finding in the dashboard → confirm the CLI command matches what `/api/orphaned` returns.
6. Reload the dashboard → confirm the KPI row and charts match step 4's numbers exactly.
