"""Stage 5 — reconcile: prove that source rows = stored + rejected + quarantined, nothing lost or double-counted.

Run (stack up): `docker compose run --rm --no-deps --entrypoint python producer -m ingestion.reconcile`

  expected.py  re-apply the same rules to the source file
  actual.py    read load_log, ingest_log, trips_raw FINAL, rejected_rows FINAL, both queues
  report.py    compare and render (pure)
"""
