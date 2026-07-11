"""SQLite database engine/session setup (free-tier, zero-config, file-based)."""
import datetime as dt
import logging
import os
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, declarative_base

from app.config import settings

BASE_DIR = settings.base_dir
DB_PATH = settings.db_path
DATABASE_URL = settings.database_url

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})


@event.listens_for(engine, "connect")
def _set_sqlite_pragmas(dbapi_connection, connection_record):
    """SQLite defaults that matter for correctness and concurrent access:
    - foreign_keys: OFF by default in SQLite -- without this, FK constraints
      (and therefore referential integrity beyond what the ORM enforces in
      Python) are silently not checked at the database level.
    - journal_mode=WAL: lets readers (e.g. the dashboard polling /api/summary)
      proceed without blocking on an in-progress ingestion write, instead of
      SQLite's default rollback-journal mode which takes an exclusive lock.
    """
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def run_migrations() -> None:
    """Applies Alembic migrations up to head. This is the single source of
    truth for schema -- the app never calls Base.metadata.create_all()
    against its own runtime database, only Alembic does (see alembic/).

    Alembic's env.py calls logging.config.fileConfig(alembic.ini) internally,
    which reconfigures the ROOT logger (level + handlers) as a side effect --
    that would silently discard the app's own logging setup. Save and restore
    root logger state around the call so the app's handlers survive.
    """
    root_logger = logging.getLogger()
    saved_handlers = root_logger.handlers[:]
    saved_level = root_logger.level

    from alembic import command
    from alembic.config import Config

    alembic_cfg = Config(os.path.join(BASE_DIR, "alembic.ini"))
    alembic_cfg.set_main_option("script_location", os.path.join(BASE_DIR, "alembic"))
    command.upgrade(alembic_cfg, "head")

    root_logger.handlers = saved_handlers
    root_logger.setLevel(saved_level)


def utcnow() -> dt.datetime:
    """Timezone-naive UTC now (matches SQLite's tz-naive DateTime storage)."""
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
