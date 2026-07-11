"""Dedicated unit tests for the cost/savings aggregation math in
services.compute_summary(). Detection-rule-level savings math (e.g. the
IDLE_VM 90%-of-cost multiplier) is covered in test_rules.py; this file
covers the summary-level aggregation: totals, rounding, status filtering,
per-provider/per-type breakdowns, and ordering/limits.

Uses the db_session fixture directly (not the API) for full control over
edge cases like mixed OPEN/DISMISSED/REMEDIATED status.
"""
from app import models
from app.services import compute_summary


def _make_batch(db, provider="AWS"):
    batch = models.IngestionBatch(provider=provider, filename="x.csv", file_format="csv")
    db.add(batch)
    db.flush()
    return batch


def _make_record(db, batch, resource_id, resource_type="EC2_INSTANCE", monthly_cost=100.0):
    record = models.BillingRecord(
        batch_id=batch.id, provider=batch.provider, resource_id=resource_id,
        resource_type=resource_type, monthly_cost=monthly_cost,
    )
    db.add(record)
    db.flush()
    return record


def _make_orphan(db, record, savings, status="OPEN", rule_code="IDLE_VM"):
    orphan = models.OrphanedResource(
        billing_record_id=record.id, provider=record.provider, resource_id=record.resource_id,
        resource_type=record.resource_type, rule_code=rule_code, reason="x", risk_level="MEDIUM",
        estimated_monthly_savings=savings, status=status,
    )
    db.add(orphan)
    db.flush()
    return orphan


def test_empty_database_yields_zeroed_summary_without_division_by_zero(db_session):
    summary = compute_summary(db_session)

    assert summary["total_records"] == 0
    assert summary["total_monthly_spend"] == 0.0
    assert summary["total_orphaned_resources"] == 0
    assert summary["total_estimated_monthly_waste"] == 0.0
    assert summary["waste_pct_of_spend"] == 0.0  # must not raise ZeroDivisionError
    assert summary["by_provider"] == {}
    assert summary["total_resources_by_type"] == []
    assert summary["by_resource_type"] == []
    assert summary["by_rule"] == []
    assert summary["top_waste_resources"] == []


def test_waste_percentage_of_spend_calculation(db_session):
    batch = _make_batch(db_session)
    r1 = _make_record(db_session, batch, "r-1", monthly_cost=800.0)
    r2 = _make_record(db_session, batch, "r-2", monthly_cost=200.0)
    _make_orphan(db_session, r1, savings=250.0)
    db_session.commit()

    summary = compute_summary(db_session)
    assert summary["total_monthly_spend"] == 1000.0
    assert summary["total_estimated_monthly_waste"] == 250.0
    assert summary["waste_pct_of_spend"] == 25.0  # 250 / 1000 * 100


def test_monetary_values_rounded_to_two_decimal_places(db_session):
    batch = _make_batch(db_session)
    r1 = _make_record(db_session, batch, "r-1", monthly_cost=33.336)
    r2 = _make_record(db_session, batch, "r-2", monthly_cost=10.001)
    _make_orphan(db_session, r1, savings=12.344)
    db_session.commit()

    summary = compute_summary(db_session)
    assert summary["total_monthly_spend"] == 43.34  # 33.336 + 10.001 = 43.337 -> 43.34
    assert summary["total_estimated_monthly_waste"] == 12.34


def test_only_open_resources_count_toward_orphaned_totals(db_session):
    batch = _make_batch(db_session)
    r1 = _make_record(db_session, batch, "r-1")
    r2 = _make_record(db_session, batch, "r-2")
    r3 = _make_record(db_session, batch, "r-3")
    _make_orphan(db_session, r1, savings=10.0, status="OPEN")
    _make_orphan(db_session, r2, savings=20.0, status="DISMISSED")
    _make_orphan(db_session, r3, savings=30.0, status="REMEDIATED")
    db_session.commit()

    summary = compute_summary(db_session)
    assert summary["total_orphaned_resources"] == 1
    assert summary["total_estimated_monthly_waste"] == 10.0
    # but the scanned-resource totals are unaffected by orphan status
    assert summary["total_records"] == 3
    assert summary["total_monthly_spend"] == 300.0


def test_by_provider_spend_breakdown(db_session):
    aws_batch = _make_batch(db_session, provider="AWS")
    azure_batch = _make_batch(db_session, provider="AZURE")
    _make_record(db_session, aws_batch, "a-1", monthly_cost=100.0)
    _make_record(db_session, aws_batch, "a-2", monthly_cost=50.0)
    _make_record(db_session, azure_batch, "z-1", monthly_cost=250.0)
    db_session.commit()

    summary = compute_summary(db_session)
    assert summary["by_provider"] == {"AWS": 150.0, "AZURE": 250.0}


def test_total_resources_by_type_counts_all_scanned_records_regardless_of_orphan_status(db_session):
    batch = _make_batch(db_session)
    r1 = _make_record(db_session, batch, "r-1", resource_type="EBS_VOLUME")
    r2 = _make_record(db_session, batch, "r-2", resource_type="EBS_VOLUME")
    r3 = _make_record(db_session, batch, "r-3", resource_type="EC2_INSTANCE")
    _make_orphan(db_session, r1, savings=5.0)  # only one of the three is orphaned
    db_session.commit()

    summary = compute_summary(db_session)
    dist = {row["resource_type"]: row["count"] for row in summary["total_resources_by_type"]}
    assert dist == {"EBS_VOLUME": 2, "EC2_INSTANCE": 1}


def test_by_resource_type_savings_breakdown_is_orphaned_only(db_session):
    batch = _make_batch(db_session)
    r1 = _make_record(db_session, batch, "r-1", resource_type="EBS_VOLUME")
    r2 = _make_record(db_session, batch, "r-2", resource_type="EBS_VOLUME")
    _make_orphan(db_session, r1, savings=10.0)
    _make_orphan(db_session, r2, savings=15.0)
    db_session.commit()

    summary = compute_summary(db_session)
    assert summary["by_resource_type"] == [
        {"resource_type": "EBS_VOLUME", "count": 2, "estimated_monthly_savings": 25.0}
    ]


def test_by_rule_savings_breakdown(db_session):
    batch = _make_batch(db_session)
    r1 = _make_record(db_session, batch, "r-1")
    r2 = _make_record(db_session, batch, "r-2")
    _make_orphan(db_session, r1, savings=10.0, rule_code="IDLE_VM")
    _make_orphan(db_session, r2, savings=5.0, rule_code="UNATTACHED_DISK")
    db_session.commit()

    summary = compute_summary(db_session)
    by_rule = {row["rule_code"]: row["estimated_monthly_savings"] for row in summary["by_rule"]}
    assert by_rule == {"IDLE_VM": 10.0, "UNATTACHED_DISK": 5.0}


def test_top_waste_resources_ordered_descending_and_capped_at_ten(db_session):
    batch = _make_batch(db_session)
    for i in range(12):
        record = _make_record(db_session, batch, f"r-{i}")
        _make_orphan(db_session, record, savings=float(i))
    db_session.commit()

    summary = compute_summary(db_session)
    top = summary["top_waste_resources"]
    assert len(top) == 10
    savings = [o.estimated_monthly_savings for o in top]
    assert savings == sorted(savings, reverse=True)
    assert savings[0] == 11.0  # highest of the 12 created (0..11)
    assert 0.0 not in savings and 1.0 not in savings  # the two lowest got cut off
