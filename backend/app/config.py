"""Centralized application settings (12-factor style: env vars, sane defaults).

Every previously-scattered os.environ.get() call in database.py,
logging_config.py, detection/rules.py, and main.py now reads from this one
object, so the full set of tunable knobs is discoverable in a single place.
"""
import os
from dataclasses import dataclass, field
from typing import List, Optional


def _env_bool(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes")


def _env_list(name: str, default: List[str]) -> List[str]:
    raw = os.environ.get(name)
    if not raw:
        return default
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass
class Settings:
    # -- Database --
    base_dir: str = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    db_path: str = field(default_factory=lambda: os.environ.get(
        "COST_OPT_DB_PATH",
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cost_optimizer.db"),
    ))

    # -- CORS --
    # "*" is dev-friendly but must be tightened before any real deployment
    # (see README security section). Comma-separated list, e.g.
    # "http://localhost:8501,https://dashboard.example.com".
    cors_origins: List[str] = field(default_factory=lambda: _env_list("COST_OPT_CORS_ORIGINS", ["*"]))

    # -- Logging --
    log_level: str = field(default_factory=lambda: os.environ.get("LOG_LEVEL", "INFO").upper())
    log_to_file: bool = field(default_factory=lambda: _env_bool("COST_OPT_LOG_TO_FILE", True))

    # -- Detection thresholds --
    idle_cpu_threshold_pct: float = field(
        default_factory=lambda: float(os.environ.get("COST_OPT_IDLE_CPU_THRESHOLD_PCT", 5.0))
    )
    idle_days_threshold: int = field(
        default_factory=lambda: int(os.environ.get("COST_OPT_IDLE_DAYS_THRESHOLD", 14))
    )
    snapshot_age_threshold_days: int = field(
        default_factory=lambda: int(os.environ.get("COST_OPT_SNAPSHOT_AGE_THRESHOLD_DAYS", 90))
    )

    # -- Security --
    # Optional shared-secret gate on mutating endpoints (ingest/reset/status
    # change). Unset (default) = no auth required, matching the tool's
    # current demo/local-only posture. Set COST_OPT_API_KEY to require every
    # mutating request to send a matching X-API-Key header.
    api_key: Optional[str] = field(default_factory=lambda: os.environ.get("COST_OPT_API_KEY") or None)

    # Reject uploads above this size before reading them into memory.
    max_upload_size_mb: int = field(
        default_factory=lambda: int(os.environ.get("COST_OPT_MAX_UPLOAD_SIZE_MB", 25))
    )

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.db_path}"

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024


settings = Settings()
