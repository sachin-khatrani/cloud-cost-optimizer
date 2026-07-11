# Assumptions

Decisions made where the brief left room for interpretation, documented so
a reviewer can see *why* the tool behaves the way it does rather than
guessing.

## Billing export schema

Real AWS Cost & Usage Reports (CUR) and Azure Cost Management exports are
**pure billing data** -- they have no "is this disk attached," "is this VM
idle," or "is this snapshot orphaned" column, because that's inventory/state
information, not cost information. A real FinOps pipeline gets it by
joining CUR against AWS Config / `describe-volumes` / CloudWatch, or Azure
Cost Management against Azure Resource Graph.

**Assumption**: this tool's input is that *already-joined* billing +
inventory export -- one row per resource with both cost and state fields
present. The exact expected columns (documented in
[`aws_parser.py`](../backend/app/ingestion/aws_parser.py) and
[`azure_parser.py`](../backend/app/ingestion/azure_parser.py) docstrings,
and in [ARCHITECTURE.md](ARCHITECTURE.md)) are this project's own
normalized schema, not a literal reproduction of AWS/Azure's real export
format -- column names are matched case-insensitively with common aliases
to be forgiving of minor naming differences, but a real CUR file would need
a join/transform step upstream before ingestion, which is out of scope
here (see [LIMITATIONS.md](LIMITATIONS.md)).

## What counts as "orphaned" or "idle"

- **Unattached disk**: `attached == false` at time of export. No grace
  period is assumed -- a disk detached five minutes ago is flagged
  immediately (the export is assumed to be a reasonably current snapshot).
- **Idle VM**: CPU utilization is the *only* idle signal used (no network
  I/O, disk I/O, or memory), because CPU% is the field most consistently
  available across both providers' inventory data. Default threshold: <5%
  average CPU for ≥14 days.
- **Stopped-but-billed instance**: any stopped/deallocated instance with
  `monthly_cost > 0` is flagged -- the assumption is that a stopped
  instance billing anything is paying for attached storage or reserved
  capacity, which is real waste even though the compute itself isn't
  running.
- **Orphaned snapshot**: unattached to a source volume/disk AND ≥90 days
  old. The age threshold assumes younger snapshots are more likely to still
  be an intentional, recent backup.
- **Idle load balancer**: no healthy registered targets.

These thresholds (5%, 14 days, 90 days) are defaults chosen to match common
FinOps practice, not derived from a specific customer's SLA -- they're
env-configurable precisely because "idle" is organization-specific (see
[README.md#configuration](../README.md#configuration)).

## Scope

- **AWS and Azure only** -- the two providers named in the brief. GCP and
  others are not implemented (see [FUTURE_ENHANCEMENTS.md](FUTURE_ENHANCEMENTS.md)).
- **USD only** -- no multi-currency handling; `monthly_cost` is assumed to
  already be in USD in the source export.
- **File-upload ingestion, not live API polling** -- matches the brief's
  "ingests ... billing exports" wording literally. The tool never needs
  AWS/Azure credentials because it never calls a real cloud API.
- **Generation, not execution** -- "generate the specific CLI commands ...
  required to decommission the waste" is read as literally as possible:
  the tool's job ends at producing correct, reviewable command text. Actual
  execution is a human's (or a separately-built, separately-gated
  pipeline's) responsibility.
- **Single-tenant, local/demo posture by default** -- no per-user data
  isolation; one shared SQLite database. Optional lightweight auth exists
  (`COST_OPT_API_KEY`) but is off by default, matching the tool's assumed
  primary use case (one FinOps engineer, running it locally or on an
  internal, already-trusted network).
- **`resource_id` is assumed unique within a provider's dataset** for the
  purposes of matching a billing record to its orphan finding and
  remediation -- the schema does store `account_id` alongside it for
  context, but detection/remediation logic doesn't disambiguate across
  accounts with colliding resource ID formats.
- **The operator has AWS CLI / Azure CLI already installed and
  authenticated** for whichever account the generated commands target --
  this tool has no credential-handling of its own by design (see
  [LIMITATIONS.md](LIMITATIONS.md)).

## Data volume

Sample/demo data volumes (tens of resources) are assumed for the primary
use case. The architecture doesn't prevent larger files, but ingestion's
per-row processing (needed to chain foreign keys between a billing record,
its orphan finding, and its remediation action within one transaction) was
knowingly left as-is rather than rewritten into a bulk/async pipeline --
see [ARCHITECTURE.md](ARCHITECTURE.md#design-decisions) for the reasoning
and [FUTURE_ENHANCEMENTS.md](FUTURE_ENHANCEMENTS.md) for the planned fix.
