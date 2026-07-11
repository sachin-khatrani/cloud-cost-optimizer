import logging

from fastapi import APIRouter, Depends, UploadFile, File, HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.security import require_api_key
from app import services, schemas

logger = logging.getLogger("app.routers.ingest")

router = APIRouter(prefix="/api/ingest", tags=["ingestion"], dependencies=[Depends(require_api_key)])


@router.post("/{provider}", response_model=schemas.IngestionResult)
async def ingest(provider: str, file: UploadFile = File(...), db: Session = Depends(get_db)):
    provider = provider.upper()
    if provider not in ("AWS", "AZURE"):
        logger.warning("Rejected ingest request: unsupported provider=%r", provider)
        raise HTTPException(status_code=400, detail="provider must be 'aws' or 'azure'")

    filename = file.filename or "upload"
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ("csv", "json"):
        logger.warning("Rejected ingest request: unsupported file extension for filename=%r", filename)
        raise HTTPException(status_code=400, detail="file must be .csv or .json")

    # Bound the read regardless of what (spoofable) Content-Length claims --
    # reading MAX+1 bytes lets us detect an oversized upload without ever
    # buffering more than that in memory.
    max_bytes = settings.max_upload_size_bytes
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        logger.warning("Rejected ingest request: filename=%r exceeds %dMB limit", filename, settings.max_upload_size_mb)
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds maximum upload size of {settings.max_upload_size_mb}MB",
        )

    try:
        result = services.ingest_file(db, provider, filename, ext, content)
    except ValueError as e:
        logger.warning("Ingestion rejected for filename=%r: %s", filename, e)
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        logger.exception("Unexpected error ingesting filename=%r provider=%s", filename, provider)
        raise HTTPException(status_code=422, detail="Failed to parse/ingest file -- check the file format and content.")

    return result
