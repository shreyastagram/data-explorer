trips rows: 3,684,736

| query | variant | median ms | rows read | MB read | peak mem MB |
|---|---|---|---|---|---|
| avg_distance_fare_by_hour | before: trips (FINAL view) | 46 | 4,060,067 | 121.8 | 112.6 |
| avg_distance_fare_by_hour | after: trips_hourly rollup | 8 | 123,591 | 3.5 | 5.5 |
| top_pickup_zones_by_revenue | before: trips (FINAL view) | 41 | 4,060,332 | 93.4 | 96.0 |
| top_pickup_zones_by_revenue | after: trips_hourly rollup | 6 | 123,856 | 2.2 | 8.4 |
| day_over_day_trips | before: trips (FINAL view) | 37 | 4,060,067 | 56.8 | 48.1 |
| day_over_day_trips | after: trips_hourly rollup | 7 | 123,591 | 1.5 | 6.2 |
