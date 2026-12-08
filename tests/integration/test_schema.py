"""Audit-trail guarantees of the ClickHouse schema."""


def test_rejected_rows_never_expire(ch):
    """Reconciliation compares rejected_rows with the source, so a TTL would break it after the expiry."""
    assert "TTL" not in ch.command("SHOW CREATE TABLE taxi.rejected_rows")


def test_integration_runs_are_recorded_for_reconcile(ch):
    """The session fixture marks this database as touched by tests (reconcile then reports NOT CLEAN)."""
    assert ch.command("SELECT count() FROM taxi.test_runs WHERE suite = 'tests/integration'") >= 1
