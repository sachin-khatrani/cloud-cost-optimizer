"""Regression test: running Alembic migrations programmatically must not
silently kill the app's own logging (see app/database.py run_migrations()
and alembic/env.py -- alembic's fileConfig() closes existing handlers as a
side effect of logging.shutdown())."""
import logging

from app import logging_config
from app.database import run_migrations


def test_run_migrations_preserves_app_logging_handlers():
    logging_config.setup_logging()
    root = logging.getLogger()
    handlers_before = list(root.handlers)
    level_before = root.level

    assert handlers_before, "test setup problem: no handlers configured"

    run_migrations()  # idempotent -- safe to call against the real dev DB, already at head

    assert root.handlers == handlers_before
    assert root.level == level_before

    # the handlers must still be live (not closed) -- emit a record and confirm no error
    logger = logging.getLogger("app.tests.migration_regression")
    logger.info("post-migration logging still works")
