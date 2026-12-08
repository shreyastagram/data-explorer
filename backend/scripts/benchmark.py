"""Benchmark the canonical queries: median wall time + rows/bytes read from system.query_log.

usage (stack running): docker compose exec backend python -m scripts.benchmark [--runs 5]
"""
import argparse
import statistics
import uuid

from app.clients.clickhouse import admin_client
from app.sql.queries import OPTIMIZED, QUERIES


def measure(client, sql: str, runs: int) -> dict:
    ids = []
    for _ in range(runs + 1):  # first run warms caches and is discarded
        qid = str(uuid.uuid4())
        client.query(sql, settings={"query_id": qid, "use_query_cache": 0})
        ids.append(qid)
    client.command("SYSTEM FLUSH LOGS")
    id_list = ",".join(f"'{q}'" for q in ids[1:])
    rows = client.query(f"""
        SELECT query_duration_ms, read_rows, read_bytes, memory_usage FROM system.query_log
        WHERE type = 'QueryFinish' AND query_id IN ({id_list})""").result_rows
    return {
        "ms": statistics.median(r[0] for r in rows),
        "read_rows": int(statistics.median(r[1] for r in rows)),
        "read_mb": round(statistics.median(r[2] for r in rows) / 1e6, 1),
        "mem_mb": round(statistics.median(r[3] for r in rows) / 1e6, 1),
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--runs", type=int, default=5)
    a = p.parse_args()
    client = admin_client()
    print(f"trips rows: {client.command('SELECT count() FROM trips'):,}\n")
    print("| query | variant | median ms | rows read | MB read | peak mem MB |\n|---|---|---|---|---|---|")
    for name, sql in QUERIES.items():
        for variant, q in (("before: trips (FINAL view)", sql), ("after: trips_hourly rollup", OPTIMIZED.get(name))):
            if q:
                m = measure(client, q, a.runs)
                print(f"| {name} | {variant} | {m['ms']} | {m['read_rows']:,} | {m['read_mb']} | {m['mem_mb']} |")


if __name__ == "__main__":
    main()
