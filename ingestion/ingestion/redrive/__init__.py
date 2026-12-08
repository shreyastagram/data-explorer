"""Stage 4 (operator tool) — redrive: move DLQ messages back to the main queue once the root cause is fixed.

Run: `docker compose run --rm --no-deps --entrypoint python producer -m ingestion.redrive`
"""
