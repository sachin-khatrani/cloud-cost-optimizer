# API Reference

Base URL (local dev): `http://localhost:8000`
Interactive docs (auto-generated from the same code, always in sync):
`http://localhost:8000/docs` (Swagger UI) or `/redoc`.

## Conventions

- All request/response bodies are JSON except file upload (`multipart/form-data`)
  and the two export endpoints (raw text/CSV downloads).
- All monetary values are floats rounded to 2 decimal places, USD.
- Timestamps are ISO-8601 UTC, e.g. `2026-07-11T21:35:47.394842`.
- List endpoints support pagination -- see [Pagination](#pagination) below.
- 🔒 marks endpoints gated behind the optional API key -- see [Authentication](#authentication).

## Authentication

Every endpoint is open by default. If the operator sets `COST_OPT_API_KEY`,
every 🔒 endpoint below requires a matching `X-API-Key` header:

```bash
curl -X POST http://localhost:8000/api/reset -H "X-API-Key: your-secret-key"
```

Without the header (or with the wrong key) when a key is configured, the
response is `401 {"detail": "Missing or invalid X-API-Key header"}`. GET
endpoints are **never** gated, regardless of configuration.

## Pagination

`GET /api/records` and `GET /api/orphaned` accept `limit` (default varies,
max 5000, min 1) and `offset` (default 0, min 0), and always return the
total number of *matching* rows (before pagination) in the `X-Total-Count`
response header:

```bash
curl -sD - "http://localhost:8000/api/orphaned?limit=10&offset=10" | grep -i x-total-count
# x-total-count: 25
```

## Error format

Every error response is `{"detail": ...}` JSON -- never a raw stack trace.

| Cause | Status | Shape |
|---|---|---|
| Request validation failure (bad query param, missing required field) | 422 | `{"detail": "Request validation failed", "errors": [...]}` (FastAPI's standard error list) |
| Explicitly raised error (bad provider, not found, wrong status value) | matches what was raised (400/401/404/413) | `{"detail": "<message>"}` |
| Unexpected/unhandled exception | 500 | `{"detail": "Internal server error"}` (full traceback logged server-side only) |

---

## Endpoints

### `POST /api/ingest/{provider}` 🔒

Upload a billing + inventory export. `provider` is `aws` or `azure`
(case-insensitive). File must be `.csv` or `.json`, ≤25MB by default
(`COST_OPT_MAX_UPLOAD_SIZE_MB`).

```bash
curl -F "file=@sample_data/aws_billing_sample.csv" http://localhost:8000/api/ingest/aws
```

```json
{
  "batch_id": 1,
  "provider": "AWS",
  "filename": "aws_billing_sample.csv",
  "records_ingested": 20,
  "skipped_rows": 0,
  "orphaned_found": 12,
  "estimated_monthly_waste": 306.25
}
```

`skipped_rows` counts rows with no `resource_id` (unidentifiable, so
skipped rather than stored with a placeholder). Runs detection and
generates remediation commands synchronously as part of the same request --
the response reflects the fully-processed batch.

Errors: `400` unsupported provider/extension, `413` file too large,
`400` unparseable content, `422` unexpected parse failure.

### `GET /api/records`

List normalized billing records (the full scanned inventory, not just
orphaned ones).

| Param | Type | Default | Notes |
|---|---|---|---|
| `provider` | string | none | `AWS` or `AZURE` |
| `resource_type` | string | none | e.g. `EBS_VOLUME` |
| `region` | string | none | exact match |
| `limit` | int | 500 | 1-5000 |
| `offset` | int | 0 | ≥0 |

```bash
curl "http://localhost:8000/api/records?provider=aws&limit=5"
```

### `GET /api/orphaned`

List detected orphaned/idle resources with their generated remediation.

| Param | Type | Default | Notes |
|---|---|---|---|
| `provider` | string | none | `AWS` or `AZURE` |
| `resource_type` | string | none | |
| `rule_code` | string | none | see [Detection rules](ARCHITECTURE.md) |
| `status` | string | none | `OPEN` / `DISMISSED` / `REMEDIATED` |
| `region` | string | none | exact match |
| `q` | string | none | free-text, case-insensitive substring match on `resource_id` OR `reason` |
| `limit` | int | 1000 | 1-5000 |
| `offset` | int | 0 | ≥0 |

```bash
curl "http://localhost:8000/api/orphaned?status=OPEN&q=idle"
```

```json
[
  {
    "id": 6,
    "provider": "AWS",
    "resource_id": "i-0ii99jj00kk11ll2",
    "resource_type": "EC2_INSTANCE",
    "region": "us-east-1",
    "rule_code": "IDLE_VM",
    "reason": "Instance 'i-0ii99jj00kk11ll2' is running with average CPU utilization of 1.2% (threshold 5.0%), no meaningful workload for 40 days.",
    "risk_level": "MEDIUM",
    "estimated_monthly_savings": 64.8,
    "status": "OPEN",
    "detected_at": "2026-07-11T16:07:17.393842",
    "remediation": {
      "cli_command": "aws ec2 stop-instances --instance-ids i-0ii99jj00kk11ll2 --region us-east-1",
      "api_logic": "boto3.client('ec2').stop_instances(InstanceIds=['i-0ii99jj00kk11ll2'])",
      "warning": "Stop (reversible) is recommended over terminate for idle-but-possibly-needed instances. Consider `aws ec2 modify-instance-attribute` to rightsize before restarting."
    }
  }
]
```

### `GET /api/orphaned/{id}`

Single orphaned resource by ID. `404 {"detail": "Not found"}` if it doesn't exist.

### `PATCH /api/orphaned/{id}/status` 🔒

Triage an orphaned resource.

```bash
curl -X PATCH http://localhost:8000/api/orphaned/6/status \
  -H "Content-Type: application/json" -d '{"status": "REMEDIATED"}'
```

Body: `{"status": "OPEN" | "DISMISSED" | "REMEDIATED"}`. `400` if the value
isn't one of those three, `404` if the ID doesn't exist.

### `GET /api/summary`

Dashboard summary: totals, waste percentage, and every breakdown the
dashboard charts render from.

```bash
curl http://localhost:8000/api/summary
```

```json
{
  "total_records": 20,
  "total_monthly_spend": 898.15,
  "total_orphaned_resources": 12,
  "total_estimated_monthly_waste": 306.25,
  "waste_pct_of_spend": 34.1,
  "by_provider": {"AWS": 898.15},
  "total_resources_by_type": [{"resource_type": "EBS_VOLUME", "count": 5}],
  "by_resource_type": [{"resource_type": "EBS_VOLUME", "count": 3, "estimated_monthly_savings": 65.7}],
  "by_rule": [{"rule_code": "UNATTACHED_DISK", "count": 3, "estimated_monthly_savings": 65.7}],
  "top_waste_resources": ["... up to 10 OrphanedResourceOut objects, highest savings first ..."]
}
```

Note `total_resources_by_type` covers **all** scanned records regardless of
orphan status (fleet composition); `by_resource_type` and `by_rule` cover
**OPEN orphaned resources only** (what's actually actionable waste).

### `GET /api/config`

Current detection thresholds (see [Configuration](../README.md#configuration)).

```json
{"idle_cpu_threshold_pct": 5.0, "idle_days_threshold": 14, "snapshot_age_threshold_days": 90}
```

### `GET /api/export/remediation-script`

Downloads a `.sh` bundling every matching finding's exact CLI command,
annotated with reason/savings/risk/warnings. Nothing in it is ever executed
by this tool.

| Param | Default |
|---|---|
| `provider` | none (all) |
| `status` | `OPEN` |

```bash
curl "http://localhost:8000/api/export/remediation-script?provider=aws" -o remediate.sh
```

### `GET /api/export/findings-csv`

Downloads a CSV report of findings for stakeholders (same filter params as
above, `status` optional/unset = all statuses).

### `POST /api/reset` 🔒

Deletes all ingested data (batches, records, orphaned resources, remediation
actions). Used between demo runs. `{"status": "ok", "message": "All ingested data cleared."}`

### `GET /api/health`

Liveness check, always `{"status": "healthy"}`, never gated.

### `GET /`

Service banner: `{"status": "ok", "service": "cloud-cost-optimizer", "docs": "/docs"}`
