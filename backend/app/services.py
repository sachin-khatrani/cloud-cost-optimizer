"""Business logic tying ingestion -> detection -> remediation-generation together."""
import csv
import datetime as dt
import io
import logging
from typing import List, Dict, Any, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app import models
from app.database import utcnow
from app.detection.rules import evaluate
from app.remediation.generator import generate as generate_remediation
from app.ingestion import aws_parser, azure_parser

logger = logging.getLogger("app.services")

PARSERS = {
    "AWS": aws_parser.parse,
    "AZURE": azure_parser.parse,
}


def ingest_file(db: Session, provider: str, filename: str, file_format: str, content: bytes) -> Dict[str, Any]:
    provider = provider.upper()
    if provider not in PARSERS:
        logger.warning("Rejected ingestion for unsupported provider=%s filename=%s", provider, filename)
        raise ValueError(f"Unsupported provider: {provider}")

    logger.info("Ingesting provider=%s filename=%s format=%s", provider, filename, file_format)
    rows, skipped_rows = PARSERS[provider](content, file_format)
    if skipped_rows:
        logger.warning(
            "Skipped %d malformed row(s) (missing resource_id) in %s", skipped_rows, filename
        )

    batch = models.IngestionBatch(
        provider=provider,
        filename=filename,
        file_format=file_format,
        record_count=len(rows),
        uploaded_at=utcnow(),
    )
    db.add(batch)
    db.flush()  # assigns batch.id

    orphaned_count = 0
    waste_total = 0.0
    today = dt.date.today()

    for row in rows:
        record = models.BillingRecord(batch_id=batch.id, **row)
        db.add(record)
        db.flush()  # assigns record.id

        finding = evaluate(row, today)
        if finding:
            orphaned = models.OrphanedResource(
                billing_record_id=record.id,
                provider=row["provider"],
                resource_id=row["resource_id"],
                resource_type=row["resource_type"],
                region=row.get("region"),
                rule_code=finding["rule_code"],
                reason=finding["reason"],
                risk_level=finding["risk_level"],
                estimated_monthly_savings=finding["estimated_monthly_savings"],
                detected_at=utcnow(),
                status="OPEN",
            )
            db.add(orphaned)
            db.flush()

            remediation = generate_remediation(row["provider"], row["resource_type"], finding["rule_code"], row)
            db.add(models.RemediationAction(
                orphaned_resource_id=orphaned.id,
                cli_command=remediation["cli_command"],
                api_logic=remediation["api_logic"],
                warning=remediation.get("warning"),
                generated_at=utcnow(),
            ))

            orphaned_count += 1
            waste_total += finding["estimated_monthly_savings"]

    db.commit()

    logger.info(
        "Ingestion complete batch_id=%d provider=%s records=%d orphaned=%d waste=$%.2f/mo",
        batch.id, provider, len(rows), orphaned_count, waste_total,
    )

    return {
        "batch_id": batch.id,
        "provider": provider,
        "filename": filename,
        "records_ingested": len(rows),
        "skipped_rows": skipped_rows,
        "orphaned_found": orphaned_count,
        "estimated_monthly_waste": round(waste_total, 2),
    }


