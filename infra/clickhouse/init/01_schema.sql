CREATE DATABASE IF NOT EXISTS taxi;

-- Physical table. Duplicate trips collapse on merge (ReplacingMergeTree); readers use the `trips` view (FINAL).
CREATE TABLE IF NOT EXISTS taxi.trips_raw
(
    vendor_id              UInt8,
    pickup_at              DateTime,
    dropoff_at             DateTime,
    passenger_count        Nullable(UInt8),
    trip_distance          Float64,
    ratecode_id            Nullable(UInt8),
    store_and_fwd_flag     LowCardinality(Nullable(String)),
    pu_location_id         UInt16,
    do_location_id         UInt16,
    payment_type           UInt8,
    fare_amount            Float64,
    extra                  Float64,
    mta_tax                Float64,
    tip_amount             Float64,
    tolls_amount           Float64,
    improvement_surcharge  Float64,
    total_amount           Float64,
    congestion_surcharge   Nullable(Float64),
    airport_fee            Nullable(Float64),
    cbd_congestion_fee     Nullable(Float64),
    -- Derived idempotency key: the source has no trip id, so hash every source column.
    trip_id UInt64 MATERIALIZED cityHash64(
        vendor_id, pickup_at, dropoff_at, ifNull(passenger_count, 255), trip_distance, ifNull(ratecode_id, 255),
        ifNull(store_and_fwd_flag, ''), pu_location_id, do_location_id, payment_type, fare_amount, extra, mta_tax,
        tip_amount, tolls_amount, improvement_surcharge, total_amount, ifNull(congestion_surcharge, -1),
        ifNull(airport_fee, -1), ifNull(cbd_congestion_fee, -1)),
    source       LowCardinality(String) DEFAULT 'stream',
    ingested_at  DateTime DEFAULT now()
)
ENGINE = ReplacingMergeTree
PARTITION BY toYYYYMM(pickup_at)
ORDER BY (toDate(pickup_at), pu_location_id, trip_id)
SETTINGS non_replicated_deduplication_window = 1000;

CREATE TABLE IF NOT EXISTS taxi.zones
(
    location_id  UInt16,
    borough      LowCardinality(String),
    zone         String,
    service_zone LowCardinality(String)
)
ENGINE = MergeTree ORDER BY location_id;

-- Bad rows with the first failing rule. A re-sent or replayed bad row collapses to one copy
-- (same source + reason + payload); count with FINAL for unique rejected rows.
-- No TTL: this is the audit trail that ingestion.reconcile compares against the source, so it is kept
-- for as long as the trips it accounts for.
CREATE TABLE IF NOT EXISTS taxi.rejected_rows
(
    rejected_at  DateTime DEFAULT now(),
    source       LowCardinality(String),
    reason       LowCardinality(String),
    payload      String,
    payload_hash UInt64 MATERIALIZED cityHash64(payload)
)
ENGINE = ReplacingMergeTree
ORDER BY (source, reason, payload_hash)
SETTINGS non_replicated_deduplication_window = 1000;

-- One row per successfully processed SQS message (insert token = MessageId, so a redelivery
-- is not counted twice). rows_in = inserted + rejected. Used by ingestion.reconcile.
CREATE TABLE IF NOT EXISTS taxi.ingest_log
(
    message_id    String,
    finished_at   DateTime DEFAULT now(),
    receive_count UInt16,
    rows_in       UInt32,
    inserted      UInt32,
    rejected      UInt32
)
ENGINE = MergeTree ORDER BY (finished_at, message_id)
SETTINGS non_replicated_deduplication_window = 1000;

-- Deduplicated read surface. DEFINER security so the read-only user needs no grant on trips_raw.
CREATE VIEW IF NOT EXISTS taxi.trips
DEFINER = CURRENT_USER SQL SECURITY DEFINER
AS SELECT
    vendor_id, pickup_at, dropoff_at, passenger_count, trip_distance, ratecode_id, store_and_fwd_flag,
    pu_location_id, do_location_id, payment_type, fare_amount, extra, mta_tax, tip_amount, tolls_amount,
    improvement_surcharge, total_amount, congestion_surcharge, airport_fee, cbd_congestion_fee
FROM taxi.trips_raw FINAL;

-- Written by the integration-test suite (tests/integration/conftest.py) whenever it runs against this
-- database. Test rows are real-looking trips, so ingestion.reconcile reports any entry here as NOT CLEAN.
CREATE TABLE IF NOT EXISTS taxi.test_runs
(
    run_at DateTime DEFAULT now(),
    suite  String
)
ENGINE = MergeTree ORDER BY run_at;

-- Completion markers so the one-shot loader is skipped on later `docker compose up`.
CREATE TABLE IF NOT EXISTS taxi.load_log
(
    file        String,
    rows_loaded UInt64,
    rows_rejected UInt64,
    finished_at DateTime DEFAULT now()
)
ENGINE = MergeTree ORDER BY file;
