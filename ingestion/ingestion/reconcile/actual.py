from __future__ import annotations

from dataclasses import dataclass

from ..adapters.clickhouse import ch_client
from ..adapters.sqs import Queue
from ..config import CONFIG


@dataclass(frozen=True)
class Actual:
    loaded: int
    load_rejected: int
    accepted: dict[str, int]  # unique trips by source (initial | stream)
    rejected: dict[str, int]  # unique rejected rows by source
    messages: int
    rows_in: int
    inserted: int
    stream_rejected: int
    total: int  # rows in the deduplicated `trips` view
    dlq: int
    backlog: int
    test_runs: int = 0  # integration-test sessions that wrote to this database (taxi.test_runs)


def actual_from_stores() -> Actual:
    ch = ch_client()
    loaded, load_rejected = ch.query("SELECT sum(rows_loaded), sum(rows_rejected) FROM load_log").result_rows[0]
    accepted = dict(ch.query("SELECT source, count() FROM trips_raw FINAL GROUP BY source").result_rows)
    rejected = dict(ch.query("SELECT source, count() FROM rejected_rows FINAL GROUP BY source").result_rows)
    messages, rows_in, inserted, stream_rejected = ch.query(
        "SELECT count(), sum(rows_in), sum(inserted), sum(rejected) FROM ingest_log").result_rows[0]
    main_q = Queue.named(CONFIG.queue.name)
    dlq = Queue.named(CONFIG.queue.dlq_name, main_q.sqs)
    return Actual(loaded=loaded, load_rejected=load_rejected, accepted=accepted, rejected=rejected,
                  messages=messages, rows_in=rows_in, inserted=inserted, stream_rejected=stream_rejected,
                  total=ch.command("SELECT count() FROM trips"), dlq=dlq.depth(), backlog=main_q.depth(),
                  test_runs=ch.command("SELECT count() FROM test_runs"))
