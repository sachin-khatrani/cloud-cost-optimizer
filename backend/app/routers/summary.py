from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.security import require_api_key
from app import services, schemas, models
from app.detection import rules as detection_rules

router = APIRouter(prefix="/api", tags=["summary"])


@router.get("/summary", response_model=schemas.SummaryOut)
def summary(db: Session = Depends(get_db)):
    return services.compute_summary(db)


@router.get("/config")
def config():
    """Current detection thresholds -- tune via env vars, see rules.py docstring."""
    return {
        "idle_cpu_threshold_pct": detection_rules.IDLE_CPU_THRESHOLD_PCT,
        "idle_days_threshold": detection_rules.IDLE_DAYS_THRESHOLD,
        "snapshot_age_threshold_days": detection_rules.SNAPSHOT_AGE_THRESHOLD_DAYS,
    }


@router.post("/reset", dependencies=[Depends(require_api_key)])
def reset(db: Session = Depends(get_db)):
    db.query(models.RemediationAction).delete()
    db.query(models.OrphanedResource).delete()
    db.query(models.BillingRecord).delete()
    db.query(models.IngestionBatch).delete()
    db.commit()
    return {"status": "ok", "message": "All ingested data cleared."}
