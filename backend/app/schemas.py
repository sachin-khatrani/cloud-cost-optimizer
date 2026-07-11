"""Pydantic response/request schemas."""
import datetime as dt
from typing import Optional, List

from pydantic import BaseModel, ConfigDict


class IngestionResult(BaseModel):
    batch_id: int
    provider: str
    filename: str
    records_ingested: int
    skipped_rows: int
    orphaned_found: int
    estimated_monthly_waste: float


class BillingRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    provider: str
    resource_id: str
    resource_type: str
    service: Optional[str] = None
    account_id: Optional[str] = None
    region: Optional[str] = None
    state: Optional[str] = None
    attached: Optional[bool] = None
    cpu_utilization_pct: Optional[float] = None
    last_used_date: Optional[dt.date] = None
    monthly_cost: float
    billing_period: Optional[str] = None
    usage_type: Optional[str] = None


class RemediationActionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    cli_command: str
    api_logic: str
    warning: Optional[str] = None


class OrphanedResourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    provider: str
    resource_id: str
    resource_type: str
    region: Optional[str] = None
    rule_code: str
    reason: str
    risk_level: str
    estimated_monthly_savings: float
    status: str
    detected_at: dt.datetime
    remediation: Optional[RemediationActionOut] = None


class SummaryOut(BaseModel):
    total_records: int
    total_monthly_spend: float
    total_orphaned_resources: int
    total_estimated_monthly_waste: float
    waste_pct_of_spend: float
    by_provider: dict
    total_resources_by_type: List[dict]
    by_resource_type: List[dict]
    by_rule: List[dict]
    top_waste_resources: List[OrphanedResourceOut]
