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
| 2026-12-07 | CREATE TABLE afad_events, CREATE VIEW turkey_events, event_matches | | | | 0 | DDL is free |
| 2026-12-07 | AFAD B1: totals | 997 ms | 3.50 MB | 10 MB | 0.00005 | 433,609 events, 2000-01-04 to 2026-12-07, M0.3-7.7 |
| 2026-12-07 | AFAD B2: duplicate ids | 1.002 s | 2.46 MB | 10 MB | 0.00005 | 0 rows |
| 2026-12-07 | B3: turkey_events per source | 1.364 s | 14.81 MB | 14.81 MB | 0.00007 | USGS 9,580, AFAD 428,637. First query above the 10 MB minimum |
| 2026-12-07 | B4: event_matches count | 2.186 s | 10.35 MB | 10.35 MB | 0.00005 | 5,528 matches, USGS on average 0.133 higher |
| 2026-12-07 | B5: top 10 matches | 1.828 s | 14.39 MB | 14.39 MB | 0.00007 | Pazarcık 7.8/7.7, Elbistan 7.5/7.6, Samos-İzmir 7.0/6.6 |
| 2026-12-07 | B6: difference by magnitude type | 2.559 s | 10.42 MB | 10.42 MB | 0.00005 | md/md +0.16 (2,524 pairs), mwr/mw -0.07 |
| 2026-12-07 | B7: top AFAD provinces | 843 ms | 469.80 KB | 10 MB | 0.00005 | Muğla, Balıkesir, Malatya, İzmir, Kahramanmaraş. Reads only the region column |
| 2026-12-11 | Re-create views turkey_events (date columns), event_matches | | | | 0 | DDL is free. After re-running both transforms (region and place cleanup) |
| 2026-12-11 | Re-run B1: AFAD totals | 840 ms | 3.50 MB | 10 MB | 0.00005 | Unchanged: 433,609 events, M0.3-7.7 |
| 2026-12-11 | Re-run B2: AFAD duplicate ids | 985 ms | 2.46 MB | 10 MB | 0.00005 | 0 rows |
| 2026-12-11 | Re-run B3: turkey_events per source | 1.49 s | 14.81 MB | 14.81 MB | 0.00007 | Unchanged: USGS 9,580, AFAD 428,637 |
| 2026-12-11 | Re-run B4: event_matches count | 2.481 s | 10.35 MB | 10.35 MB | 0.00005 | Unchanged: 5,528, +0.133. Same scan although the view gained event_date |
| 2026-12-11 | Re-run B5: top 10 matches | 1.663 s | 14.39 MB | 14.39 MB | 0.00007 | Unchanged |
| 2026-12-11 | Re-run B6: difference by magnitude type | 1.921 s | 10.42 MB | 10.42 MB | 0.00005 | Unchanged |
| 2026-12-11 | Check 5: top AFAD regions | 748 ms | 469.84 KB | 10 MB | 0.00005 | Unchanged order; non-province labels now in English |
| 2026-12-11 | Check 5b: top USGS regions | 758 ms | 56.49 KB | 10 MB | 0.00005 | Now provinces: Muğla 2,273, İzmir 1,409, Çanakkale 575, Antalya 434, Aegean Sea 337 |
| 2026-12-11 | Check 6: date columns, Feb 2023 M7.5+ | 657 ms | 453.58 KB | 10 MB | 0.00005 | event_hour_local 4 and 13 (UTC+3), event_month 2023-02-01 |
|      |       |          |              |           |            |       |

## Other costs

| Date | Service | What | Cost (USD) | Notes |
|------|---------|------|------------|-------|
|      | S3      | storage + requests |  | from Billing > Cost Explorer |
