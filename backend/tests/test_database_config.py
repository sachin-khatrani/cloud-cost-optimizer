"""Verifies the SQLite-specific correctness/performance settings actually
take effect on the real app engine (not the isolated in-memory test engine
used by the `client`/`db_session` fixtures, which don't go through
app.database's connect event listener)."""
from sqlalchemy import text

from app.database import engine


def test_foreign_keys_enforcement_enabled():
    with engine.connect() as conn:
        result = conn.execute(text("PRAGMA foreign_keys")).scalar()
    assert result == 1


def test_wal_mode_enabled():
    with engine.connect() as conn:
        result = conn.execute(text("PRAGMA journal_mode")).scalar()
    assert result.lower() == "wal"


def test_batch_id_index_exists():
    with engine.connect() as conn:
        names = [
            row[0] for row in conn.execute(
                text("SELECT name FROM sqlite_master WHERE type='index'")
            ).fetchall()
        ]
    assert "ix_billing_records_batch_id" in names
