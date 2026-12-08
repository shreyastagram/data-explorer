"""Live pipeline stats for the UI header: trips, stream rate, rejects, queue depths."""
import asyncio

from ..clients.clickhouse import admin_client
from ..clients.sqs import queue_depths
from ..utils.serialization import jsonable

_STATS_SQL = """
    SELECT
        (SELECT count() FROM trips) AS total_trips,
        (SELECT max(pickup_at) FROM trips_raw) AS latest_pickup,
        (SELECT count() FROM trips_raw WHERE source = 'stream') AS streamed_rows,
        (SELECT count() FROM trips_raw WHERE source = 'stream' AND ingested_at >= now() - 60) AS rows_last_minute,
        (SELECT count() FROM rejected_rows FINAL) AS rejected_rows"""


def db_stats() -> dict:
    r = admin_client().query(_STATS_SQL)
    return {k: jsonable(v) for k, v in zip(r.column_names, r.result_rows[0], strict=True)}


async def live_stats() -> dict:
    db, queues = await asyncio.gather(asyncio.to_thread(db_stats), asyncio.to_thread(queue_depths))
    return {**db, **queues}
