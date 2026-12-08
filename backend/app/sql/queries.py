"""The three required analytical queries (over the deduplicated `trips` view).

- Hours and days use pickup time, NYC local (stored as naive NYC wall-clock).
- Revenue = sum of total_amount (fare + surcharges + taxes + tolls + card tips) over trips that were charged:
  payment_type 3 (No charge) and 4 (Dispute) are excluded (REVENUE_SQL in catalog.py). Negative-amount rows
  (refunds, dispute reversals) are rejected at ingestion. `trips` still counts every pickup in the zone.
- Zones are grouped by location_id, then named: some zone names repeat (e.g. Corona = 56 and 57).
- Day-over-day: missing days are filled with 0 trips (change vs 0 → NULL %); `partial` marks a day whose
  last pickup is before 23:00 (e.g. the day the stream is currently replaying).
"""
from .catalog import REVENUE_SQL

QUERIES: dict[str, str] = {
    "avg_distance_fare_by_hour": """
SELECT toHour(pickup_at) AS hour,
       round(avg(trip_distance), 2) AS avg_distance_mi,
       round(avg(fare_amount), 2)   AS avg_fare_usd,
       count()                      AS trips
FROM trips
GROUP BY hour
ORDER BY hour""",
    "top_pickup_zones_by_revenue": f"""
SELECT r.pu_location_id AS location_id, z.zone AS zone, z.borough AS borough,
       round(r.revenue, 2) AS revenue_usd, r.n AS trips
FROM (
    SELECT pu_location_id, {REVENUE_SQL} AS revenue, count() AS n
    FROM trips GROUP BY pu_location_id ORDER BY revenue DESC LIMIT 10
) AS r
LEFT JOIN zones AS z ON r.pu_location_id = z.location_id
ORDER BY revenue_usd DESC""",
    "day_over_day_trips": """
SELECT day, trips,
       trips - prev AS change,
       round(100 * (trips - prev) / nullIf(prev, 0), 2) AS pct_change,
       partial
FROM (
    SELECT day, trips, partial,
           lagInFrame(toNullable(trips)) OVER (ORDER BY day ROWS BETWEEN 1 PRECEDING AND CURRENT ROW) AS prev
    FROM (
        SELECT toDate(pickup_at) AS day, count() AS trips, toHour(max(pickup_at)) < 23 AS partial
        FROM trips GROUP BY day ORDER BY day WITH FILL
    )
)
ORDER BY day""",
}

# Same answers from the trips_hourly rollup (infra/clickhouse/init/02_rollup.sql); up to ~30 s stale.
OPTIMIZED: dict[str, str] = {
    "avg_distance_fare_by_hour": """
SELECT hour_of_day AS hour,
       round(d / n, 2) AS avg_distance_mi,
       round(f / n, 2) AS avg_fare_usd,
       n               AS trips
FROM (
    SELECT toHour(hour) AS hour_of_day, sum(sum_distance) AS d, sum(sum_fare) AS f, sum(trips) AS n
    FROM trips_hourly GROUP BY hour_of_day
)
ORDER BY hour""",
    "top_pickup_zones_by_revenue": """
SELECT r.pu_location_id AS location_id, z.zone AS zone, z.borough AS borough,
       round(r.revenue, 2) AS revenue_usd, r.n AS trips
FROM (
    SELECT pu_location_id, sum(sum_revenue) AS revenue, sum(trips) AS n
    FROM trips_hourly GROUP BY pu_location_id ORDER BY revenue DESC LIMIT 10
) AS r
LEFT JOIN zones AS z ON r.pu_location_id = z.location_id
ORDER BY revenue_usd DESC""",
    "day_over_day_trips": """
SELECT day, trips,
       trips - prev AS change,
       round(100 * (trips - prev) / nullIf(prev, 0), 2) AS pct_change,
       partial
FROM (
    SELECT day, n AS trips, partial,
           lagInFrame(toNullable(n)) OVER (ORDER BY day ROWS BETWEEN 1 PRECEDING AND CURRENT ROW) AS prev
    FROM (
        SELECT toDate(hour) AS day, sum(trips) AS n, toHour(max(hour)) < 23 AS partial
        FROM trips_hourly GROUP BY day ORDER BY day WITH FILL
    )
)
ORDER BY day""",
}
