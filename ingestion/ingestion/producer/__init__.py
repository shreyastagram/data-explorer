"""Stage 2 — producer: replay trips with pickup >= INITIAL_CUTOFF to SQS as a live stream.

Run: `docker compose run --rm producer --rate 500 [--dup-rate ... --poison-every N]`.
Injects faults on purpose (duplicate rows, whole-batch resends, corrupted copies of rows, poison messages) so the
worker's guarantees can be demonstrated. Same args + seed → same messages: the DB must not grow on replay.

  options.py  CLI flags → ReplayOptions
  stream.py   source rows of the stream slice, in pickup order
  faults.py   FaultInjector: which rows/batches get corrupted, duplicated, resent; poison bodies
  replay.py   batching (with carried duplicates), pacing, sending
"""
