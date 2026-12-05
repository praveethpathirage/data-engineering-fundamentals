from datetime import datetime
from decimal import Decimal

import polars as pl
import psycopg
import pytest

from extract import ZoneRow
from load import load_trips, load_zones


def _sample_cleaned_trips() -> pl.DataFrame:
    """Create a small cleaned DataFrame aligned with raw.yellow_taxi_trips."""
    return pl.DataFrame(
        {
            "vendor_id": pl.Series([1, 2], dtype=pl.Int32),
            "pickup_datetime": pl.Series(
                [datetime(2024, 1, 2, 12, 0), datetime(2024, 1, 2, 12, 30)],
                dtype=pl.Datetime("us"),
            ),
            "dropoff_datetime": pl.Series(
                [datetime(2024, 1, 2, 12, 15), datetime(2024, 1, 2, 12, 45)],
                dtype=pl.Datetime("us"),
            ),
            "passenger_count": pl.Series([None, 1], dtype=pl.Int32),
            "trip_distance": pl.Series([0.0, None], dtype=pl.Float64),
            "pickup_location_id": pl.Series([999, 1], dtype=pl.Int32),
            "dropoff_location_id": pl.Series([1, 2], dtype=pl.Int32),
            "payment_type": pl.Series([1, 2], dtype=pl.Int32),
            "fare_amount": pl.Series([Decimal("-1.23"), Decimal("12.50")], dtype=pl.Decimal(14, 2)),
            "tip_amount": pl.Series([None, Decimal("2.00")], dtype=pl.Decimal(14, 2)),
            "total_amount": pl.Series([Decimal("-1.23"), Decimal("14.50")], dtype=pl.Decimal(14, 2)),
        }
    )


def test_copy_rollback_leaves_prior_count_intact():
    trips = _sample_cleaned_trips()

    with psycopg.connect(connect_timeout=5, autocommit=True) as conn:
        prior_count = conn.execute("SELECT count(*) FROM raw.yellow_taxi_trips").fetchone()[0]

        with pytest.raises(RuntimeError, match="force rollback after COPY"):
            with conn.transaction():
                inserted = load_trips(conn, trips)
                assert inserted == 2
                raise RuntimeError("force rollback after COPY")

        after_count = conn.execute("SELECT count(*) FROM raw.yellow_taxi_trips").fetchone()[0]
        assert after_count == prior_count


def test_copy_constraint_error_rolls_back_cleanly():
    bad_trips = _sample_cleaned_trips().with_columns(
        pl.Series("pickup_datetime", [datetime(2024, 1, 2, 12, 0), None], dtype=pl.Datetime("us"))
    )

    with psycopg.connect(connect_timeout=5, autocommit=True) as conn:
        prior_count = conn.execute("SELECT count(*) FROM raw.yellow_taxi_trips").fetchone()[0]

        with pytest.raises(psycopg.errors.NotNullViolation):
            with conn.transaction():
                load_trips(conn, bad_trips)

        after_count = conn.execute("SELECT count(*) FROM raw.yellow_taxi_trips").fetchone()[0]
        assert after_count == prior_count


def test_repeated_zone_loads_are_idempotent():
    initial_zones = [
        ZoneRow(location_id=9001, borough="Manhattan", zone="Test Zone A", service_zone="Yellow Zone"),
        ZoneRow(location_id=9002, borough="Queens", zone="Test Zone B", service_zone=None),
    ]
    updated_zones = [
        ZoneRow(location_id=9001, borough="Manhattan", zone="Test Zone A Updated", service_zone="Yellow Zone"),
        ZoneRow(location_id=9002, borough="Queens", zone="Test Zone B", service_zone="Boro Zone"),
        ZoneRow(location_id=9003, borough="Bronx", zone="Test Zone C", service_zone="Boro Zone"),
    ]

    with psycopg.connect(connect_timeout=5, autocommit=True) as conn:
        with conn.transaction(force_rollback=True):
            assert load_zones(conn, initial_zones) == 2
            assert load_zones(conn, updated_zones) == 3

            rows = conn.execute(
                """
                SELECT location_id, borough, zone, service_zone
                FROM raw.taxi_zones
                WHERE location_id IN (9001, 9002, 9003)
                ORDER BY location_id
                """
            ).fetchall()

            assert rows == [
                (9001, "Manhattan", "Test Zone A Updated", "Yellow Zone"),
                (9002, "Queens", "Test Zone B", "Boro Zone"),
                (9003, "Bronx", "Test Zone C", "Boro Zone"),
            ]


def test_trip_load_appends_on_repeated_runs():
    trips = _sample_cleaned_trips()

    with psycopg.connect(connect_timeout=5, autocommit=True) as conn:
        with conn.transaction(force_rollback=True):
            prior_count = conn.execute("SELECT count(*) FROM raw.yellow_taxi_trips").fetchone()[0]

            first_inserted = load_trips(conn, trips)
            mid_count = conn.execute("SELECT count(*) FROM raw.yellow_taxi_trips").fetchone()[0]

            second_inserted = load_trips(conn, trips)
            final_count = conn.execute("SELECT count(*) FROM raw.yellow_taxi_trips").fetchone()[0]

            assert first_inserted == 2
            assert mid_count == prior_count + 2
            assert second_inserted == 2
            assert final_count == prior_count + 4