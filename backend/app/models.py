"""SQLAlchemy ORM models."""
import datetime as dt

from sqlalchemy import (
    Column, Integer, String, Float, Boolean, DateTime, Date, Text, ForeignKey, Index
)
from sqlalchemy.orm import relationship, validates

from app.database import Base, utcnow

VALID_PROVIDERS = {"AWS", "AZURE"}
VALID_RISK_LEVELS = {"LOW", "MEDIUM", "HIGH"}
VALID_ORPHAN_STATUSES = {"OPEN", "DISMISSED", "REMEDIATED"}


class IngestionBatch(Base):
    __tablename__ = "ingestion_batches"

    id = Column(Integer, primary_key=True, index=True)
    provider = Column(String(16), nullable=False)          # AWS | AZURE
    filename = Column(String(255), nullable=False)
    file_format = Column(String(8), nullable=False)         # csv | json
    record_count = Column(Integer, default=0)
    uploaded_at = Column(DateTime, default=utcnow)

    records = relationship("BillingRecord", back_populates="batch", cascade="all, delete-orphan")

    @validates("provider")
    def _validate_provider(self, key, value):
        v = (value or "").upper()
        if v not in VALID_PROVIDERS:
            raise ValueError(f"Invalid provider {value!r}; must be one of {sorted(VALID_PROVIDERS)}")
        return v

    def __repr__(self):
        return f"<IngestionBatch id={self.id} provider={self.provider} filename={self.filename!r}>"


class BillingRecord(Base):
    """Normalized row from an AWS/Azure billing+inventory export."""
    __tablename__ = "billing_records"

    id = Column(Integer, primary_key=True, index=True)
    batch_id = Column(Integer, ForeignKey("ingestion_batches.id"), nullable=False, index=True)

    provider = Column(String(16), nullable=False, index=True)       # AWS | AZURE
    resource_id = Column(String(255), nullable=False, index=True)
    resource_type = Column(String(64), nullable=False, index=True)  # normalized type, e.g. EBS_VOLUME
    service = Column(String(128))
    account_id = Column(String(64))
    region = Column(String(64))
    state = Column(String(64))              # running, stopped, deallocated, available, in-use, ...
    attached = Column(Boolean, default=None)
    cpu_utilization_pct = Column(Float, nullable=True)
    last_used_date = Column(Date, nullable=True)
    monthly_cost = Column(Float, default=0.0)
    billing_period = Column(String(16))     # e.g. 2026-06
    usage_type = Column(String(255))
    tags_json = Column(Text)                # raw JSON string of tags
    raw_row_json = Column(Text)             # original row, for audit/debug

    batch = relationship("IngestionBatch", back_populates="records")
    orphan_finding = relationship(
        "OrphanedResource", back_populates="billing_record", uselist=False,
        cascade="all, delete-orphan"
    )

    @validates("provider")
    def _validate_provider(self, key, value):
        v = (value or "").upper()
        if v not in VALID_PROVIDERS:
            raise ValueError(f"Invalid provider {value!r}; must be one of {sorted(VALID_PROVIDERS)}")
        return v

    def __repr__(self):
        return f"<BillingRecord id={self.id} provider={self.provider} resource_id={self.resource_id!r}>"


class OrphanedResource(Base):
    """A billing record flagged by the detection engine as waste."""
    __tablename__ = "orphaned_resources"
    __table_args__ = (
        Index("ix_orphaned_resources_status_provider", "status", "provider"),
    )

    id = Column(Integer, primary_key=True, index=True)
    billing_record_id = Column(Integer, ForeignKey("billing_records.id"), nullable=False, unique=True)

    provider = Column(String(16), nullable=False, index=True)
    resource_id = Column(String(255), nullable=False, index=True)
    resource_type = Column(String(64), nullable=False, index=True)
    region = Column(String(64))
    rule_code = Column(String(64), nullable=False)          # e.g. UNATTACHED_DISK
    reason = Column(Text, nullable=False)
    risk_level = Column(String(16), default="LOW")          # LOW | MEDIUM | HIGH
    estimated_monthly_savings = Column(Float, default=0.0)
    detected_at = Column(DateTime, default=utcnow)
    status = Column(String(16), default="OPEN")             # OPEN | DISMISSED | REMEDIATED

    billing_record = relationship("BillingRecord", back_populates="orphan_finding")
    remediation = relationship(
        "RemediationAction", back_populates="orphaned_resource", uselist=False,
        cascade="all, delete-orphan"
    )

    @validates("provider")
    def _validate_provider(self, key, value):
        v = (value or "").upper()
        if v not in VALID_PROVIDERS:
            raise ValueError(f"Invalid provider {value!r}; must be one of {sorted(VALID_PROVIDERS)}")
        return v

    @validates("risk_level")
    def _validate_risk_level(self, key, value):
        v = (value or "").upper()
        if v not in VALID_RISK_LEVELS:
            raise ValueError(f"Invalid risk_level {value!r}; must be one of {sorted(VALID_RISK_LEVELS)}")
        return v

    @validates("status")
    def _validate_status(self, key, value):
        v = (value or "").upper()
        if v not in VALID_ORPHAN_STATUSES:
            raise ValueError(f"Invalid status {value!r}; must be one of {sorted(VALID_ORPHAN_STATUSES)}")
        return v

    def __repr__(self):
        return (
            f"<OrphanedResource id={self.id} provider={self.provider} "
            f"resource_id={self.resource_id!r} rule_code={self.rule_code} status={self.status}>"
        )


class RemediationAction(Base):
    """Generated CLI/API remediation for an orphaned resource. Never auto-executed."""
    __tablename__ = "remediation_actions"

    id = Column(Integer, primary_key=True, index=True)
    orphaned_resource_id = Column(Integer, ForeignKey("orphaned_resources.id"), nullable=False, unique=True)

    cli_command = Column(Text, nullable=False)
    api_logic = Column(Text, nullable=False)      # pseudo-code / SDK call description
    warning = Column(Text)
    generated_at = Column(DateTime, default=utcnow)

    orphaned_resource = relationship("OrphanedResource", back_populates="remediation")

    def __repr__(self):
        return f"<RemediationAction id={self.id} orphaned_resource_id={self.orphaned_resource_id}>"