def compute_summary(db: Session) -> Dict[str, Any]:
    total_records = db.query(func.count(models.BillingRecord.id)).scalar() or 0
    total_spend = db.query(func.coalesce(func.sum(models.BillingRecord.monthly_cost), 0.0)).scalar() or 0.0

    orphaned_q = db.query(models.OrphanedResource).filter(models.OrphanedResource.status == "OPEN")
    total_orphaned = orphaned_q.count()
    total_waste = db.query(
        func.coalesce(func.sum(models.OrphanedResource.estimated_monthly_savings), 0.0)
    ).filter(models.OrphanedResource.status == "OPEN").scalar() or 0.0

    by_provider_rows = (
        db.query(models.BillingRecord.provider, func.coalesce(func.sum(models.BillingRecord.monthly_cost), 0.0))
        .group_by(models.BillingRecord.provider)
        .all()
    )
    by_provider = {p: round(c, 2) for p, c in by_provider_rows}

    total_by_type_rows = (
        db.query(models.BillingRecord.resource_type, func.count(models.BillingRecord.id))
        .group_by(models.BillingRecord.resource_type)
        .all()
    )
    total_resources_by_type = [
        {"resource_type": t, "count": c} for t, c in total_by_type_rows
    ]

    by_type_rows = (
        db.query(
            models.OrphanedResource.resource_type,
            func.count(models.OrphanedResource.id),
            func.coalesce(func.sum(models.OrphanedResource.estimated_monthly_savings), 0.0),
        )
        .filter(models.OrphanedResource.status == "OPEN")
        .group_by(models.OrphanedResource.resource_type)
        .all()
    )
    by_resource_type = [
        {"resource_type": t, "count": c, "estimated_monthly_savings": round(s, 2)}
        for t, c, s in by_type_rows
    ]

    by_rule_rows = (
        db.query(
            models.OrphanedResource.rule_code,
            func.count(models.OrphanedResource.id),
            func.coalesce(func.sum(models.OrphanedResource.estimated_monthly_savings), 0.0),
        )
        .filter(models.OrphanedResource.status == "OPEN")
        .group_by(models.OrphanedResource.rule_code)
        .all()
    )
    by_rule = [
        {"rule_code": r, "count": c, "estimated_monthly_savings": round(s, 2)}
        for r, c, s in by_rule_rows
    ]

    top_waste = (
        orphaned_q.order_by(models.OrphanedResource.estimated_monthly_savings.desc()).limit(10).all()
    )

    return {
        "total_records": total_records,
        "total_monthly_spend": round(total_spend, 2),
        "total_orphaned_resources": total_orphaned,
        "total_estimated_monthly_waste": round(total_waste, 2),
        "waste_pct_of_spend": round((total_waste / total_spend * 100) if total_spend else 0.0, 2),
        "by_provider": by_provider,
        "total_resources_by_type": total_resources_by_type,
        "by_resource_type": by_resource_type,
        "by_rule": by_rule,
        "top_waste_resources": top_waste,
    }


def _query_orphaned(db: Session, provider: Optional[str], status: Optional[str]):
    q = db.query(models.OrphanedResource).options(joinedload(models.OrphanedResource.remediation))
    if provider:
        q = q.filter(models.OrphanedResource.provider == provider.upper())
    if status:
        q = q.filter(models.OrphanedResource.status == status.upper())
    return q.order_by(models.OrphanedResource.provider, models.OrphanedResource.resource_type).all()


def build_remediation_script(db: Session, provider: Optional[str] = None, status: str = "OPEN") -> str:
    """Bundles every matching finding's CLI command into one annotated, reviewable script.

    Nothing is executed by this tool -- the script is only ever generated for a human
    (or a separately-gated pipeline) to read and run.
    """
    items = _query_orphaned(db, provider, status)
    total_savings = sum(i.estimated_monthly_savings for i in items)

    lines = [
        "#!/usr/bin/env bash",
        "# Cloud Cost Optimizer & Remediation Engine -- generated remediation script",
        f"# Generated: {utcnow().isoformat()}Z",
        f"# Scope: provider={provider.upper() if provider else 'ALL'} status={status.upper() if status else 'ALL'}",
        f"# Resources: {len(items)}  |  Estimated monthly savings: ${total_savings:.2f}",
        "#",
        "# REVIEW EVERY COMMAND BEFORE RUNNING. Nothing in this file has been executed",
        "# automatically -- it is a generated recommendation only.",
        "# Requires: AWS CLI / Azure CLI already authenticated for the target account(s).",
        "set -euo pipefail",
        "",
    ]

    if not items:
        lines.append("# No matching orphaned resources -- nothing to remediate.")

    for item in items:
        lines.append(f"# ---- [{item.provider}] {item.resource_type} {item.resource_id} ({item.rule_code}) ----")
        lines.append(f"# Reason: {item.reason}")
        lines.append(f"# Estimated monthly savings: ${item.estimated_monthly_savings:.2f}  |  Risk: {item.risk_level}")
        if item.remediation:
            if item.remediation.warning:
                lines.append(f"# Warning: {item.remediation.warning}")
            lines.append(item.remediation.cli_command)
        else:
            lines.append("# No remediation command generated for this resource -- manual review required.")
        lines.append("")

    return "\n".join(lines)


def build_findings_csv(db: Session, provider: Optional[str] = None, status: Optional[str] = None) -> str:
    """Stakeholder-facing CSV export of orphaned-resource findings."""
    items = _query_orphaned(db, provider, status)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "provider", "resource_id", "resource_type", "region", "rule_code", "reason",
        "risk_level", "estimated_monthly_savings", "status", "detected_at", "cli_command",
    ])
    for i in items:
        writer.writerow([
            i.provider, i.resource_id, i.resource_type, i.region, i.rule_code, i.reason,
            i.risk_level, f"{i.estimated_monthly_savings:.2f}", i.status,
            i.detected_at.isoformat(), i.remediation.cli_command if i.remediation else "",
        ])
    return buf.getvalue()
