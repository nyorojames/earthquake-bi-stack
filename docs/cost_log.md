# Cost log

## How Athena cost is calculated

The Athena console does not show a cost. It shows **Data scanned**, and the
cost is calculated from that:

- Price in eu-north-1 (Stockholm): **USD 5.00 per TB scanned**
  (AWS Price List API, effective 2026-11-01).
- Minimum **10 MB billed per query**, so any query scanning less is billed as 10 MB.
- Free: DDL (CREATE TABLE etc.) and failed queries.

cost = max(data scanned, 10 MB) / 1,000,000 MB per TB x USD 5.00

So every query on this dataset costs at most about **USD 0.00005** (10 MB x $5/TB),
because the whole curated table is about 150 KB of Parquet.

Where to find the numbers: under the query result in the Athena console
("Run time" and "Data scanned"), or in the workgroup's Recent queries tab.

## Queries

| Date | Query | Run time | Data scanned | Billed as | Cost (USD) | Notes |
|------|-------|----------|--------------|-----------|------------|-------|
| 2026-12-05 | CREATE EXTERNAL TABLE usgs_events | | | | 0 | DDL is free |
| 2026-12-05 | Check 1: total events, date and magnitude range | 838 ms | 150.69 KB | 10 MB | 0.00005 | 9,580 events, 2000-01-01 to 2026-12-04, max M7.8 |
| 2026-12-05 | Check 2: duplicate event ids | 868 ms | 89.43 KB | 10 MB | 0.00005 | 0 rows (no duplicates). Scans less than check 1 because Parquet reads only the event_id column |
|      |       |          |              |           |            |       |

## Other costs

| Date | Service | What | Cost (USD) | Notes |
|------|---------|------|------------|-------|
|      | S3      | storage + requests |  | from Billing > Cost Explorer |
