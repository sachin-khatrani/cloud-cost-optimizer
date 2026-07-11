import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.logging_config import setup_logging

setup_logging()  # must run before any other app module logs anything

from app.config import settings
from app.database import run_migrations
from app.routers import ingest, resources, orphaned, summary, export

logger = logging.getLogger("app.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting up -- applying database migrations")
    run_migrations()
    logger.info("Startup complete")
    yield
    logger.info("Shutting down")


app = FastAPI(
    title="Cloud Cost Optimizer & Remediation Engine",
    description=(
        "API-first FinOps tool: ingests AWS/Azure billing exports (CSV/JSON), "
        "detects orphaned/idle resources, and generates exact CLI/API remediation commands."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ingest.router)
app.include_router(resources.router)
app.include_router(orphaned.router)
app.include_router(summary.router)
app.include_router(export.router)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    duration_ms = (time.perf_counter() - start) * 1000
    logger.info(
        "%s %s -> %d (%.1fms)",
        request.method, request.url.path, response.status_code, duration_ms,
    )
    return response


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Consistent JSON shape for request validation failures (bad query params, bad JSON bodies, etc.)."""
    logger.warning("Validation error on %s %s: %s", request.method, request.url.path, exc.errors())
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": "Request validation failed", "errors": exc.errors()},
    )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    """Keeps the same {"detail": ...} shape for explicitly-raised HTTPExceptions."""
    logger.warning("HTTP %d on %s %s: %s", exc.status_code, request.method, request.url.path, exc.detail)
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Last-resort catch-all: never leak internals/stack traces to the client, always log them."""
    logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error"},
    )


@app.get("/")
def root():
    return {"status": "ok", "service": "cloud-cost-optimizer", "docs": "/docs"}


@app.get("/api/health")
def health():
    return {"status": "healthy"}
