# Lab 01 Verification & Notes

## First-Run Official Data Counts (January 2024)

| Metric | Observed Result |
| --- | --- |
| Taxi zones loaded (`raw.taxi_zones`) | 265 |
| Trip source rows read (`yellow_tripdata_2024-01.parquet`) | 2,964,624 |
| Trip rows accepted & inserted (CLI) | 2,964,568 |
| Trip rows verified in PostgreSQL (`raw.yellow_taxi_trips`) | 2,964,568 |
| Invalid timestamp or negative distance rows in DB | 0 |
| Meter fare sum (`SUM(fare_amount)`) | USD 53,880,405.30 |
| First pickup / Last pickup | `2002-12-31 22:59:39` / `2024-02-01 00:01:15` |
| Elapsed time | 204.44s |

## Fixture & Test Verification

- **Unit & Acceptance tests (`pytest`):** 14 passed
- **Integration tests (`tests/integration` on `nibm_l02_fixture`):** 5 passed (including COPY rollback leaving the prior row count intact, idempotent zone reloads, and trip append behavior)
- **Fixture repeat-run (`tiny_fixture.parquet`, 5 source rows -> 2 accepted):**
  - After Run 1: `2` rows
  - After Run 2 (same file): `4` rows

## Short Explanations

### Why does a legitimate negative fare survive?
Negative fares in NYC TLC trip records represent real financial adjustments such as refunds, disputed-trip reversals, voided charges, or billing corrections. Dropping them during raw ingestion would overstate gross revenue and break financial reconciliation totals (such as the expected meter fare sum). Keeping them in the `raw` layer preserves the true financial ledger so downstream analytics models (e.g., dbt) can decide how to report or separate adjustments.

### Why does a raw trip rerun append?
NYC TLC data does not provide a reliable natural primary key for individual trips—multiple legitimate trips can share identical timestamps, locations, and fare amounts. Because `raw.yellow_taxi_trips` uses a PostgreSQL-generated surrogate key (`trip_id`) and loads via `COPY` without a natural uniqueness constraint, running the pipeline again on the same file inserts a new copy of those rows rather than updating existing ones. For this reason, repeated load tests and rollback experiments are isolated in a separate disposable fixture database (`nibm_l02_fixture`).
