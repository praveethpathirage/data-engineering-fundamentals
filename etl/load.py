import io
from collections.abc import Sequence

import polars as pl
from psycopg import Connection

from transform import TRIP_COLUMNS

COPY_CHUNK_ROWS = 100_000

COPY_TRIPS_SQL = (
    "COPY raw.yellow_taxi_trips ("
    "vendor_id, pickup_datetime, dropoff_datetime, passenger_count, "
    "trip_distance, pickup_location_id, dropoff_location_id, payment_type, "
    "fare_amount, tip_amount, total_amount"
    ") FROM STDIN WITH (FORMAT csv, NULL '')"
)

UPSERT_ZONES_SQL = """
INSERT INTO raw.taxi_zones (location_id, borough, zone, service_zone)
VALUES (%s, %s, %s, %s)
ON CONFLICT (location_id) DO UPDATE
SET borough = EXCLUDED.borough,
    zone = EXCLUDED.zone,
    service_zone = EXCLUDED.service_zone
"""


def load_trips(conn: Connection, trips: pl.DataFrame) -> int:
    """Append accepted trips via PostgreSQL COPY and return the number written."""
    if trips.is_empty():
        return 0

    ordered = trips.select(TRIP_COLUMNS)
    with conn.cursor() as cur:
        with cur.copy(COPY_TRIPS_SQL) as copy:
            for chunk in ordered.iter_slices(n_rows=COPY_CHUNK_ROWS):
                buffer = io.BytesIO()
                chunk.write_csv(buffer, include_header=False, null_value="")
                copy.write(buffer.getvalue())
        return cur.rowcount if cur.rowcount >= 0 else ordered.height


def load_zones(conn: Connection, zones: Sequence[tuple[int, str, str, str | None]]) -> int:
    """Upsert taxi zone lookup rows so existing location_id keys can be safely reloaded."""
    if not zones:
        return 0

    with conn.cursor() as cur:
        cur.executemany(UPSERT_ZONES_SQL, zones)
    return len(zones)