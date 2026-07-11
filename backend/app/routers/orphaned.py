from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.security import require_api_key
from app import models, schemas

router = APIRouter(prefix="/api/orphaned", tags=["orphaned resources"])


class StatusUpdate(BaseModel):
    status: str  # OPEN | DISMISSED | REMEDIATED


@router.get("", response_model=List[schemas.OrphanedResourceOut])
def list_orphaned(
    response: Response,
    provider: Optional[str] = None,
    resource_type: Optional[str] = None,
    rule_code: Optional[str] = None,
    status: Optional[str] = None,
    region: Optional[str] = None,
    q: Optional[str] = Query(None, description="Free-text search over resource_id and reason"),
    limit: int = Query(1000, ge=1, le=5000),
    offset: int = Query(0, ge=0, description="Number of matching rows to skip, for pagination"),
    db: Session = Depends(get_db),
):
    query = db.query(models.OrphanedResource).options(joinedload(models.OrphanedResource.remediation))
    if provider:
        query = query.filter(models.OrphanedResource.provider == provider.upper())
    if resource_type:
        query = query.filter(models.OrphanedResource.resource_type == resource_type.upper())
    if rule_code:
        query = query.filter(models.OrphanedResource.rule_code == rule_code.upper())
    if status:
        query = query.filter(models.OrphanedResource.status == status.upper())
    if region:
        query = query.filter(models.OrphanedResource.region == region)
    if q:
        like = f"%{q}%"
        query = query.filter(
            or_(models.OrphanedResource.resource_id.ilike(like), models.OrphanedResource.reason.ilike(like))
        )
    # Total count of MATCHING rows (before offset/limit) lets clients page
    # through results without guessing whether more data exists.
    response.headers["X-Total-Count"] = str(query.count())
    return (
        query.order_by(models.OrphanedResource.estimated_monthly_savings.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


@router.get("/{orphaned_id}", response_model=schemas.OrphanedResourceOut)
def get_orphaned(orphaned_id: int, db: Session = Depends(get_db)):
    obj = (
        db.query(models.OrphanedResource)
        .options(joinedload(models.OrphanedResource.remediation))
        .filter(models.OrphanedResource.id == orphaned_id)
        .first()
    )
    if not obj:
        raise HTTPException(status_code=404, detail="Not found")
    return obj


@router.patch("/{orphaned_id}/status", response_model=schemas.OrphanedResourceOut, dependencies=[Depends(require_api_key)])
def update_status(orphaned_id: int, payload: StatusUpdate, db: Session = Depends(get_db)):
    obj = db.query(models.OrphanedResource).filter(models.OrphanedResource.id == orphaned_id).first()
    if not obj:
        raise HTTPException(status_code=404, detail="Not found")
    if payload.status.upper() not in ("OPEN", "DISMISSED", "REMEDIATED"):
        raise HTTPException(status_code=400, detail="status must be OPEN, DISMISSED, or REMEDIATED")
    obj.status = payload.status.upper()
    db.commit()
    db.refresh(obj)
    return obj
