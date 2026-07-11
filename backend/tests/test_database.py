"""SQLite database behavior tests: constraints, cascades, and migrations
actually do what they claim -- not just that the settings are configured
(see test_database_config.py for the PRAGMA/index existence checks).
"""
import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from app import models
from app.config import settings
from app.database import engine as real_engine


def _make_batch(db, provider="AWS"):
    batch = models.IngestionBatch(provider=provider, filename="x.csv", file_format="csv")
    db.add(batch)
    db.flush()
    return batch


def _make_record(db, batch, resource_id="r-1", **kw):
    defaults = dict(provider=batch.provider, resource_id=resource_id, resource_type="EBS_VOLUME", monthly_cost=10.0)
    defaults.update(kw)
    record = models.BillingRecord(batch_id=batch.id, **defaults)
    db.add(record)
    db.flush()
    return record


def _make_orphan(db, record, **kw):
    defaults = dict(
        billing_record_id=record.id, provider=record.provider, resource_id=record.resource_id,
        resource_type=record.resource_type, rule_code="UNATTACHED_DISK", reason="x",
        risk_level="LOW", status="OPEN",
    )
    defaults.update(kw)
    orphan = models.OrphanedResource(**defaults)
    db.add(orphan)
    db.flush()
    return orphan


# ---------------------------------------------------------------------------
# Cascade deletes (ORM-level relationship cascades -- exercised on the
# isolated in-memory test DB, independent of the FK pragma)
# ---------------------------------------------------------------------------

def test_deleting_batch_cascades_to_records_orphans_and_remediation(db_session):
    batch = _make_batch(db_session)
    record = _make_record(db_session, batch)
    orphan = _make_orphan(db_session, record)
    remediation = models.RemediationAction(
        orphaned_resource_id=orphan.id, cli_command="aws ec2 delete-volume --volume-id r-1", api_logic="..."
    )
    db_session.add(remediation)
    db_session.commit()

    assert db_session.query(models.BillingRecord).count() == 1
    assert db_session.query(models.OrphanedResource).count() == 1
    assert db_session.query(models.RemediationAction).count() == 1

    db_session.delete(batch)
    db_session.commit()

    assert db_session.query(models.BillingRecord).count() == 0
    assert db_session.query(models.OrphanedResource).count() == 0
    assert db_session.query(models.RemediationAction).count() == 0


def test_deleting_orphaned_resource_cascades_to_remediation_only(db_session):
    batch = _make_batch(db_session)
    record = _make_record(db_session, batch)
    orphan = _make_orphan(db_session, record)
    db_session.add(models.RemediationAction(orphaned_resource_id=orphan.id, cli_command="x", api_logic="y"))
    db_session.commit()

    db_session.delete(orphan)
    db_session.commit()

    assert db_session.query(models.RemediationAction).count() == 0
    assert db_session.query(models.BillingRecord).count() == 1  # billing record itself survives


# ---------------------------------------------------------------------------
# Constraint enforcement
# ---------------------------------------------------------------------------

def test_orphaned_resource_billing_record_id_must_be_unique(db_session):
    batch = _make_batch(db_session)
    record = _make_record(db_session, batch)
    _make_orphan(db_session, record)
    db_session.commit()

    duplicate = models.OrphanedResource(
        billing_record_id=record.id, provider="AWS", resource_id="r-1", resource_type="EBS_VOLUME",
        rule_code="UNATTACHED_DISK", reason="dup", risk_level="LOW", status="OPEN",
    )
    db_session.add(duplicate)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_billing_record_resource_id_cannot_be_null(db_session):
    batch = _make_batch(db_session)
    record = models.BillingRecord(batch_id=batch.id, provider="AWS", resource_id=None, resource_type="EBS_VOLUME")
    db_session.add(record)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_remediation_action_requires_cli_command(db_session):
    batch = _make_batch(db_session)
    record = _make_record(db_session, batch)
    orphan = _make_orphan(db_session, record)
    db_session.commit()

    bad = models.RemediationAction(orphaned_resource_id=orphan.id, cli_command=None, api_logic="y")
    db_session.add(bad)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_foreign_key_violation_rejected_on_real_engine():
    """The isolated test DB (db_session fixture) is a separate engine that
    never goes through app.database's connect-time PRAGMA foreign_keys=ON,
    so proving FK enforcement actually blocks a bad insert needs the real
    app engine."""
    with pytest.raises(IntegrityError):
        with real_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO billing_records "
                    "(batch_id, provider, resource_id, resource_type, monthly_cost) "
                    "VALUES (999999999, 'AWS', 'ghost-record', 'EBS_VOLUME', 1.0)"
                )
            )


# ---------------------------------------------------------------------------
# Migration round-trip -- every migration's downgrade() must actually work,
# not just upgrade(). Runs against a scratch file, never the real dev DB.
# ---------------------------------------------------------------------------

def _tables_in(db_path: str):
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        with engine.connect() as conn:
            return {
                row[0] for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()
            }
    finally:
        engine.dispose()


def test_migrations_upgrade_downgrade_upgrade_round_trip(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config
    import app.database as db_module

    # alembic/env.py deliberately ignores whatever sqlalchemy.url is passed
    # via Config -- it always re-reads app.database.DATABASE_URL as the
    # single source of truth (so migrations can never point at a different
    # DB than the running app). To point this test at a scratch file instead
    # of the real dev DB, patch that source directly; env.py re-imports it
    # fresh on every alembic command invocation.
    db_file = tmp_path / "migration_roundtrip.db"
    monkeypatch.setattr(db_module, "DATABASE_URL", f"sqlite:///{db_file}")

    cfg = Config(os.path.join(settings.base_dir, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(settings.base_dir, "alembic"))

    app_tables = {"ingestion_batches", "billing_records", "orphaned_resources", "remediation_actions"}

    command.upgrade(cfg, "head")
    assert app_tables <= _tables_in(str(db_file))

    command.downgrade(cfg, "base")
    remaining = _tables_in(str(db_file))
    assert not (app_tables & remaining), f"downgrade left tables behind: {app_tables & remaining}"

    command.upgrade(cfg, "head")  # must be re-appliable after a full downgrade
    assert app_tables <= _tables_in(str(db_file))
