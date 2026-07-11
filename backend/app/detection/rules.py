"""Rule-based orphaned/idle resource detection engine.

Each rule inspects one normalized billing record and, if it matches,
returns a finding dict: {rule_code, reason, risk_level, estimated_monthly_savings}.
Rules run in order; the first match wins per resource (a record is either
waste for one clear reason or it isn't -- keeps output unambiguous).

Thresholds come from app.config.settings (COST_OPT_IDLE_CPU_THRESHOLD_PCT,
COST_OPT_IDLE_DAYS_THRESHOLD, COST_OPT_SNAPSHOT_AGE_THRESHOLD_DAYS env vars),
so they can be tuned per-deployment without editing code.
"""
import datetime as dt
from typing import Optional, Dict, Any

from app.config import settings

IDLE_CPU_THRESHOLD_PCT = settings.idle_cpu_threshold_pct
IDLE_DAYS_THRESHOLD = settings.idle_days_threshold
SNAPSHOT_AGE_THRESHOLD_DAYS = settings.snapshot_age_threshold_days

DISK_TYPES = {"EBS_VOLUME", "MANAGED_DISK"}
VM_TYPES = {"EC2_INSTANCE", "VIRTUAL_MACHINE"}
IP_TYPES = {"ELASTIC_IP", "PUBLIC_IP"}
STOPPED_STATES = {"stopped", "deallocated"}
RUNNING_STATES = {"running"}


def _days_since(last_used: Optional[dt.date], today: dt.date) -> Optional[int]:
    if last_used is None:
        return None
    return (today - last_used).days


def rule_unattached_disk(rec: Dict[str, Any], today: dt.date) -> Optional[Dict[str, Any]]:
    if rec["resource_type"] in DISK_TYPES and rec.get("attached") is False:
        return {
            "rule_code": "UNATTACHED_DISK",
            "reason": (
                f"{rec['resource_type'].replace('_', ' ').title()} '{rec['resource_id']}' "
                f"is not attached to any compute instance but continues to accrue storage charges."
            ),
            "risk_level": "MEDIUM",
            "estimated_monthly_savings": rec.get("monthly_cost", 0.0),
        }
    return None


def rule_stopped_instance_waste(rec: Dict[str, Any], today: dt.date) -> Optional[Dict[str, Any]]:
    if rec["resource_type"] in VM_TYPES and (rec.get("state") or "").lower() in STOPPED_STATES:
        if rec.get("monthly_cost", 0.0) > 0:
            return {
                "rule_code": "STOPPED_INSTANCE_WASTE",
                "reason": (
                    f"Instance '{rec['resource_id']}' is {rec.get('state')} but still incurs "
                    f"${rec.get('monthly_cost', 0.0):.2f}/mo (attached storage / reserved capacity)."
                ),
                "risk_level": "LOW",
                "estimated_monthly_savings": rec.get("monthly_cost", 0.0),
            }
    return None


def rule_idle_vm(rec: Dict[str, Any], today: dt.date) -> Optional[Dict[str, Any]]:
    if rec["resource_type"] in VM_TYPES and (rec.get("state") or "").lower() in RUNNING_STATES:
        cpu = rec.get("cpu_utilization_pct")
        days_idle = _days_since(rec.get("last_used_date"), today)
        if cpu is not None and cpu < IDLE_CPU_THRESHOLD_PCT and (days_idle is None or days_idle >= 0):
            if days_idle is None or days_idle >= IDLE_DAYS_THRESHOLD:
                return {
                    "rule_code": "IDLE_VM",
                    "reason": (
                        f"Instance '{rec['resource_id']}' is running with average CPU utilization "
                        f"of {cpu:.1f}% (threshold {IDLE_CPU_THRESHOLD_PCT}%), no meaningful workload "
                        f"for {days_idle if days_idle is not None else 'an extended period'} days."
                    ),
                    "risk_level": "MEDIUM",
                    # rightsizing/stopping recovers most, not all, of the compute spend
                    "estimated_monthly_savings": round(rec.get("monthly_cost", 0.0) * 0.9, 2),
                }
    return None


def rule_unassociated_ip(rec: Dict[str, Any], today: dt.date) -> Optional[Dict[str, Any]]:
    if rec["resource_type"] in IP_TYPES and rec.get("attached") is False:
        return {
            "rule_code": "UNASSOCIATED_IP",
            "reason": (
                f"{rec['resource_type'].replace('_', ' ').title()} '{rec['resource_id']}' is not "
                f"associated with any running resource but is still billed hourly."
            ),
            "risk_level": "LOW",
            "estimated_monthly_savings": rec.get("monthly_cost", 0.0),
        }
    return None


def rule_orphaned_snapshot(rec: Dict[str, Any], today: dt.date) -> Optional[Dict[str, Any]]:
    if rec["resource_type"] == "SNAPSHOT":
        days_old = _days_since(rec.get("last_used_date"), today)
        if rec.get("attached") is False and (days_old is None or days_old >= SNAPSHOT_AGE_THRESHOLD_DAYS):
            return {
                "rule_code": "ORPHANED_SNAPSHOT",
                "reason": (
                    f"Snapshot '{rec['resource_id']}' has no active source volume/disk and is "
                    f"{days_old if days_old is not None else 'an unknown number of'} days old "
                    f"(retention threshold {SNAPSHOT_AGE_THRESHOLD_DAYS} days)."
                ),
                "risk_level": "LOW",
                "estimated_monthly_savings": rec.get("monthly_cost", 0.0),
            }
    return None


def rule_idle_load_balancer(rec: Dict[str, Any], today: dt.date) -> Optional[Dict[str, Any]]:
    if rec["resource_type"] == "LOAD_BALANCER":
        state = (rec.get("state") or "").lower()
        if rec.get("attached") is False or state in {"no_targets", "idle", "unhealthy"}:
            return {
                "rule_code": "IDLE_LOAD_BALANCER",
                "reason": (
                    f"Load balancer '{rec['resource_id']}' has no healthy registered targets "
                    f"but continues to bill for provisioned capacity."
                ),
                "risk_level": "MEDIUM",
                "estimated_monthly_savings": rec.get("monthly_cost", 0.0),
            }
    return None


RULES = [
    rule_unattached_disk,
    rule_stopped_instance_waste,
    rule_idle_vm,
    rule_unassociated_ip,
    rule_orphaned_snapshot,
    rule_idle_load_balancer,
]


def evaluate(rec: Dict[str, Any], today: Optional[dt.date] = None) -> Optional[Dict[str, Any]]:
    """Run all rules against one normalized billing record; return first match, if any."""
    today = today or dt.date.today()
    for rule in RULES:
        finding = rule(rec, today)
        if finding:
            return finding
    return None
