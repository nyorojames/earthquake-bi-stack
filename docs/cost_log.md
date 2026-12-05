# Cost log

## How Athena cost is calculated

The Athena console does not show a cost. It shows **Data scanned**, and the
cost is calculated from that:

- Price in eu-north-1 (Stockholm): **USD 5.00 per TB scanned**
  (AWS Price List API, effective 2026-11-01).
- Minimum **10 MB billed per query**, so any query scanning less is billed as 10 MB.
- Free: DDL (CREATE TABLE etc.) and failed queries.
- When the console shows "-" for data scanned, Athena answered from Parquet
  metadata (row counts, min/max per column) without reading the data itself.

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
| 2026-12-05 | Check 3: events per year | 1.881 s | - (none shown) | 10 MB at most | <= 0.00005 | 27 rows, 2000-2026. Answered from Parquet metadata (row counts per file), no data read |
| 2026-12-05 | Check 4: top 10 of Feb 2023 (partition filter) | 393 ms | 7.29 KB | 10 MB | 0.00005 | M7.8 Pazarcik first. Reads only year=2023/month=02: 7 KB vs 151 KB for the full table |
| 2026-12-05 | Check 5a: magnitude <= 0 | 916 ms | - (none shown) | 10 MB at most | <= 0.00005 | 0 rows: placeholders fixed. Parquet min/max stats let Athena skip every file |
| 2026-12-05 | Check 5b: events without magnitude | 919 ms | 23.84 KB | 10 MB | 0.00005 | 214 = 92 blank at source (2000-2003) + 122 zero placeholders (2003-2008) |
|      |       |          |              |           |            |       |

## Other costs

| Date | Service | What | Cost (USD) | Notes |
|------|---------|------|------------|-------|
|      | S3      | storage + requests |  | from Billing > Cost Explorer |
