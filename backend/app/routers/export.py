from typing import Optional

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app import services

router = APIRouter(prefix="/api/export", tags=["export"])


@router.get("/remediation-script")
def export_remediation_script(
    provider: Optional[str] = None,
    status: str = "OPEN",
    db: Session = Depends(get_db),
):
    """Downloadable bash script bundling the exact CLI command for every matching
    orphaned resource. Nothing is executed -- this only generates the script."""
    script = services.build_remediation_script(db, provider, status)
    filename = f"remediation_{(provider or 'all').lower()}_{status.lower()}.sh"
    return PlainTextResponse(
        script,
        media_type="text/x-sh",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/findings-csv")
def export_findings_csv(
    provider: Optional[str] = None,
    status: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Downloadable CSV report of orphaned-resource findings for stakeholders."""
    csv_text = services.build_findings_csv(db, provider, status)
    filename = f"orphaned_findings_{(provider or 'all').lower()}.csv"
    return PlainTextResponse(
        csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )
