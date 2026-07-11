from typing import Optional, List

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app import models, schemas

router = APIRouter(prefix="/api/records", tags=["billing records"])


@router.get("", response_model=List[schemas.BillingRecordOut])
def list_records(
    response: Response,
    provider: Optional[str] = None,
    resource_type: Optional[str] = None,
    region: Optional[str] = None,
    limit: int = Query(500, ge=1, le=5000),
    offset: int = Query(0, ge=0, description="Number of matching rows to skip, for pagination"),
    db: Session = Depends(get_db),
):
    q = db.query(models.BillingRecord)
    if provider:
        q = q.filter(models.BillingRecord.provider == provider.upper())
    if resource_type:
        q = q.filter(models.BillingRecord.resource_type == resource_type.upper())
    if region:
        q = q.filter(models.BillingRecord.region == region)
    response.headers["X-Total-Count"] = str(q.count())
    return q.order_by(models.BillingRecord.id.desc()).offset(offset).limit(limit).all()
