import polars as pl

TRIP_COLUMNS: tuple[str, ...] = (
    "vendor_id",
    "pickup_datetime",
    "dropoff_datetime",
    "passenger_count",
    "trip_distance",
    "pickup_location_id",
    "dropoff_location_id",
    "payment_type",
    "fare_amount",
    "tip_amount",
    "total_amount",
)


def _parse_local_timestamp(col_name: str, dtype: pl.DataType, alias: str) -> pl.Expr:
    """Parse or normalize a timestamp column as local wall-clock time without timezone."""
    if isinstance(dtype, pl.Datetime):
        expr = pl.col(col_name)
        if dtype.time_zone is not None:
            expr = expr.dt.replace_time_zone(None)
        return expr.cast(pl.Datetime("us")).alias(alias)

    if dtype == pl.Null:
        return pl.col(col_name).cast(pl.Datetime("us")).alias(alias)

    return pl.col(col_name).cast(pl.String).str.to_datetime(strict=False).cast(pl.Datetime("us")).alias(alias)


def _to_cents(col_name: str, dtype: pl.DataType, alias: str) -> pl.Expr:
    """Round monetary amounts to USD cents precision matching PostgreSQL numeric(14, 2)."""
    if isinstance(dtype, pl.Decimal):
        return pl.col(col_name).round(2).cast(pl.Decimal(14, 2)).alias(alias)

    return pl.col(col_name).cast(pl.Float64).round(2).cast(pl.Decimal(14, 2)).alias(alias)


def clean_trips(source: pl.DataFrame) -> pl.DataFrame:
    """Apply the Lecture 02 cleaning policy and return SQL-aligned columns."""
    schema = source.schema

    normalized = source.select(
        pl.col("VendorID").cast(pl.Int32).alias("vendor_id"),
        _parse_local_timestamp("tpep_pickup_datetime", schema["tpep_pickup_datetime"], "pickup_datetime"),
        _parse_local_timestamp("tpep_dropoff_datetime", schema["tpep_dropoff_datetime"], "dropoff_datetime"),
        pl.col("passenger_count").cast(pl.Int32).alias("passenger_count"),
        pl.col("trip_distance").cast(pl.Float64).alias("trip_distance"),
        pl.col("PULocationID").cast(pl.Int32).alias("pickup_location_id"),
        pl.col("DOLocationID").cast(pl.Int32).alias("dropoff_location_id"),
        pl.col("payment_type").cast(pl.Int32).alias("payment_type"),
        _to_cents("fare_amount", schema["fare_amount"], "fare_amount"),
        _to_cents("tip_amount", schema["tip_amount"], "tip_amount"),
        _to_cents("total_amount", schema["total_amount"], "total_amount"),
    )

    # Reject rows with missing/unusable timestamps, reversed timestamps, or negative distance.
    # Retain zero distance, nulls in nullable columns, unknown zone IDs, and negative fare adjustments.
    cleaned = normalized.filter(
        pl.col("pickup_datetime").is_not_null()
        & pl.col("dropoff_datetime").is_not_null()
        & (pl.col("dropoff_datetime") >= pl.col("pickup_datetime"))
        & (
            pl.col("trip_distance").is_null()
            | ((pl.col("trip_distance") >= 0) & pl.col("trip_distance").is_finite())
        )
    )

    return cleaned.select(TRIP_COLUMNS)