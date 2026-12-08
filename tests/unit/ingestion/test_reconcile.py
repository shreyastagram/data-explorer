"""Reconciliation report logic (pure) and the redrive tool."""
from datetime import datetime

from ingestion.reconcile.actual import Actual
from ingestion.reconcile.expected import Expected
from ingestion.reconcile.report import render
from ingestion.redrive.__main__ import redrive
from support.fakes import FakeQueue

# 1000 source rows: initial 700 (680 valid + 20 rejected), stream 300 (280 valid + 20 rejected by the rules).
SRC = Expected(rows=1000, initial=700, stream=300, valid=960, valid_distinct=960, stream_valid_distinct=280,
               stream_rejected=20)


def actual(**kw):
    # Finished replay: 280 stream trips (+20 duplicate rows collapsed); 25 unique stream rejects = 20 from the
    # source + 5 corrupted copies (+2 repeated rejects collapsed).
    base = dict(loaded=680, load_rejected=20, accepted={"initial": 680, "stream": 280},
                rejected={"initial": 20, "stream": 25}, messages=9, rows_in=327, inserted=300, stream_rejected=27,
                total=960, dlq=1, backlog=0)
    return Actual(**{**base, **kw})


def report(act):
    return render(SRC, act, "trips.parquet", datetime(2026, 1, 25))


def test_consistent_run_is_all_ok_and_clean():
    out = report(actual())
    assert "MISMATCH" not in out and out.count("[OK]") == 7
    assert "EVIDENCE  clean" in out
    assert "corrupted copies injected by the producer 5" in out
    assert "expected: 960 distinct valid source trips" in out and out.rstrip().endswith("[OK]")


def test_corrupted_copies_do_not_lower_the_expected_total():
    """Regression: expected = every distinct valid source trip; injected bad copies are never subtracted."""
    out = report(actual(rejected={"initial": 20, "stream": 500}, stream_rejected=502, rows_in=802))
    assert "corrupted copies injected by the producer 480" in out
    assert "expected: 960 distinct valid source trips" in out and "MISMATCH" not in out


def test_dropped_source_trips_are_never_reported_ok():
    """The old producer replaced trips with corrupted copies: 5 trips missing must not pass."""
    out = report(actual(accepted={"initial": 680, "stream": 275}, total=955))
    assert "in progress: 5 to go" in out and "expected:" not in out


def test_extra_trips_are_flagged():
    out = report(actual(accepted={"initial": 680, "stream": 283}, total=963))
    assert "vs valid stream trips in the source 280  [MISMATCH]" in out and "= 963" not in out
    assert out.rstrip().endswith("[MISMATCH]")


def test_accounting_gap_is_flagged():
    assert "[MISMATCH]" in report(actual(rows_in=328))


def test_integration_test_writes_mark_the_report_not_clean():
    out = report(actual(test_runs=2))
    assert "EVIDENCE  NOT CLEAN: 2 integration-test session(s)" in out


def test_redrive_moves_every_message():
    dlq = FakeQueue([{"Body": f"b{i}", "ReceiptHandle": f"r{i}"} for i in range(23)])
    main = FakeQueue()
    assert redrive(dlq, main) == 23
    assert main.sent == [f"b{i}" for i in range(23)] and dlq.deleted == [f"r{i}" for i in range(23)]
