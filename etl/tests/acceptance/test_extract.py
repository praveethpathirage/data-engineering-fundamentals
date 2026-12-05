import io
from datetime import datetime
from pathlib import Path

import polars as pl
import pytest

import extract
from extract import ZoneRow, extract_trips, extract_zones


def _sample_parquet_bytes() -> bytes:
    """Serialize a tiny valid trips Parquet payload into memory for download tests."""
    frame = pl.DataFrame(
        {
            "VendorID": [1],
            "tpep_pickup_datetime": [datetime(2024, 1, 1, 10, 0)],
            "tpep_dropoff_datetime": [datetime(2024, 1, 1, 10, 15)],
            "passenger_count": [1],
            "trip_distance": [2.5],
            "PULocationID": [132],
            "DOLocationID": [138],
            "payment_type": [1],
            "fare_amount": [12.50],
            "tip_amount": [2.00],
            "total_amount": [14.50],
        }
    )
    buffer = io.BytesIO()
    frame.write_parquet(buffer)
    return buffer.getvalue()


def test_extract_trips_reads_existing_local_parquet(tmp_path: Path):
    parquet_path = tmp_path / "fixture.parquet"
    parquet_path.write_bytes(_sample_parquet_bytes())

    frame = extract_trips(parquet_path, month="2024-01", download=False)

    assert frame.height == 1
    assert frame["PULocationID"].to_list() == [132]


def test_extract_trips_raises_for_missing_explicit_source(tmp_path: Path):
    missing = tmp_path / "does_not_exist.parquet"

    with pytest.raises(FileNotFoundError):
        extract_trips(missing, month="2024-01", download=False)


def test_extract_trips_downloads_atomically_when_missing(monkeypatch, tmp_path: Path):
    payload = _sample_parquet_bytes()
    target = tmp_path / "cache" / "yellow_tripdata_2024-01.parquet"

    class FakeResponse(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

    monkeypatch.setattr(extract.urllib.request, "urlopen", lambda url, timeout: FakeResponse(payload))

    frame = extract_trips(target, month="2024-01", download=True)

    assert target.exists()
    assert frame.height == 1
    assert list(target.parent.glob("*.tmp")) == []


def test_failed_download_leaves_no_partial_file(monkeypatch, tmp_path: Path):
    target = tmp_path / "cache" / "yellow_tripdata_2024-01.parquet"

    class BrokenResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self, size: int = -1):
            raise OSError("simulated network drop")

    monkeypatch.setattr(extract.urllib.request, "urlopen", lambda url, timeout: BrokenResponse())

    with pytest.raises(OSError, match="simulated network drop"):
        extract_trips(target, month="2024-01", download=True)

    assert not target.exists()
    assert list(target.parent.glob("*.tmp")) == []


def test_extract_zones_parses_typed_rows_and_empty_service_zone(tmp_path: Path):
    csv_path = tmp_path / "taxi_zone_lookup.csv"
    csv_path.write_text(
        "LocationID,Borough,Zone,service_zone\n"
        "1,EWR,Newark Airport,EWR\n"
        "264,Unknown,NV,\n",
        encoding="utf-8",
    )

    zones = extract_zones(csv_path, download=False)

    assert zones == [
        ZoneRow(location_id=1, borough="EWR", zone="Newark Airport", service_zone="EWR"),
        ZoneRow(location_id=264, borough="Unknown", zone="NV", service_zone=None),
    ]


def test_extract_zones_raises_for_missing_explicit_source(tmp_path: Path):
    missing = tmp_path / "missing_zones.csv"

    with pytest.raises(FileNotFoundError):
        extract_zones(missing, download=False)