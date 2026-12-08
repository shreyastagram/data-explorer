"""Stage 1 — initial load: zone lookup + trips with pickup < INITIAL_CUTOFF, straight into ClickHouse.

Run: `python -m ingestion.loader`. Idempotent: skipped when load_log has a marker; a crashed partial load
re-inserts and ReplacingMergeTree collapses the duplicates.
"""
