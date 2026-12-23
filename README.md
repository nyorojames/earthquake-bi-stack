# Earthquakes in Türkiye: a cloud data warehouse and dashboard on AWS

[![tests](https://github.com/nyorojames/earthquake-bi-stack/actions/workflows/ci.yml/badge.svg)](https://github.com/nyorojames/earthquake-bi-stack/actions/workflows/ci.yml)

**James Nyoro** · Student number 9231118121<br>
Bulut Bilişim (Cloud Computing), final project, December 2026<br>
Project 27: Cloud Data Warehouse and Report Dashboard

An AWS pipeline that downloads earthquake catalogs from two agencies, stores
them in Amazon S3, queries them with Amazon Athena, and shows them in a
Power BI dashboard.

![Dashboard, page 1](docs/screenshots/dashboard_overview.png)

**Contents**

1. [Purpose](#1-purpose)
2. [Architecture](#2-architecture)
3. [AWS services used](#3-aws-services-used)
4. [Data sources](#4-data-sources)
5. [The ETL pipeline](#5-the-etl-pipeline)
6. [The Athena layer](#6-the-athena-layer)
7. [The dashboard](#7-the-dashboard)
8. [Results](#8-results)
9. [Cost](#9-cost)
10. [Security](#10-security)
11. [How to run it](#11-how-to-run-it)
12. [Limitations and future work](#12-limitations-and-future-work)
13. [Keeping it running](#13-keeping-it-running)
14. [AI usage declaration](#14-ai-usage-declaration)

---

## 1. Purpose

Türkiye is one of the most seismically active countries in the world. On
6 February 2023 two earthquakes of magnitude 7.8 and 7.5 struck the
Kahramanmaraş region within nine hours. Two agencies publish catalogs of the
earthquakes in the region:

- **USGS** (United States Geological Survey) runs a global catalog.
- **AFAD** (Türkiye's Disaster and Emergency Management Authority) runs the
  national catalog, with a much denser network of local stations.

The project builds a small data warehouse that answers questions such as:

- Where and how often do earthquakes happen in Türkiye, and how deep are they?
- How did the February 2023 sequence change the yearly picture?
- Which provinces have the most recorded earthquakes?
- When both agencies record the same earthquake, do they agree on its magnitude?

The project requirements were: data ingested with Python, stored in S3, queried
with Athena, and shown in a Power BI dashboard with at least five charts. The
dashboard has eight charts and five KPI cards on two pages.

## 2. Architecture

```mermaid
flowchart LR
    subgraph Sources
        USGS["USGS FDSN API<br/>CSV, month by month"]
        AFADAPI["AFAD API<br/>JSON, last ~10 days"]
        AFADWEB["AFAD website exports<br/>CSV, 2000 to now"]
    end

    subgraph Laptop["Local computer (Python)"]
        EX["extract.py"]
        EXA["extract_afad.py"]
        IMP["import_afad_export.py"]
        LOCAL[("data/raw/")]
        LOAD["load.py"]
        TR["transform.py"]
    end

    subgraph AWS["AWS, eu-north-1 (Stockholm)"]
        RAW[("S3 raw/<br/>files as downloaded")]
        CUR[("S3 curated/<br/>Parquet, year=/month=")]
        GLUE["Glue Data Catalog<br/>database quakes"]
        ATH["Athena<br/>workgroup earthquakes-wg"]
        RES[("S3 athena-results/")]
    end

    PBI["Power BI Desktop<br/>ODBC driver, Import mode"]

    USGS --> EX --> LOCAL
    AFADAPI --> EXA --> LOCAL
    AFADWEB --> IMP --> LOCAL
    LOCAL --> LOAD --> RAW
    RAW --> TR --> CUR
    CUR --- GLUE
    GLUE --> ATH
    ATH --> RES
    ATH --> PBI
```

The data moves through three layers:

| Layer | Where | Format | Rule |
|-------|-------|--------|------|
| Raw | `s3://earthquakes-bi-james/raw/` | CSV and JSON, exactly as downloaded | Never modified. Every upload goes into a new `ingest_date=YYYY-MM-DD/` folder |
| Curated | `s3://earthquakes-bi-james/curated/` | Parquet, one file per month, partitioned by `year=`/`month=` | Rebuilt from raw at any time. Re-running a month overwrites that month |
| Serving | Athena views `turkey_events`, `event_matches` | SQL views, no stored data | Power BI reads only these |

```
s3://earthquakes-bi-james/
├── raw/usgs/ingest_date=2026-12-05/events_2023-02.csv
├── raw/afad/ingest_date=2026-12-07/export_2020-01-01_2026-12-06.csv
├── raw/afad/ingest_date=2026-12-07/events_2026-12.json
├── curated/usgs_events/year=2023/month=02/part-0.parquet
├── curated/afad_events/year=2023/month=02/part-0.parquet
└── athena-results/
```

![S3 bucket](docs/screenshots/console_s3_bucket.png)
*The bucket's top level. `Unsaved/` holds the results of queries run in the
Athena console, whose query settings point at the bucket root instead of
`athena-results/` (see section 3).*

![S3 raw folder](docs/screenshots/console_s3_raw.png)
*Raw layer: the first USGS upload, 324 monthly CSV files in `raw/usgs/ingest_date=2026-12-05/`.*

![S3 curated partitions](docs/screenshots/console_s3_partitions.png)
*Curated layer: one `year=` folder per year under `curated/usgs_events/`, each holding `month=` folders.*

The Python scripts run on a local computer. That is enough for a catalog that
changes once a day. Section 12 describes how the same scripts would run inside
AWS.

## 3. AWS services used

| Service | What it does here | Why this service |
|---------|-------------------|------------------|
| **Amazon S3** | Stores raw downloads, curated Parquet and Athena results in one private bucket, `earthquakes-bi-james` | Cheap, durable object storage. Athena reads directly from it, so no database server is needed |
| **AWS Glue Data Catalog** | Holds the table definitions (database `quakes`, tables `usgs_events` and `afad_events`, two views) | Athena's metadata store. Only schemas are stored; the data stays in S3 |
| **Amazon Athena** | Runs SQL over the Parquet files in S3; serves the views Power BI reads | Serverless: no cluster to start, stop or pay for while idle. Billed only per byte scanned |
| **AWS IAM** | User `quakes-dev`, used for all work instead of the root account. Permissions: the AWS managed policies `AmazonAthenaFullAccess`, `AmazonS3FullAccess` and `AWSGlueConsoleFullAccess` | Keeps the root account out of daily use. The managed policies are broader than the project needs (section 12) |
| **AWS Budgets** | "My Zero-Spend Budget": emails an alert as soon as any spending appears | Early warning of mistakes such as an accidental huge query |

The Athena workgroup `earthquakes-wg` has two settings that control cost:
- A **1 GB per-query scan limit**. A query that would scan more is cancelled
  before it costs anything noticeable. The whole curated dataset is about 21 MB.
- **Results in `s3://earthquakes-bi-james/athena-results/`**. Power BI's
  ODBC connection writes its results there. Queries in the Athena console
  follow the console's own query settings, which point at the bucket root, so
  their results go to `Unsaved/` instead.

![Athena execution controls](docs/screenshots/console_athena_workgroup.png)
*Workgroup `earthquakes-wg`: data scanned limit 1 GB.*

**Region:** `eu-north-1` (Stockholm). All resources are in this one region.

## 4. Data sources

### USGS Earthquake Catalog

- Service: FDSN event web service, `https://earthquake.usgs.gov/fdsnws/event/1/query`.
  No API key. Public domain.
- Scope: rectangle around Türkiye (latitude 35.5–42.5, longitude 25.5–45.0),
  January 2000 to December 2026.
- Result: **9,580 earthquakes**, magnitude 2.1 to 7.8.
- Constraint: the service refuses any query that would return more than 20,000
  events. The extract therefore downloads one month at a time, and splits a
  month in half if it would still be over the limit.

### AFAD

- AFAD publishes its catalog at `https://deprem.afad.gov.tr/`. Its terms of use
  require the source to be credited wherever the data is shown, so the
  dashboard has a credit line on both pages.
- The project brief mentioned an older endpoint (`EventData/GetEventsByFilter`).
  Testing showed it now requires a logged-in browser session (HTTP 401), so it
  was not used.
- The current public API (`servisnet.afad.gov.tr/.../apiv2/event/filter`) works,
  but only returns about the last 10 days.
- The full history therefore comes from the **CSV export on AFAD's website**:
  four files covering 2000-01-04 to 2026-12-07, exported with the UTC switch on.
  `import_afad_export.py` checks each file's columns and date format before
  copying it into the raw folder unchanged.
- Result: **433,609 events**, of which **428,637** are inside the Türkiye
  rectangle. Magnitude 0.3 to 7.7.

### Why both

The two catalogs are very different, which is what makes them interesting
together. AFAD records about 45 times as many events, because its dense local
network detects small earthquakes that a global network misses. The median
magnitude is 1.7 in AFAD and 3.7 in USGS. For the larger earthquakes both
record, they can be compared directly (section 8).

## 5. The ETL pipeline

All code is in `etl/`. Configuration comes from environment variables
(`AWS_REGION`, `S3_BUCKET`, `ATHENA_WORKGROUP`, `ATHENA_DATABASE`), set in a
local `.env` file that is never committed (`.env.example` shows the names).

### Extract

| Script | Source | Output |
|--------|--------|--------|
| `extract.py` | USGS API | `data/raw/usgs/events_YYYY-MM.csv`, one file per month |
| `extract_afad.py` | AFAD API, last 14 days by default | `data/raw/afad/ingest_date=…/events_YYYY-MM.json` |
| `import_afad_export.py` | AFAD website CSV exports | `data/raw/afad/ingest_date=…/export_<first>_<last>.csv` |

Robustness features of the extract:
- **Retries with exponential backoff.** Network errors, HTTP 429 (too many
  requests) and 5xx server errors are retried up to 5 times, waiting longer
  each time. Other 4xx errors stop immediately, because repeating a bad request
  will not help.
- **Atomic writes.** Each file is written as `.part` first and renamed only
  when complete, so a crash never leaves a half-written file that looks finished.
- **Resumable.** Months already downloaded are skipped, so an interrupted run
  continues where it stopped. The current month is always downloaded again,
  because it is still growing.
- **Polite.** One second pause between requests to the free public API.

The full USGS history took one run: 324 months, 0 failures.

### Load

`load.py` uploads the local raw files to `s3://…/raw/<source>/ingest_date=<today>/`.

- It compares each file's MD5 checksum with the newest copy already in S3 and
  uploads only new or changed files. Running it twice uploads nothing the
  second time.
- Raw files are never overwritten or deleted. A changed file is uploaded into
  a new `ingest_date` folder, so every version ever downloaded is kept. That is
  what makes the curated layer re-buildable.

### Transform

`transform.py` reads raw files from S3 and writes one Parquet file per month to
`curated/`, with this schema for both sources:

| Column | Type | Notes |
|--------|------|-------|
| `event_id` | string | The agency's own id |
| `source` | string | `USGS` or `AFAD` |
| `event_time_utc` | timestamp | Always UTC |
| `latitude`, `longitude` | double | Degrees |
| `depth_km` | double | |
| `magnitude` | double | Null when unknown (see below) |
| `magnitude_type` | string | `mw`, `ml`, `md`, `mb`, … |
| `place` | string | The agency's own description, e.g. "14 km NNE of Gökçeada, Turkey" |
| `region` | string | Cleaned label for grouping: Turkish province, otherwise country or sea in English |

Partition columns `year` and `month` come from the folder names.

**Data quality problems found and how they were handled:**

| Problem | Found by | Handling |
|---------|----------|----------|
| USGS returns updated versions of the same event | Duplicate ids within a month | Keep the latest version. Athena check: 0 duplicate ids in either table |
| 122 USGS and 151 AFAD events have magnitude **0**, a placeholder for "not computed" | Athena check of the magnitude range | Set to null, so they don't pull the averages down |
| 92 early USGS events (2000–2003) have no magnitude at all | Same check | Kept, with null magnitude |
| AFAD times might be Turkish local time (UTC+3) | Project brief | Exported with the UTC switch on, then **verified**: for earthquakes in both catalogs the time difference is centred on 0 s, not 3 hours |
| `region` meant different things: USGS "Gökçeada, Turkey" (nearest town), AFAD "Çanakkale" (province), AFAD's seas and neighbouring countries in Turkish ("Ege Denizi", "Suriye") | Dashboard review | One label system for both, explained below |
| USGS writes `?` instead of ı, ğ, ş in place names ("Ku?adas?") | Dashboard review | Repaired from AFAD's spellings where exactly one name fits ("Kuşadası"): 1,366 of 1,783 rows. The rest keep USGS's text |
| AFAD's CSV puts longitude before latitude | Reading the export | Columns mapped by name, never by position |
| AFAD's CSV starts with a byte-order mark and uses Windows line endings | Reading the export | Read as `utf-8-sig` |

![Athena check showing magnitude 0](docs/screenshots/console_athena_check_magnitude_zero.png)
*USGS check 1, run before the fix: the minimum magnitude is 0.0, which led to
finding the 122 placeholder values. After the fix, check 5a returns no rows.*

**Harmonising `region`.** AFAD assigns every event to a Turkish province, and
for events at sea or abroad to the nearest province, a sea or a country. USGS
has no province. So a USGS event takes the region of the **nearest AFAD event
within 25 km**. AFAD's 430,000 events act as a detailed map of province labels.
This was checked on the 5,528 earthquakes recorded by both agencies: it gives
the same province AFAD gave in **92.7%** of cases. The other cases are near
province borders, where the two agencies placed the epicentre a few km apart.
For example, USGS places the 2023 mainshock 6 km south of AFAD's location,
which is across the border in Gaziantep. AFAD's Turkish names for seas and
countries are translated to English. Because of this lookup, the AFAD
transform runs before the USGS one.

### What happens if the ETL fails

| Failure | Effect | Recovery |
|---------|--------|----------|
| Network or API error during extract | Retried 5 times; after that the month is logged as failed, and the other months continue | Run the same command again; finished months are skipped |
| Crash in the middle of writing a file | Only a `.part` file is left behind, which is ignored | Run again |
| Upload interrupted | Files not yet uploaded are simply missing from S3 | Run `load.py` again; files already there are recognised by checksum and skipped |
| One month fails to transform (bad data) | Logged; the other months are still written; the script exits with an error code | Fix and re-run that month with `--start`/`--end` |
| Transform interrupted halfway | Some months have new files, the rest still have old ones. Each S3 write replaces a whole file at once, so no file is ever half-written | Run again: each month is overwritten, never appended, so no duplicates |

The design rule behind all of this: **raw is append-only, curated is
disposable.** Any problem in the curated layer is fixed by re-running the
transform from raw.

### Why Parquet

- **Columnar.** Athena reads only the columns a query uses. The query for the
  top AFAD provinces scanned 470 KB, because it read only the `region` column of
  a 19 MB table. Athena bills by data scanned, so this is directly cheaper.
- **Typed.** Times are timestamps and magnitudes are numbers. With CSV, every
  query would have to parse and cast text.
- **Compressed.** AFAD's raw files are 40.9 MB; the same data as Parquet is
  19.0 MB.
- **Trade-off.** USGS has only about 30 events per month, and at that size
  Parquet's fixed overhead per file (schema, statistics) outweighs compression:
  2.5 MB of Parquet against 1.6 MB of CSV. Queries still scan less, because of
  column pruning.

### Why partitioning

- **Less data scanned.** A query with `WHERE year = 2023 AND month = 2` reads
  only that one folder. USGS check 4 scanned **7.3 KB** with the filter
  instead of 151 KB.

  ![Partition pruning](docs/screenshots/console_athena_partition_pruning.png)
  *USGS check 4: the ten strongest earthquakes of February 2023, 7.29 KB scanned.
  This run was before the region cleanup, so `region` still shows USGS's own
  text, including the `?` problem ("Nurda??, Turkey" for Nurdağı).*
- **Idempotent re-runs.** A month is the unit of rewriting: the transform
  replaces exactly one file per month, so re-running never creates duplicates.
- **Partition projection.** Athena works out the folder names from rules in
  the table definition (years 2000–2030, months 01–12) instead of a list of
  partitions in the Glue catalog. New months are queryable immediately, with no
  `MSCK REPAIR TABLE` step.

## 6. The Athena layer

All SQL is in `sql/`, numbered in the order to run it.

| File | Creates |
|------|---------|
| `01_create_usgs_events.sql` | Database `quakes`; external table `usgs_events` over `curated/usgs_events/` with partition projection |
| `02_check_usgs_events.sql` | Checks: totals, duplicates, events per year, partition pruning, magnitude placeholders |
| `03_create_afad_events.sql` | External table `afad_events`, same structure |
| `04_create_turkey_events_view.sql` | View `turkey_events`: both sources (UNION ALL), filtered to the Türkiye rectangle, plus `event_date`, `event_month` and `event_hour_local` |
| `05_create_event_matches_view.sql` | View `event_matches`: the same earthquake in both catalogs |
| `06_check_afad_and_views.sql` | Checks for AFAD and the views |

"External table" means Athena stores only the definition. Dropping a table
deletes no data.

![Athena tables and views](docs/screenshots/console_athena_tables.png)
*Database `quakes` in the Athena console: the two partitioned tables and the two views.*

![Creating the external table](docs/screenshots/console_athena_create_table.png)
*Creating `usgs_events`. DDL scans no data ("Data scanned: -") and is free.*

**`turkey_events`** adds three date columns for the dashboard:
- `event_date`: the UTC date.
- `event_month`: the first day of the month.
- `event_hour_local`: the hour in Türkiye's time zone.

Computing them in SQL keeps the logic in the repository rather than inside the
Power BI file. It also helps Power BI's column store: a full timestamp is almost
unique per row (about 428,000 values), while a date has about 9,800.

**`event_matches`** pairs a USGS event with an AFAD event when they are at
most **60 seconds and 50 km** apart (`great_circle_distance`), keeping the
closest pair. A plain join on a time window would make Athena compare every USGS
event with every AFAD event, about 4 billion pairs. Requiring the same UTC date
as well turns it into an equality join that Athena can split up day by day. The
cost is that pairs on opposite sides of midnight (about 0.1%) are missed.
Result: **5,528 matched earthquakes**.

![Athena query statistics](docs/screenshots/console_athena_query_stats.png)
*Query statistics for USGS check 1: 9,580 input rows, 168 KB read, about one
second in total, of which a third is planning before any data is read.*

## 7. The dashboard

Power BI Desktop connects to Athena through the Amazon Athena ODBC driver (2.x),
with a System DSN `quakes-athena`. The DSN authenticates with the IAM profile
from `aws configure`, so no key is stored in the Power BI file. The file is
`dashboard/Earthquakes Analysis.pbix`, the measures are in
`dashboard/measures.dax`, and the full build guide is in `docs/dashboard.md`.

**Page 1: Overview** (`turkey_events`)

![Overview page](docs/screenshots/dashboard_overview.png)

| # | Visual | Shows |
|---|--------|-------|
| 1 | Azure Maps bubble map | Earthquakes M3.5+, bubble size by magnitude |
| 2 | Line chart | Events per month, 2000–2026 |
| 3 | Column chart | Magnitude distribution, bins of 0.5 |
| 4 | Scatter chart | Depth against magnitude, M3.5+, depth axis pointing down |
| 5 | Bar chart | Top 10 regions by number of events |
| 7 | 3 KPI cards | Total events, strongest event, average magnitude |
| 7 | 3 slicers | Source, magnitude range, date range |

**Page 2: USGS vs AFAD** (`event_matches`, `turkey_events`)

![USGS vs AFAD page](docs/screenshots/dashboard_comparison.png)

| # | Visual | Shows |
|---|--------|-------|
| 7 | 2 KPI cards | Matched events, average magnitude difference |
| 6 | Scatter chart | AFAD magnitude against USGS magnitude for the same earthquake, coloured by AFAD magnitude type, with trend line |
| 6 | Bar chart | Average difference (USGS minus AFAD) per pair of magnitude types |
| extra | Line chart, log scale | Events per year, one line per source |

Numbers refer to the dashboard items in the project brief; all seven are covered.

**Design decisions**

- **Import mode, not DirectQuery.** Power BI loads the data from Athena once
  per refresh, which scans about 35 MB and costs about $0.0002. After that,
  every click is instant and free. With DirectQuery, every slicer change would
  send new Athena queries, each billed at least 10 MB and taking 1–2 seconds.
- **One source at a time on page 1.** The Source slicer is single-select. Both
  agencies record many of the same earthquakes, so adding them together would
  count those twice.
- **M3.5+ on the map and the depth chart.** Azure Maps draws at most 30,000
  points and a scatter chart 10,000. At M3.5+ there are 8,584 AFAD or 5,692
  USGS events, so every point is drawn and none is silently sampled.
- **Log scale for events per year.** AFAD has about 45 times more events; on a
  normal scale the USGS line would be flat along the bottom.

## 8. Results

All numbers are for the Türkiye rectangle, January 2000 to early December 2026.

| | AFAD | USGS |
|---|---:|---:|
| Events | 428,637 | 9,580 |
| Median magnitude | 1.7 | 3.7 |
| Average magnitude | 1.88 | 3.75 |
| Magnitude 5 and above | 217 | 311 |
| Magnitude 6 and above | 16 | 29 |
| Strongest | 7.7, Kahramanmaraş, 2023-02-06 | 7.8, Gaziantep, 2023-02-06 |
| Top regions | Muğla, Balıkesir, Malatya, İzmir, Kahramanmaraş | Muğla, İzmir, Çanakkale, Antalya, Aegean Sea |

**1. The February 2023 sequence dominates the record.** AFAD recorded about
13,100 events in February 2023 alone, against about 1,400 in a typical month
of 2017–2022. 2023 holds 16% of all AFAD events since 2000. In the three
weeks after 6 February, the most active provinces were Kahramanmaraş (5,542
events), Malatya, Adıyaman and Hatay, tracing the East Anatolian Fault.

**2. Steady activity versus sequences.** Muğla, on the southwest Aegean coast,
tops the list with activity spread over the whole period: only 15% of its events
came after February 2023. Most of the other top provinces owe their place to
single sequences:
- 84% of Kahramanmaraş's events and 73% of Malatya's came after 6 February 2023.
- 75% of Balıkesir's are from the Sındırgı sequence, which began with an M6.1
  on 10 August 2025 and had a second M6.1 on 27 October 2025.

Twelve of the sixteen M6+ events recorded by AFAD were west of longitude 35°E.

**3. Earthquakes here are shallow.** 99% of AFAD events and 85% of USGS events
are 30 km deep or less. The deeper ones, down to about 190 km, are mostly under
Antalya and off the southwest coast, where the African plate sinks under
Anatolia.

**4. Detection, not geology, shapes the record over time.**
- AFAD's yearly count rises from about 8,500 in 2005 to 47,000 in 2025 (outside
  the 2023 peak). This reflects more seismic stations detecting smaller events,
  not more earthquakes.
- USGS's count falls from 718 in 2008 to 44 in 2009. This is a change in USGS's
  own catalog, most likely that it stopped including small events supplied by
  regional networks. That explanation is plausible but was not confirmed.
- By hour of day: AFAD records events below M2 about 30% more often at night
  than during the day, while M3+ events are spread evenly. Small earthquakes are
  easier to detect when traffic and industry are quiet. A spike of small events
  at 12:00 local time is most likely quarry blasts classified as earthquakes.

**5. The agencies broadly agree, with a systematic offset.** For the 5,528
earthquakes recorded by both:
- USGS's magnitude is on average **0.13 higher** than AFAD's.
- The difference depends on the magnitude scale. Moment magnitudes (Mw), which
  measure the energy released, agree best: USGS Mwr vs AFAD Mw −0.07 and Mww vs
  Mw +0.04.
- Quick local and duration magnitudes differ more: ml vs md +0.19, md vs md +0.16.
- The trend line shows that USGS's values are higher mainly for small
  earthquakes; for large ones the two converge.
- For the strongest events: Pazarcık 7.8 vs 7.7, Elbistan 7.5 vs 7.6, Samos–İzmir
  2020 7.0 vs 6.6.

## 9. Cost

### Athena

Athena in eu-north-1 costs **$5.00 per TB scanned**, with a minimum of 10 MB
billed per query (AWS Price List API, December 2026). DDL statements (CREATE
TABLE, CREATE VIEW) and failed queries are free. Every query was logged with its
run time and data scanned in `docs/cost_log.md`. Summary:

| Queries | Count | Largest scan | Cost |
|---------|------:|-------------:|-----:|
| USGS checks (step 2) | 6 | 151 KB | $0.0003 |
| AFAD and view checks (step 3) | 7 | 14.8 MB | $0.0004 |
| Re-run checks after the cleanup | 9 | 14.8 MB | $0.0005 |
| Power BI refreshes | about 5 | about 35 MB each | about $0.001 |
| **Total** | | | **about $0.002** |

Even the largest query costs less than a hundredth of a cent. The 10 MB
minimum dominates, because the curated data is small and Parquet lets Athena
skip most of it.

### S3

S3 Standard in eu-north-1 costs $0.023 per GB-month, $0.005 per 1,000 PUT/LIST
requests and $0.0004 per 1,000 GET requests (AWS Price List API, published
2026-12-10).

| Item | Size or count | Monthly / one-off cost |
|------|---------------|-----------------------:|
| Raw data (USGS 1.6 MB, AFAD 40.9 MB) | 43 MB | $0.001 per month |
| Curated Parquet (USGS 2.5 MB, AFAD 19.0 MB) | 22 MB | $0.0005 per month |
| Athena results | grows with each query; tens of MB | about $0.001 per month |
| PUT/LIST requests (uploads, transform re-runs) | about 3,000 | $0.015 once |
| GET requests | about 5,000 | $0.002 once |

### Glue Data Catalog

A handful of table definitions and no crawlers. Partition projection means no
partitions are stored. This is far inside the free allowance (first million
objects and requests per month).

### Total

| | Estimated |
|---|---:|
| Athena | $0.002 |
| S3 | $0.02 |
| Glue | $0 |
| **Total, estimated** | **under $0.05** |
| **Total, actual** | **$0.27** of free plan credits; **$0.00** charged |

The account is on the **AWS Free plan**: usage is paid from promotional
credits, and the account itself is never charged. Cost Explorer, checked on
13 December 2026, therefore reports a net cost of **$0.00** across the 7
services the account used. The usage itself cost **$0.27**, paid from the
credits, with $119.73 remaining.

The actual figure is higher than the estimate, which covers only the
pipeline's own Athena queries and S3 storage and requests at list prices. The
remainder is other usage on the account that the estimate does not model; it
was not broken down by service, since the free plan credits cover it and
nothing is charged.

![Cost Explorer](docs/screenshots/console_billing.png)
*Cost Explorer: net cost $0.00, 7 services.*

![Free plan](docs/screenshots/console_free_plan.png)
*Free plan: usage is covered by credits, $119.73 remaining.*

**At larger scale.** The same design stays cheap because cost follows data
scanned, not data stored. If the catalog were 1,000 times larger (20 GB of
Parquet), a full-table query would cost about $0.10, and the workgroup's 1 GB
limit would stop any query from scanning more than that by accident.

## 10. Security

- **Private bucket.** Block Public Access is on for the bucket, with all four
  settings. No object is public, and Power BI reads through Athena with IAM
  credentials.

  ![Block public access](docs/screenshots/console_s3_block_public.png)

- **Encryption at rest.** Every object is encrypted with S3-managed keys
  (SSE-S3), the bucket default.

  ![Default encryption](docs/screenshots/console_s3_encryption.png)

- **No root account use.** All work is done as IAM user `quakes-dev`. Its
  permissions come from three AWS managed "full access" policies. That was
  quick to set up, but `AmazonS3FullAccess` covers every bucket in the account,
  not just this one. Section 12 describes the tighter alternative.

  ![IAM user](docs/screenshots/console_iam_user.png)
- **No secrets in the repository.** Credentials live in the local AWS profile
  (`aws configure`). `.gitignore` excludes `.env`, `*.pem`, `.aws/` and local
  data. The ODBC DSN uses the IAM profile, so the Power BI file contains no keys.
- **Encryption in transit.** All AWS and API calls use HTTPS. During the project,
  one network intercepted HTTPS traffic to S3 (certificate errors). The fix was
  to use another network, not to turn off certificate checks, which would have
  exposed the credentials.
- **Cost guardrails.** The account is on the AWS Free plan, so it cannot be
  charged beyond its credits. On top of that: a zero-spend budget that emails
  as soon as any spending appears, and the workgroup's 1 GB per-query limit.

  ![Budget](docs/screenshots/console_budget.png)

## 11. How to run it

Requirements: Python 3.11+, an AWS account with the bucket, Athena workgroup and
Glue database from section 3, and AWS credentials from `aws configure`.

```bash
python -m venv .venv
```
```bash
.venv\Scripts\activate
```
(on macOS/Linux: `source .venv/bin/activate`)
```bash
python -m pip install -r requirements.txt
```
```bash
copy .env.example .env
```
`.env.example` already holds the project's resource names, so the copy needs no edits. Then:

```bash
python etl/extract.py
```
```bash
python etl/load.py
```
AFAD: export the catalog as CSV from https://deprem.afad.gov.tr/ (UTC switch on,
Türkiye filter, at most about 10 years per file), then:
```bash
python etl/import_afad_export.py $env:USERPROFILE\Downloads\data.csv $env:USERPROFILE\Downloads\data_1.csv `
    $env:USERPROFILE\Downloads\data_2.csv $env:USERPROFILE\Downloads\data_3.csv
```
```bash
python etl/extract_afad.py
```
```bash
python etl/load.py --source afad
```
Transform, AFAD first:
```bash
python etl/transform.py --source afad
```
```bash
python etl/transform.py
```
Then run `sql/01` to `sql/06` in the Athena console (workgroup `earthquakes-wg`),
and build or refresh the dashboard as described in `docs/dashboard.md`.

**Tests**

```bash
python -m pip install -r requirements-dev.txt
```
```bash
python -m pytest
```

The tests need no AWS account and no internet: S3 is replaced by
[moto](https://github.com/getmoto/moto), an in-memory fake, and the API calls
by fake responses. They check the rules the pipeline depends on: retries and
the 20,000-event split, which files are uploaded and that `raw/` is never
overwritten, the cleaning rules (duplicates, placeholders, UTC, AFAD's column
order), the region and place-name lookups, and an end-to-end run
(`load.py` → `transform.py` on fake S3) that is repeated to show that a second
run changes nothing. GitHub Actions runs them on every push
(`.github/workflows/ci.yml`).

**Repository layout**

```
etl/          extract, load and transform scripts
tests/        pytest tests (run by GitHub Actions on every push)
sql/          Athena tables, views and check queries, in run order
dashboard/    Power BI file and DAX measures
docs/         dashboard build guide, cost log, screenshots
```

## 12. Limitations and future work

- **Manual AFAD history.** AFAD's public API only returns about 10 days, so the
  history came from website exports. Running `extract_afad.py` at least every
  10 days keeps the catalog current without new exports.
- **Runs on a laptop.** For a scheduled pipeline, the same scripts could run as
  AWS Lambda functions (extract and load) triggered daily by Amazon EventBridge,
  with the transform triggered by new files in `raw/`.
- **Region lookup near borders.** About 7% of USGS events fall in a neighbouring
  province from AFAD's label for the same earthquake. A province boundary file
  (a point-in-polygon lookup) would give each agency's own epicentre its exact
  province.
- **Unrepaired place names.** 417 USGS place names keep USGS's `?` because AFAD
  never uses those names. A gazetteer such as GeoNames could fix the rest.
- **Matching at midnight.** `event_matches` misses pairs that straddle 00:00 UTC
  (about 0.1%).
- **Small files.** USGS has about 30 events per month, so one file per month is
  smaller than ideal for Parquet. Partitioning USGS by year only would be more
  efficient at this size. The current layout keeps both sources identical and
  easy to explain.
- **Broad IAM permissions.** A custom policy would limit `quakes-dev` to what
  the project uses: S3 actions on `earthquakes-bi-james` only, Athena actions on
  the `earthquakes-wg` workgroup, and Glue catalog actions on the `quakes`
  database.
- **Athena results accumulate.** Setting the console's query result location
  to `athena-results/` would keep all results in one place, and an S3
  lifecycle rule deleting them after 7 days would keep storage flat.

## 13. Keeping it running

The AWS resources are kept after the project, so the pipeline can still be
demonstrated and extended. Keeping them costs almost nothing:

- **Storage:** about 65 MB in S3 plus Athena results, about $0.002 a month.
- **Nothing runs on its own.** There are no servers, schedules or crawlers.
  Athena and the scripts cost money only when someone runs them.
- **The guardrails stay on:** the zero-spend budget alert, the 1 GB per-query
  limit, and the free plan, which cannot be charged beyond its credits.

To reduce risk while the project is idle:

- Deactivate the access keys of `quakes-dev` (IAM, Security credentials), and
  reactivate them only when needed.
- Clear out `athena-results/` and `Unsaved/` from time to time. They only hold
  query results, which Athena can produce again.

**To delete everything later**, in this order:

1. Athena: drop the views and tables (`DROP VIEW quakes.event_matches`,
   `DROP VIEW quakes.turkey_events`, `DROP TABLE quakes.afad_events`,
   `DROP TABLE quakes.usgs_events`, `DROP DATABASE quakes`), then delete
   workgroup `earthquakes-wg`.
2. S3: empty bucket `earthquakes-bi-james`, then delete it.
3. IAM: delete the access keys of `quakes-dev`, then the user.
4. Budgets: delete the budget once the last bill has arrived.
5. Windows: delete the `quakes-athena` DSN and the local AWS profile.

Everything can be rebuilt from this repository: the scripts download the data
again, and `sql/` recreates the tables and views.

## 14. AI usage declaration

This project was built with the help of **Claude Code**, an AI coding assistant
made by Anthropic, used through a chat interface throughout the project.

**What the AI assistant did:**
- Wrote first versions of the Python scripts, SQL files, DAX measures and
  documentation, following the project brief, and revised them on request.
- Tested the code on sample data and in a simulated S3 environment before I ran it.
- Investigated the AFAD API (found that the old endpoint needs a login and that
  the new one only serves about 10 days), and helped diagnose errors, such as
  the Power BI connection failure caused by HTTPS interception on my network.
- Proposed design options (Parquet, partition projection, Import mode, the
  region lookup) and explained the trade-offs.
- Drafted this report.

**What I did:**
- Set up the AWS account: IAM user, budget alert, S3 bucket, Athena workgroup
  and Glue database.
- Ran every script and query on my own computer and AWS account, and checked
  the results in the Athena console against the expected values.
- Downloaded the AFAD exports from AFAD's website and chose the data scope.
- Spotted problems in the output and asked for them to be fixed: the magnitude-0
  placeholders, the inconsistent `region` labels, and the `?` in place names.
- Built the Power BI dashboard, following the build guide.
- Reviewed the code and this report, and can explain every part of them.

All data, numbers and screenshots in this report come from runs on my own AWS
account. The full development history is in the repository's commit log.

---

*Data: USGS Earthquake Catalog; AFAD (Disaster and Emergency Management Authority) –
Turkish Earthquake Data Center System.*
