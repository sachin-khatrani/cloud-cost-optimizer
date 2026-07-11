"""Parses Azure billing + resource-inventory exports (CSV or JSON) into normalized rows.

Expected source columns (case-insensitive, aliases supported):
    resource_id, resource_type, service, subscription_id, resource_group, region,
    state, attached, cpu_utilization_pct, last_used_date, monthly_cost,
    billing_period, meter_category, tags

Mirrors real Azure Cost Management exports joined with Azure Resource Graph
inventory data (needed to know disk-attachment / VM power state, which raw
cost exports do not carry).
"""
import csv
import io
import json
from typing import List, Dict, Any, Optional, Tuple

from app.ingestion.common import coerce_bool, coerce_float, coerce_date, coerce_tags, get_first

RESOURCE_TYPE_MAP = {
    "managed disk": "MANAGED_DISK",
    "managed_disk": "MANAGED_DISK",
    "disk": "MANAGED_DISK",
    "virtual machine": "VIRTUAL_MACHINE",
    "virtual_machine": "VIRTUAL_MACHINE",
    "vm": "VIRTUAL_MACHINE",
    "public ip": "PUBLIC_IP",
    "public ip address": "PUBLIC_IP",
    "public_ip": "PUBLIC_IP",
    "snapshot": "SNAPSHOT",
    "load balancer": "LOAD_BALANCER",
    "load_balancer": "LOAD_BALANCER",
    "sql database": "SQL_DATABASE",
    "sql_database": "SQL_DATABASE",
}


def _normalize_resource_type(raw: str) -> str:
    if not raw:
        return "UNKNOWN"
    return RESOURCE_TYPE_MAP.get(str(raw).strip().lower(), str(raw).strip().upper().replace(" ", "_"))


def _normalize_row(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    resource_id = get_first(row, "resource_id", "resourceid", "id")
    if not resource_id:
        return None  # unusable row -- no way to identify or act on this resource

    resource_group = get_first(row, "resource_group", "resourcegroup")
    account_id = get_first(row, "subscription_id", "subscriptionid")
    if resource_group:
        account_id = f"{account_id}/{resource_group}" if account_id else resource_group

    cpu = get_first(row, "cpu_utilization_pct", "cpuutilization", "cpu_pct")

    return {
        "provider": "AZURE",
        "resource_id": resource_id,
        "resource_type": _normalize_resource_type(get_first(row, "resource_type", "resourcetype", "type")),
        "service": get_first(row, "service", "meter_category", "metercategory"),
        "account_id": account_id,
        "region": get_first(row, "region", "location"),
        "state": get_first(row, "state", "status", "power_state", "powerstate"),
        "attached": coerce_bool(get_first(row, "attached", "is_attached")),
        "cpu_utilization_pct": float(cpu) if cpu not in (None, "") else None,
        "last_used_date": coerce_date(get_first(row, "last_used_date", "lastuseddate")),
        "monthly_cost": coerce_float(get_first(row, "monthly_cost", "cost", "pretaxcost")),
        "billing_period": get_first(row, "billing_period", "billingperiod"),
        "usage_type": get_first(row, "meter_category", "metercategory", "usage_type"),
        "tags_json": coerce_tags(get_first(row, "tags", "tags_json")),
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
