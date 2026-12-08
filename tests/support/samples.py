"""A valid stream row; tests derive bad rows from it with {**GOOD, ...}."""

GOOD = {
    "vendor_id": 2, "pickup_at": "2026-01-26T10:00:00", "dropoff_at": "2026-01-26T10:20:00", "passenger_count": None,
    "trip_distance": 3.1, "ratecode_id": 1, "store_and_fwd_flag": "N", "pu_location_id": 132, "do_location_id": 236,
    "payment_type": 1, "fare_amount": 20.0, "extra": 0, "mta_tax": 0.5, "tip_amount": 4, "tolls_amount": 0,
    "improvement_surcharge": 1, "total_amount": 27.5, "congestion_surcharge": 2.5, "airport_fee": None,
    "cbd_congestion_fee": 0.75,
}
