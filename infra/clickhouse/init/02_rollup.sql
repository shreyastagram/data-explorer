-- Pre-aggregated hourly x pickup-zone rollup (optimization for the canonical queries).
-- Refreshable MV: recomputed from the *deduplicated* data every 30 s, so stream duplicates can't
-- inflate it (an insert-triggered MV would see duplicates before ReplacingMergeTree merges them).
-- Trade-off: up to ~30 s staleness and a full recompute per refresh (~0.1 s at 3M rows).
CREATE MATERIALIZED VIEW IF NOT EXISTS taxi.trips_hourly
REFRESH EVERY 30 SECOND
ENGINE = MergeTree ORDER BY (hour, pu_location_id)
AS SELECT
    toStartOfHour(pickup_at) AS hour,
    pu_location_id,
    count()            AS trips,
    sum(trip_distance) AS sum_distance,
    sum(fare_amount)   AS sum_fare,
    sumIf(total_amount, payment_type NOT IN (3, 4)) AS sum_revenue  -- revenue definition: backend/app/sql/queries.py
FROM taxi.trips_raw FINAL
GROUP BY hour, pu_location_id;
