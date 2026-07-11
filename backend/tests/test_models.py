import pytest

from app import models


def test_billing_record_rejects_invalid_provider(db_session):
    batch = models.IngestionBatch(provider="AWS", filename="x.csv", file_format="csv")
    db_session.add(batch)
    db_session.flush()

    with pytest.raises(ValueError):
        models.BillingRecord(batch_id=batch.id, provider="GCP", resource_id="r-1", resource_type="EC2_INSTANCE")


def test_billing_record_normalizes_provider_case(db_session):
    batch = models.IngestionBatch(provider="aws", filename="x.csv", file_format="csv")
    assert batch.provider == "AWS"


def test_orphaned_resource_rejects_invalid_risk_level(db_session):
    with pytest.raises(ValueError):
        models.OrphanedResource(
            billing_record_id=1, provider="AWS", resource_id="r-1", resource_type="EBS_VOLUME",
            rule_code="UNATTACHED_DISK", reason="x", risk_level="EXTREME",
        )


def test_orphaned_resource_rejects_invalid_status(db_session):
    with pytest.raises(ValueError):
        models.OrphanedResource(
            billing_record_id=1, provider="AWS", resource_id="r-1", resource_type="EBS_VOLUME",
            rule_code="UNATTACHED_DISK", reason="x", risk_level="LOW", status="ARCHIVED",
        )


def test_orphaned_resource_accepts_valid_values(db_session):
    o = models.OrphanedResource(
        billing_record_id=1, provider="azure", resource_id="r-1", resource_type="MANAGED_DISK",
        rule_code="UNATTACHED_DISK", reason="x", risk_level="medium", status="open",
    )
    assert o.provider == "AZURE"
    assert o.risk_level == "MEDIUM"
    assert o.status == "OPEN"


def test_repr_methods_do_not_raise():
    batch = models.IngestionBatch(id=1, provider="AWS", filename="x.csv")
    assert "IngestionBatch" in repr(batch)
    record = models.BillingRecord(id=1, provider="AWS", resource_id="r-1")
    assert "BillingRecord" in repr(record)
    orphan = models.OrphanedResource(id=1, provider="AWS", resource_id="r-1", rule_code="X", status="OPEN")
    assert "OrphanedResource" in repr(orphan)
    remediation = models.RemediationAction(id=1, orphaned_resource_id=1)
    assert "RemediationAction" in repr(remediation)
