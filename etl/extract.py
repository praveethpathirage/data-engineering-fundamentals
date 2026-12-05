import csv
import os
import shutil
import tempfile
import urllib.request
from pathlib import Path
from typing import NamedTuple

import polars as pl

TLC_TRIP_URL = "https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_{month}.parquet"
TLC_ZONE_URL = "https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv"
DOWNLOAD_TIMEOUT_SECONDS = 60


class ZoneRow(NamedTuple):
    """Typed lookup row matching the raw.taxi_zones table columns."""

    location_id: int
    borough: str
    zone: str
    service_zone: str | None


def _download_file(url: str, destination: Path, *, timeout: int = DOWNLOAD_TIMEOUT_SECONDS) -> None:
    """Download a remote file to a temporary path and atomically publish it when complete."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=destination.parent,
        prefix=f".{destination.name}.",
        suffix=".tmp",
    )
    tmp_path = Path(tmp_name)

    try:
        with os.fdopen(fd, "wb") as tmp_file, urllib.request.urlopen(url, timeout=timeout) as response:
            shutil.copyfileobj(response, tmp_file)
        os.replace(tmp_path, destination)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise


def extract_trips(source: Path, *, month: str, download: bool) -> pl.DataFrame:
    """Read a local Parquet file, downloading the requested month if allowed."""
    if not source.exists():
        if not download:
            raise FileNotFoundError(f"Explicit trip source file not found: {source}")
        _download_file(TLC_TRIP_URL.format(month=month), source)

    return pl.read_parquet(source)


def extract_zones(source: Path, *, download: bool = True) -> list[ZoneRow]:
    """Read the taxi zone CSV into typed rows, downloading it if missing and allowed."""
    if not source.exists():
        if not download:
            raise FileNotFoundError(f"Explicit zone source file not found: {source}")
        _download_file(TLC_ZONE_URL, source)

    zones: list[ZoneRow] = []
    with source.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            raw_service_zone = (row.get("service_zone") or "").strip()
            zones.append(
                ZoneRow(
                    location_id=int(row["LocationID"]),
                    borough=(row.get("Borough") or "").strip(),
                    zone=(row.get("Zone") or "").strip(),
                    service_zone=raw_service_zone if raw_service_zone else None,
                )
            )
    return zones