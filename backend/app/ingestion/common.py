"""Shared helpers for parsing AWS/Azure billing exports into normalized dict rows."""
import datetime as dt
import json
from typing import Any, Optional

TRUE_STRINGS = {"true", "1", "yes", "y", "attached", "in-use", "in use"}
FALSE_STRINGS = {"false", "0", "no", "n", "unattached", "available", "detached", ""}


def coerce_bool(value: Any) -> Optional[bool]:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    s = str(value).strip().lower()
    if s in TRUE_STRINGS:
        return True
    if s in FALSE_STRINGS:
        return False
    return None


def coerce_float(value: Any, default: float = 0.0) -> float:
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def coerce_date(value: Any) -> Optional[dt.date]:
    if value is None or value == "":
        return None
    if isinstance(value, dt.date):
        return value
    s = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%SZ", "%m/%d/%Y"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def coerce_tags(value: Any) -> str:
    """Return a JSON string of tags regardless of input shape."""
    if value is None or value == "":
        return "{}"
    if isinstance(value, dict):
        return json.dumps(value)
    s = str(value).strip()
    try:
        parsed = json.loads(s)
        return json.dumps(parsed)
    except (json.JSONDecodeError, TypeError):
        # treat as "k=v;k2=v2" style
        pairs = {}
        for chunk in s.split(";"):
            if "=" in chunk:
                k, v = chunk.split("=", 1)
                pairs[k.strip()] = v.strip()
        return json.dumps(pairs)


def get_first(row: dict, *keys: str, default: Any = None) -> Any:
    """Case-insensitive lookup across multiple possible column-name aliases."""
    lower_map = {k.lower(): v for k, v in row.items()}
    for key in keys:
        if key.lower() in lower_map and lower_map[key.lower()] not in (None, ""):
            return lower_map[key.lower()]
    return default
