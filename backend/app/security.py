"""Optional shared-secret auth for mutating endpoints (ingest, reset, status
change). Off by default -- matches the tool's current demo/local-only
posture, where anyone who can reach the API is trusted. Set COST_OPT_API_KEY
to require every mutating request to send a matching X-API-Key header; this
is a deliberately lightweight gate, not a replacement for real auth (OAuth2/
JWT/session-based) before any multi-tenant or internet-facing deployment.
"""
import logging
from typing import Optional

from fastapi import Header, HTTPException, status

from app.config import settings

logger = logging.getLogger("app.security")


async def require_api_key(x_api_key: Optional[str] = Header(default=None)) -> None:
    if not settings.api_key:
        return  # auth disabled -- no key configured
    if x_api_key != settings.api_key:
        logger.warning("Rejected request: missing or invalid X-API-Key header")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid X-API-Key header",
        )
