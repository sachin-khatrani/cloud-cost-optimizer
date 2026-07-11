import datetime as dt

from app.detection import rules

TODAY = dt.date(2026, 7, 10)


def rec(**overrides):
    base = {
        "provider": "AWS",
        "resource_id": "res-1",
        "resource_type": "EBS_VOLUME",
        "region": "us-east-1",
        "state": None,
        "attached": None,
        "cpu_utilization_pct": None,
        "last_used_date": None,
        "monthly_cost": 10.0,
    }
    base.update(overrides)
    return base


def test_unattached_disk_flagged():
    r = rec(resource_type="EBS_VOLUME", attached=False, monthly_cost=12.5)
    finding = rules.evaluate(r, TODAY)
    assert finding["rule_code"] == "UNATTACHED_DISK"
    assert finding["estimated_monthly_savings"] == 12.5


def test_attached_disk_not_flagged():
    r = rec(resource_type="EBS_VOLUME", attached=True)
    assert rules.evaluate(r, TODAY) is None


def test_stopped_instance_waste():
    r = rec(resource_type="EC2_INSTANCE", state="stopped", monthly_cost=18.0)
    finding = rules.evaluate(r, TODAY)
    assert finding["rule_code"] == "STOPPED_INSTANCE_WASTE"


def test_stopped_instance_zero_cost_not_flagged():
    r = rec(resource_type="EC2_INSTANCE", state="stopped", monthly_cost=0.0)
    assert rules.evaluate(r, TODAY) is None


def test_idle_vm_flagged_low_cpu_old():
    r = rec(
        resource_type="EC2_INSTANCE", state="running", cpu_utilization_pct=2.0,
        last_used_date=TODAY - dt.timedelta(days=30), monthly_cost=100.0,
    )
    finding = rules.evaluate(r, TODAY)
    assert finding["rule_code"] == "IDLE_VM"
    assert finding["estimated_monthly_savings"] == 90.0  # 90% of cost


def test_idle_vm_not_flagged_recent_activity():
    r = rec(
        resource_type="EC2_INSTANCE", state="running", cpu_utilization_pct=2.0,
        last_used_date=TODAY - dt.timedelta(days=3), monthly_cost=100.0,
    )
    assert rules.evaluate(r, TODAY) is None


def test_idle_vm_not_flagged_high_cpu():
    r = rec(
        resource_type="EC2_INSTANCE", state="running", cpu_utilization_pct=75.0,
        last_used_date=TODAY - dt.timedelta(days=30), monthly_cost=100.0,
    )
    assert rules.evaluate(r, TODAY) is None


def test_unassociated_ip_flagged():
    r = rec(resource_type="ELASTIC_IP", attached=False, monthly_cost=3.6)
    finding = rules.evaluate(r, TODAY)
    assert finding["rule_code"] == "UNASSOCIATED_IP"


def test_associated_ip_not_flagged():
    r = rec(resource_type="ELASTIC_IP", attached=True, monthly_cost=3.6)
    assert rules.evaluate(r, TODAY) is None


def test_orphaned_snapshot_old_flagged():
    r = rec(
        resource_type="SNAPSHOT", attached=False,
        last_used_date=TODAY - dt.timedelta(days=200), monthly_cost=4.0,
    )
    finding = rules.evaluate(r, TODAY)
    assert finding["rule_code"] == "ORPHANED_SNAPSHOT"


def test_recent_snapshot_not_flagged():
    r = rec(
        resource_type="SNAPSHOT", attached=False,
        last_used_date=TODAY - dt.timedelta(days=5), monthly_cost=4.0,
    )
    assert rules.evaluate(r, TODAY) is None


def test_idle_load_balancer_no_targets():
    r = rec(resource_type="LOAD_BALANCER", state="no_targets", attached=False, monthly_cost=22.0)
    finding = rules.evaluate(r, TODAY)
    assert finding["rule_code"] == "IDLE_LOAD_BALANCER"


def test_healthy_load_balancer_not_flagged():
    r = rec(resource_type="LOAD_BALANCER", state="healthy", attached=True, monthly_cost=22.0)
    assert rules.evaluate(r, TODAY) is None


def test_unknown_resource_type_not_flagged():
    r = rec(resource_type="RDS_INSTANCE", attached=True, monthly_cost=200.0)
    assert rules.evaluate(r, TODAY) is None
