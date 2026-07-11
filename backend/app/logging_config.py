"""Structured logging setup. Call setup_logging() once, before anything else runs.

Level and file-logging are configured via app.config.settings (LOG_LEVEL,
COST_OPT_LOG_TO_FILE env vars).
"""
import logging
import os
import sys

from app.config import settings

LOG_DIR = os.path.join(settings.base_dir, "logs")

_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
_DATEFMT = "%Y-%m-%d %H:%M:%S"

_configured = False


def setup_logging() -> None:
    global _configured
    if _configured:
        return  # avoid duplicate handlers under --reload / repeated test imports

    level = getattr(logging, settings.log_level, logging.INFO)

    root = logging.getLogger()
    root.setLevel(level)

    formatter = logging.Formatter(_FORMAT, datefmt=_DATEFMT)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    root.addHandler(console_handler)

    if settings.log_to_file:
        os.makedirs(LOG_DIR, exist_ok=True)
        from logging.handlers import RotatingFileHandler

        file_handler = RotatingFileHandler(
            os.path.join(LOG_DIR, "app.log"), maxBytes=5 * 1024 * 1024, backupCount=3
        )
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)

    # Quiet noisy third-party loggers down to WARNING unless the caller explicitly wants DEBUG everywhere.
    if level > logging.DEBUG:
        logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
        logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

    _configured = True


def is_configured() -> bool:
    return _configured
