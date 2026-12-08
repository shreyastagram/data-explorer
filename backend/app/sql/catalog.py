"""Tables/columns exposed to the LLM. Single source for the prompt and the guardrail allowlist.
Must mirror the ClickHouse grants for the read-only user (infra/clickhouse/init/03_users.sh)."""

# Revenue = money actually charged: total_amount, excluding payment_type 3 (No charge) and 4 (Dispute).
# Their reversal rows (negative amounts) are rejected at ingestion, so keeping the originals would overstate
# revenue. Effect on January 2026: 42,507 trips and $1,163,199.69 excluded (-1.06%); top-10 zone ranking unchanged.
# Used by the canonical query (queries.py), the rollup (infra/clickhouse/init/02_rollup.sql) and the LLM prompt.
REVENUE_SQL = "sumIf(total_amount, payment_type NOT IN (3, 4))"

# Dataset caveats (found in the data audit). Every note goes into the SQL prompt; the summary prompt only gets
# the notes whose trigger words appear in the executed SQL, so a small model doesn't attach unrelated caveats.
NOTES_WITH_TRIGGERS: list[tuple[str, tuple[str, ...]]] = [
    (f"Revenue = {REVENUE_SQL} (excludes No charge and Dispute trips). Negative amounts (refunds, reversals) "
     "were removed at ingestion. Cash tips are not recorded.", ("payment_type not in (3, 4)", "total_amount")),
    ("payment_type 0 (Flex fare, ~30% of trips) has NULL passenger_count, ratecode_id, store_and_fwd_flag, "
     "congestion_surcharge and airport_fee. Treat NULL as unknown, never as 0; say how many rows were unknown.",
     ("passenger_count", "ratecode_id", "store_and_fwd_flag", "congestion_surcharge", "airport_fee")),
    ("Zones 264 (Unknown) and 265 (Outside of NYC) are not real NYC zones. Zone names repeat (Corona = 56 and 57): "
     "group by location_id, then join the name.", ("zones", "location_id")),
    ("Trips with 0 distance (~3%), 0 duration or 0 fare are kept (flat fares, cancellations); averages include them "
     "unless the question asks otherwise.", ("avg", "trip_distance", "datediff")),
    ("Pickups from 2026-01-25 on arrive through a live stream: the latest days can be incomplete while it runs.",
     ("pickup_at", "dropoff_at")),
    ("2026-01-25 and 2026-01-26 have far fewer trips than other days in the source data itself; this is not a "
     "loading error. Do not guess a cause (no weather or event data).", ("todate", "2026-01-2", "todayofweek")),
]
DATA_NOTES: list[str] = [note for note, _ in NOTES_WITH_TRIGGERS]


def notes_for(sql: str) -> list[str]:
    """The caveats relevant to one executed query (case-insensitive trigger match)."""
    s = sql.lower()
    return [note for note, triggers in NOTES_WITH_TRIGGERS if any(t in s for t in triggers)]

CATALOG: dict[str, dict] = {
    "trips": {
        "description": "One row per NYC yellow-taxi trip, January 2026 (2026-01-01..2026-01-31). New rows stream in live. "
                       "Deduplicated view.",
        "columns": {
            "pickup_at": "DateTime, pickup time (NYC local)",
            "dropoff_at": "DateTime, drop-off time (NYC local)",
            "vendor_id": "UInt8, 1=Creative Mobile Technologies, 2=Curb Mobility, 6=Myle Technologies, 7=Helix",
            "passenger_count": "Nullable(UInt8)",
            "trip_distance": "Float64, miles",
            "ratecode_id": "Nullable(UInt8), 1=Standard, 2=JFK, 3=Newark, 4=Nassau/Westchester, 5=Negotiated, 6=Group ride, 99=Unknown",
            "store_and_fwd_flag": "Nullable(String), Y=trip stored in vehicle before sending",
            "pu_location_id": "UInt16, pickup zone, joins zones.location_id",
            "do_location_id": "UInt16, drop-off zone, joins zones.location_id",
            "payment_type": "UInt8, 0=Flex fare, 1=Credit card, 2=Cash, 3=No charge, 4=Dispute, 5=Unknown, 6=Voided",
            "fare_amount": "Float64, USD, metered fare",
            "extra": "Float64, USD, rush hour/overnight surcharges",
            "mta_tax": "Float64, USD",
            "tip_amount": "Float64, USD, credit card tips only (cash tips not recorded)",
            "tolls_amount": "Float64, USD",
            "improvement_surcharge": "Float64, USD",
            "total_amount": "Float64, USD, total charged to passenger (excludes cash tips); revenue: see NOTES",
            "congestion_surcharge": "Nullable(Float64), USD",
            "airport_fee": "Nullable(Float64), USD",
            "cbd_congestion_fee": "Nullable(Float64), USD, Manhattan congestion relief zone fee",
        },
    },
    "zones": {
        "description": "Taxi zone lookup (265 zones).",
        "columns": {
            "location_id": "UInt16",
            "borough": "String, e.g. Manhattan, Brooklyn, Queens, Bronx, Staten Island, EWR",
            "zone": "String, zone name e.g. 'JFK Airport', 'Midtown Center'",
            "service_zone": "String, Yellow Zone / Boro Zone / Airports / EWR",
        },
    },
}

ALLOWED_TABLES = set(CATALOG)
ALLOWED_COLUMNS = {c for t in CATALOG.values() for c in t["columns"]}


def schema_prompt() -> str:
    lines = []
    for name, t in CATALOG.items():
        lines.append(f"TABLE {name} -- {t['description']}")
        lines += [f"  {col}: {desc}" for col, desc in t["columns"].items()]
    lines.append("NOTES:")
    lines += [f"- {n}" for n in DATA_NOTES]
    return "\n".join(lines)


def _code_map(desc: str) -> dict[int, str]:
    """'UInt8, 1=Credit card, 2=Cash' -> {1: 'Credit card', 2: 'Cash'}"""
    pairs = (part.split("=", 1) for part in desc.split(", ") if "=" in part)
    return {int(k): v for k, v in pairs if k.strip().isdigit()}


CODE_LABELS: dict[str, dict[int, str]] = {
    col: _code_map(CATALOG["trips"]["columns"][col]) for col in ("payment_type", "ratecode_id", "vendor_id")
}


def label_codes(columns: list[str], rows: list[list]) -> list[list]:
    """Replace raw codes with labels when a result column is a coded column (model often forgets to)."""
    idx = {i: CODE_LABELS[c] for i, c in enumerate(columns) if c in CODE_LABELS}
    if not idx:
        return rows
    return [[idx[i].get(v, v) if i in idx and isinstance(v, int) else v for i, v in enumerate(r)] for r in rows]
