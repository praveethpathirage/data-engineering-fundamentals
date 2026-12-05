from datetime import datetime
from decimal import Decimal

import polars as pl

from transform import TRIP_COLUMNS, clean_trips


def test_cleaning_keeps_adjustments_nulls_and_unknown_locations():
    start = datetime(2024, 1, 2, 12)
    end = datetime(2024, 1, 2, 12, 15)
    source = pl.DataFrame(
        {
            "VendorID": [1] * 5,
            "tpep_pickup_datetime": [start, start, start, None, start],
            "tpep_dropoff_datetime": [end, end, end, end, start.replace(hour=11)],
            "passenger_count": [None, 1, 1, 1, 1],
            "trip_distance": [0.0, None, -2.0, 2.0, 2.0],
            "PULocationID": [999, 1, 1, 1, 1],
            "DOLocationID": [1] * 5,
            "payment_type": [1] * 5,
            "fare_amount": [-1.23, 2.37, 8.25, 10.0, 9.0],
            "tip_amount": [None, 0.20, 1.0, 1.0, 1.0],
            "total_amount": [-1.23, 2.57, 9.25, 11.0, 10.0],
        }
    )

    trips = clean_trips(source)

    assert trips.height == 2
    assert tuple(trips.columns) == TRIP_COLUMNS
    assert trips["pickup_datetime"].to_list() == [start, start]
    assert trips["pickup_location_id"].to_list() == [999, 1]
    assert trips["passenger_count"].to_list() == [None, 1]
    assert trips["trip_distance"].to_list() == [0.0, None]
    assert trips["fare_amount"].to_list() == [Decimal("-1.23"), Decimal("2.37")]
    assert trips["tip_amount"].to_list() == [None, Decimal("0.20")]


def test_cleaning_filters_unusable_string_timestamps_and_rounds_money():
    source = pl.DataFrame(
        {
            "VendorID": [1, 2, 1],
            "tpep_pickup_datetime": ["2024-01-05 08:00:00", "not-a-timestamp", "2024-01-05 09:00:00"],
            "tpep_dropoff_datetime": ["2024-01-05 08:00:00", "2024-01-05 08:10:00", None],
            "passenger_count": [2, 1, 1],
            "trip_distance": [0.0, 1.5, 1.5],
            "PULocationID": [100, 100, 100],
            "DOLocationID": [200, 200, 200],
            "payment_type": [1, 1, 1],
            "fare_amount": [10.006, 5.0, 5.0],
            "tip_amount": [1.234, 0.0, 0.0],
            "total_amount": [11.244, 5.0, 5.0],
        }
    )

    trips = clean_trips(source)

    assert trips.height == 1
    assert trips["pickup_datetime"].to_list() == [datetime(2024, 1, 5, 8, 0)]
    assert trips["dropoff_datetime"].to_list() == [datetime(2024, 1, 5, 8, 0)]
    assert trips["fare_amount"].to_list() == [Decimal("10.01")]
    assert trips["tip_amount"].to_list() == [Decimal("1.23")]
    assert trips["total_amount"].to_list() == [Decimal("11.24")]


def test_cleaning_preserves_local_wall_clock_time_without_timezone():
    source = pl.DataFrame(
        {
            "VendorID": [1],
            "tpep_pickup_datetime": pl.Series(
                [datetime(2024, 1, 10, 14, 30)], dtype=pl.Datetime("us", "UTC")
            ),
            "tpep_dropoff_datetime": pl.Series(
                [datetime(2024, 1, 10, 14, 45)], dtype=pl.Datetime("us", "UTC")
            ),
            "passenger_count": [1],
            "trip_distance": [3.2],
            "PULocationID": [10],
            "DOLocationID": [20],
            "payment_type": [1],
            "fare_amount": [15.0],
            "tip_amount": [3.0],
            "total_amount": [18.0],
        }
    )

    trips = clean_trips(source)

    assert trips.schema["pickup_datetime"] == pl.Datetime("us")
    assert trips.schema["dropoff_datetime"] == pl.Datetime("us")
    assert trips["pickup_datetime"].to_list() == [datetime(2024, 1, 10, 14, 30)]