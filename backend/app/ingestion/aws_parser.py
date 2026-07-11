"""Parses AWS billing + resource-inventory exports (CSV or JSON) into normalized rows.

Expected source columns (case-insensitive, aliases supported):
    resource_id, resource_type, service, account_id, region, state,
    attached, cpu_utilization_pct, last_used_date, monthly_cost,
    billing_period, usage_type, tags

This mirrors how real FinOps pipelines work in practice: AWS Cost & Usage
Reports (CUR) are joined with AWS Config / EC2-DescribeVolumes-style
inventory data to know attachment/run state, since raw CUR alone has no
"is this disk attached" column.
"""
import csv
import io
import json
from typing import List, Dict, Any, Optional, Tuple

from app.ingestion.common import coerce_bool, coerce_float, coerce_date, coerce_tags, get_first

RESOURCE_TYPE_MAP = {
    "ebs volume": "EBS_VOLUME",
    "ebs_volume": "EBS_VOLUME",
    "volume": "EBS_VOLUME",
    "ec2 instance": "EC2_INSTANCE",
    "ec2_instance": "EC2_INSTANCE",
    "instance": "EC2_INSTANCE",
    "elastic ip": "ELASTIC_IP",
    "eip": "ELASTIC_IP",
    "elastic_ip": "ELASTIC_IP",
    "ebs snapshot": "SNAPSHOT",
    "snapshot": "SNAPSHOT",
    "elastic load balancer": "LOAD_BALANCER",
    "elb": "LOAD_BALANCER",
    "load balancer": "LOAD_BALANCER",
    "load_balancer": "LOAD_BALANCER",
    "rds instance": "RDS_INSTANCE",
    "rds": "RDS_INSTANCE",
    "rds_instance": "RDS_INSTANCE",
}


def _normalize_resource_type(raw: str) -> str:
    if not raw:
        return "UNKNOWN"
    return RESOURCE_TYPE_MAP.get(str(raw).strip().lower(), str(raw).strip().upper().replace(" ", "_"))


def _normalize_row(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    resource_id = get_first(row, "resource_id", "resourceid", "id")
    if not resource_id:
        return None  # unusable row -- no way to identify or act on this resource

    cpu = get_first(row, "cpu_utilization_pct", "cpuutilization", "cpu_pct")

    return {
        "provider": "AWS",
        "resource_id": resource_id,
        "resource_type": _normalize_resource_type(get_first(row, "resource_type", "resourcetype", "type")),
        "service": get_first(row, "service", "product_code", "productcode"),
        "account_id": get_first(row, "account_id", "accountid", "usageaccountid"),
        "region": get_first(row, "region", "aws_region"),
        "state": get_first(row, "state", "status"),
        "attached": coerce_bool(get_first(row, "attached", "is_attached")),
        "cpu_utilization_pct": float(cpu) if cpu not in (None, "") else None,
        "last_used_date": coerce_date(get_first(row, "last_used_date", "lastuseddate")),
        "monthly_cost": coerce_float(get_first(row, "monthly_cost", "unblendedcost", "cost")),
        "billing_period": get_first(row, "billing_period", "billingperiod"),
        "usage_type": get_first(row, "usage_type", "usagetype"),
        "tags_json": coerce_tags(get_first(row, "tags", "tags_json", "resourcetags")),
        "raw_row_json": json.dumps(row, default=str),
    }


def parse(content: bytes, file_format: str) -> Tuple[List[Dict[str, Any]], int]:
    """Returns (normalized_rows, skipped_row_count). Rows missing a resource_id are skipped."""
    file_format = file_format.lower()
    text = content.decode("utf-8-sig")

    if file_format == "csv":
        reader = csv.DictReader(io.StringIO(text))
        rows = list(reader)
    elif file_format == "json":
        data = json.loads(text)
        if isinstance(data, dict):
            rows = data.get("records") or data.get("items") or data.get("Items") or [data]
        else:
            rows = data
    else:
        raise ValueError(f"Unsupported file format: {file_format}")

    normalized: List[Dict[str, Any]] = []
    skipped = 0
    for r in rows:
        if not r:
            continue
        n = _normalize_row(r)
        if n is None:
            skipped += 1
        else:
            normalized.append(n)

    return normalized, skipped
