# Earthquakes in Türkiye: a cloud data warehouse and dashboard on AWS

**James Nyoro** · Student number 9231118121<br>
Bulut Bilişim (Cloud Computing), final project, December 2026<br>
Project 27: Cloud Data Warehouse and Report Dashboard

An AWS pipeline that downloads earthquake catalogs from two agencies, stores
them in Amazon S3, queries them with Amazon Athena, and shows them in a
Power BI dashboard. This README is the project report; a PDF copy is in
[`docs/report.pdf`](docs/report.pdf). Türkçe rapor: [`RAPOR.md`](RAPOR.md)
([`docs/rapor.pdf`](docs/rapor.pdf)).

**Contents:**
[1 Purpose](#1-purpose) ·
[2 Architecture](#2-architecture) ·
[3 AWS services](#3-aws-services-used) ·
[4 Data sources](#4-data-sources) ·
[5 ETL pipeline](#5-the-etl-pipeline) ·
[6 Athena](#6-the-athena-layer) ·
[7 Dashboard](#7-the-dashboard) ·
[8 Results](#8-results) ·
[9 Cost](#9-cost) ·
[10 Security](#10-security) ·
[11 Setup](#11-setup-and-how-to-run-it) ·
[12 Limitations](#12-limitations-and-future-work) ·
[13 Keeping it running](#13-keeping-it-running) ·
[14 AI usage](#14-ai-usage-declaration) ·
[Appendix A: console screenshots](#appendix-a-aws-console-screenshots) ·
[Appendix B: spending summary](#appendix-b-spending-summary)

## 1. Purpose

Türkiye is one of the most seismically active countries in the world. On
6 February 2023 two earthquakes of magnitude 7.8 and 7.5 struck the
Kahramanmaraş region within nine hours. Two agencies publish catalogs of the
region's earthquakes: **USGS** (United States Geological Survey), a global
catalog, and **AFAD** (Türkiye's Disaster and Emergency Management Authority),
the national catalog, with a much denser network of local stations.

The project builds a small data warehouse that answers questions such as:
where and how often do earthquakes happen in Türkiye, and how deep are they?
How did the February 2023 sequence change the picture? Which provinces record
the most earthquakes? When both agencies record the same earthquake, do they
agree on its magnitude?

The requirements were: data ingested with Python, stored in S3, queried with
Athena, and shown in a Power BI dashboard with at least five charts. The
dashboard has eight charts and five KPI cards on two pages.

## 2. Architecture

![System architecture](docs/architecture.png)

*Figure 1. System architecture. The numbers are the order in which the steps
run. Source: [`docs/architecture.svg`](docs/architecture.svg).*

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

The bucket and its layers are shown in Figures A1–A3. The Python scripts run on
a local computer, which is enough for a catalog that changes once a day;
section 12 describes how they would run inside AWS.

## 3. AWS services used

| Service | What it does here | Why this service |
|---------|-------------------|------------------|
| **Amazon S3** | Stores raw downloads, curated Parquet and Athena results in one private bucket, `earthquakes-bi-james` | Cheap, durable object storage. Athena reads directly from it, so no database server is needed |
| **AWS Glue Data Catalog** | Holds the table definitions: database `quakes`, tables `usgs_events` and `afad_events`, two views | Athena's metadata store. Only schemas are stored; the data stays in S3 |
| **Amazon Athena** | Runs SQL over the Parquet files in S3 and serves the views Power BI reads | Serverless: nothing to start, stop or pay for while idle. Billed only per byte scanned |
| **AWS IAM** | User `quakes-dev`, used for all work instead of the root account, with the AWS managed policies `AmazonAthenaFullAccess`, `AmazonS3FullAccess` and `AWSGlueConsoleFullAccess` | Keeps the root account out of daily use. The policies are broader than needed (section 12) |
| **AWS Budgets** | "My Zero-Spend Budget": emails an alert as soon as any spending appears | Early warning of mistakes such as an accidental huge query |

All resources are in **`eu-north-1` (Stockholm)**. The Athena workgroup
`earthquakes-wg` has two settings that control cost (Figure A6):
- A **1 GB per-query scan limit**. A query that would scan more is cancelled.
  The whole curated dataset is about 21 MB.
- **Results in `s3://earthquakes-bi-james/athena-results/`**. Power BI's ODBC
  connection writes its results there. The Athena console follows its own query
  settings, which point at the bucket root, so its results go to `Unsaved/`.

## 4. Data sources

**USGS Earthquake Catalog.** FDSN event web service,
`https://earthquake.usgs.gov/fdsnws/event/1/query`, no API key, public domain.
Scope: a rectangle around Türkiye (latitude 35.5–42.5, longitude 25.5–45.0),
January 2000 to December 2026. Result: **9,580 earthquakes**, magnitude 2.1 to
7.8. The service refuses any query that would return more than 20,000 events,
so the extract downloads one month at a time and splits a month in half if it
is still over the limit.

**AFAD.** AFAD publishes its catalog at `https://deprem.afad.gov.tr/`; its
terms require the source to be credited wherever the data is shown, so the
dashboard has a credit line on both pages.
- The older endpoint in the project brief (`EventData/GetEventsByFilter`) now
  requires a logged-in browser session (HTTP 401), so it was not used.
- The current public API (`servisnet.afad.gov.tr/.../apiv2/event/filter`) works,
  but only returns about the last 10 days.
- The history therefore comes from the **CSV export on AFAD's website**: four
  files covering 2000-01-04 to 2026-12-07, exported with the UTC switch on.
- Result: **433,609 events**, of which **428,637** are inside the Türkiye
  rectangle, magnitude 0.3 to 7.7.

**Why both.** AFAD records about 45 times as many events, because its dense
local network detects small earthquakes that a global network misses (median
magnitude 1.7 in AFAD, 3.7 in USGS). For the larger earthquakes that both
record, the two can be compared directly (section 8).

## 5. The ETL pipeline

All code is in `etl/`. Configuration comes from environment variables
(`AWS_REGION`, `S3_BUCKET`, `ATHENA_WORKGROUP`, `ATHENA_DATABASE`) in a local
`.env` file that is never committed (`.env.example` shows the names).

### Extract

| Script | Source | Output |
|--------|--------|--------|
| `extract.py` | USGS API | `data/raw/usgs/events_YYYY-MM.csv`, one file per month |
| `extract_afad.py` | AFAD API, last 14 days by default | `data/raw/afad/ingest_date=…/events_YYYY-MM.json` |
| `import_afad_export.py` | AFAD website CSV exports | `data/raw/afad/ingest_date=…/export_<first>_<last>.csv`, after checking the columns and date format |

- **Retries with exponential backoff.** Network errors, HTTP 429 and 5xx are
  retried up to 5 times, waiting longer each time. Other 4xx errors stop
  immediately, because repeating a bad request will not help.
- **Atomic writes.** Each file is written as `.part` and renamed only when
  complete, so a crash never leaves a half-written file that looks finished.
- **Resumable.** Months already downloaded are skipped; the current month is
  always downloaded again, because it is still growing.
- **Polite.** One second pause between requests to the free public API.

The full USGS history took one run: 324 months, 0 failures.

### Load

`load.py` uploads the local raw files to `s3://…/raw/<source>/ingest_date=<today>/`.
It compares each file's MD5 checksum with the newest copy in S3 and uploads only
new or changed files, so running it twice uploads nothing the second time. Raw
files are never overwritten or deleted: a changed file goes into a new
`ingest_date` folder, so every version ever downloaded is kept. That is what
makes the curated layer re-buildable.

### Transform

`transform.py` reads raw files from S3 and writes one Parquet file per month to
`curated/`, with the same schema for both sources:

| Column | Type | Notes |
|--------|------|-------|
| `event_id`, `source` | string | The agency's own id; `USGS` or `AFAD` |
| `event_time_utc` | timestamp | Always UTC |
| `latitude`, `longitude`, `depth_km` | double | Degrees, km |
| `magnitude`, `magnitude_type` | double, string | Null when unknown; `mw`, `ml`, `md`, `mb`, … |
| `place` | string | The agency's own description, e.g. "14 km NNE of Gökçeada, Turkey" |
| `region` | string | Cleaned label: Turkish province, otherwise country or sea in English |

Partition columns `year` and `month` come from the folder names.

**Data quality problems found and how they were handled:**

| Problem | Handling |
|---------|----------|
| USGS returns updated versions of the same event | Keep the latest version. Athena check: 0 duplicate ids in either table |
| 122 USGS and 151 AFAD events have magnitude **0**, a placeholder for "not computed" (found by an Athena check, Figure A9) | Set to null, so they don't pull the averages down |
| 92 early USGS events (2000–2003) have no magnitude at all | Kept, with null magnitude |
| AFAD times might be Turkish local time (UTC+3) | Exported with the UTC switch on, then **verified**: for earthquakes in both catalogs the time difference is centred on 0 s, not 3 hours |
| `region` meant different things: USGS "Gökçeada, Turkey" (nearest town), AFAD "Çanakkale" (province), AFAD seas and countries in Turkish ("Ege Denizi", "Suriye") | One label system for both, explained below |
| USGS writes `?` instead of ı, ğ, ş in place names ("Ku?adas?") | Repaired from AFAD's spellings where exactly one name fits ("Kuşadası"): 1,366 of 1,783 rows |
| AFAD's CSV puts longitude before latitude, starts with a byte-order mark and uses Windows line endings | Columns mapped by name, never by position; read as `utf-8-sig` |

**Harmonising `region`.** AFAD assigns every event to a Turkish province, and
events at sea or abroad to the nearest province, a sea or a country. USGS has no
province, so a USGS event takes the region of the **nearest AFAD event within
25 km**: AFAD's 430,000 events act as a detailed map of province labels.
Checked on the 5,528 earthquakes recorded by both agencies, this gives the same
province as AFAD in **92.7%** of cases. The rest are near province borders,
where the agencies placed the epicentre a few km apart; for example, USGS places
the 2023 mainshock 6 km south of AFAD's location, across the border in
Gaziantep. Because of this lookup, the AFAD transform runs before the USGS one.

### What happens if the ETL fails

| Failure | Effect | Recovery |
|---------|--------|----------|
| Network or API error during extract | Retried 5 times, then the month is logged as failed and the others continue | Run the same command again; finished months are skipped |
| Crash while writing a file | Only a `.part` file is left behind, which is ignored | Run again |
| Upload interrupted | Files not yet uploaded are missing from S3 | Run `load.py` again; files already there are skipped by checksum |
| One month fails to transform | Logged; the other months are still written; the script exits with an error code | Fix and re-run that month with `--start`/`--end` |
| Transform interrupted halfway | Some months are new, the rest old. Each S3 write replaces a whole file, so no file is half-written | Run again: months are overwritten, never appended, so no duplicates |

The design rule behind all of this: **raw is append-only, curated is
disposable.** Any problem in the curated layer is fixed by re-running the
transform from raw.

### Why Parquet and why partitioning

- **Columnar.** Athena reads only the columns a query uses. The query for the
  top AFAD provinces scanned 470 KB, because it read only the `region` column of
  a 19 MB table. Athena bills by data scanned, so this is directly cheaper.
- **Typed and compressed.** Times are timestamps and magnitudes are numbers, so
  nothing is parsed at query time. AFAD's raw files are 40.9 MB; as Parquet,
  19.0 MB. (Trade-off: USGS has only about 30 events per month, too few for
  compression to pay off: 2.5 MB of Parquet against 1.6 MB of CSV. Queries
  still scan less, because of column pruning.)
- **Partitioning reduces data scanned.** A query with
  `WHERE year = 2023 AND month = 2` reads only that one folder: 7.3 KB instead
  of 151 KB (Figure A10).
- **Partitioning makes re-runs idempotent.** The transform replaces exactly one
  file per month, so re-running never creates duplicates.
- **Partition projection.** Athena works out the folder names from rules in the
  table definition (years 2000–2030, months 01–12), so new months are queryable
  immediately, with no `MSCK REPAIR TABLE` step.

## 6. The Athena layer

All SQL is in `sql/`, numbered in the order to run it (Figures A7, A8, A11).

| File | Creates |
|------|---------|
| `01_create_usgs_events.sql` | Database `quakes`; external table `usgs_events` over `curated/usgs_events/` with partition projection |
| `02_check_usgs_events.sql` | Checks: totals, duplicates, events per year, partition pruning, magnitude placeholders |
| `03_create_afad_events.sql` | External table `afad_events`, same structure |
| `04_create_turkey_events_view.sql` | View `turkey_events`: both sources (UNION ALL), filtered to the Türkiye rectangle |
| `05_create_event_matches_view.sql` | View `event_matches`: the same earthquake in both catalogs |
| `06_check_afad_and_views.sql` | Checks for AFAD and the views |

"External table" means Athena stores only the definition; dropping a table
deletes no data.

**`turkey_events`** adds `event_date` (UTC date), `event_month` (first day of
the month) and `event_hour_local` (hour in Türkiye's time zone). Computing them
in SQL keeps the logic in the repository rather than inside the Power BI file,
and helps Power BI's column store: a timestamp is almost unique per row (about
428,000 values), a date has about 9,800.

**`event_matches`** pairs a USGS event with an AFAD event when they are at most
**60 seconds and 50 km** apart (`great_circle_distance`), keeping the closest
pair. A plain join on a time window would make Athena compare every USGS event
with every AFAD event, about 4 billion pairs. Also requiring the same UTC date
turns it into an equality join that Athena splits up day by day; the cost is
that pairs on opposite sides of midnight (about 0.1%) are missed. Result:
**5,528 matched earthquakes**.

## 7. The dashboard

Power BI Desktop connects to Athena through the Amazon Athena ODBC driver (2.x)
with a System DSN `quakes-athena`, which authenticates with the IAM profile from
`aws configure`, so no key is stored in the Power BI file. The file is
`dashboard/Earthquakes Analysis.pbix`, the measures are in
`dashboard/measures.dax`, and the build guide is `docs/dashboard.md`.

![Overview page](docs/screenshots/dashboard_overview.png)

*Figure 2. Page 1, Overview (`turkey_events`): (1) bubble map of M3.5+
earthquakes sized by magnitude, (2) events per month, (3) magnitude
distribution in bins of 0.5, (4) depth against magnitude, M3.5+, (5) top 10
regions, (7) KPI cards for total events, strongest event and average
magnitude, and slicers for source, magnitude range and date range.*

![USGS vs AFAD page](docs/screenshots/dashboard_comparison.png)

*Figure 3. Page 2, USGS vs AFAD (`event_matches`, `turkey_events`): (6) AFAD
magnitude against USGS magnitude for the same earthquake, coloured by AFAD
magnitude type, with trend line; (6) average difference per pair of magnitude
types; (7) KPI cards for matched events and average difference; and events per
year per source on a log scale.*

The numbers refer to the dashboard items in the project brief; all seven are
covered. Design decisions:

- **Import mode, not DirectQuery.** Power BI loads the data once per refresh,
  which scans about 35 MB and costs about $0.0002; after that every click is
  instant and free. With DirectQuery, every slicer change would send new Athena
  queries, each billed at least 10 MB and taking 1–2 seconds.
- **One source at a time on page 1.** The Source slicer is single-select,
  because both agencies record many of the same earthquakes and adding them
  together would count those twice.
- **M3.5+ on the map and depth chart.** Azure Maps draws at most 30,000 points
  and a scatter chart 10,000. At M3.5+ there are 8,584 AFAD or 5,692 USGS
  events, so no point is silently sampled away.
- **Log scale for events per year**, because AFAD has about 45 times more events.

## 8. Results

All numbers are for the Türkiye rectangle, January 2000 to early December 2026.

| | AFAD | USGS |
|---|---:|---:|
| Events | 428,637 | 9,580 |
| Median / average magnitude | 1.7 / 1.88 | 3.7 / 3.75 |
| Magnitude 5+ / 6+ | 217 / 16 | 311 / 29 |
| Strongest | 7.7, Kahramanmaraş, 2023-02-06 | 7.8, Gaziantep, 2023-02-06 |
| Top regions | Muğla, Balıkesir, Malatya, İzmir, Kahramanmaraş | Muğla, İzmir, Çanakkale, Antalya, Aegean Sea |

1. **The February 2023 sequence dominates the record.** AFAD recorded about
   13,100 events in February 2023 alone, against about 1,400 in a typical month
   of 2017–2022; 2023 holds 16% of all AFAD events since 2000. In the three
   weeks after 6 February the most active provinces were Kahramanmaraş (5,542
   events), Malatya, Adıyaman and Hatay, tracing the East Anatolian Fault.
2. **Steady activity versus sequences.** Muğla, on the southwest Aegean coast,
   tops the list with activity spread over the whole period: only 15% of its
   events came after February 2023. Most other top provinces owe their place to
   single sequences: 84% of Kahramanmaraş's events and 73% of Malatya's came
   after 6 February 2023, and 75% of Balıkesir's are from the Sındırgı sequence
   (M6.1 on 10 August 2025, a second M6.1 on 27 October 2025). Twelve of AFAD's
   sixteen M6+ events were west of longitude 35°E.
3. **Earthquakes here are shallow.** 99% of AFAD and 85% of USGS events are
   30 km deep or less. The deeper ones, down to about 190 km, are mostly under
   Antalya and off the southwest coast, where the African plate sinks under
   Anatolia.
4. **Detection, not geology, shapes the record over time.** AFAD's yearly count
   rises from about 8,500 in 2005 to 47,000 in 2025 (outside the 2023 peak),
   reflecting more stations detecting smaller events, not more earthquakes.
   USGS's count falls from 718 in 2008 to 44 in 2009, a change in USGS's own
   catalog (most likely it stopped including small events from regional
   networks; plausible but not confirmed). AFAD records events below M2 about
   30% more often at night, while M3+ events are spread evenly: small
   earthquakes are easier to detect when traffic and industry are quiet. A spike
   of small events at 12:00 local time is most likely quarry blasts.
5. **The agencies broadly agree, with a systematic offset.** For the 5,528
   earthquakes recorded by both, USGS's magnitude is on average **0.13 higher**.
   Moment magnitudes (Mw), which measure the energy released, agree best (USGS
   Mwr vs AFAD Mw −0.07, Mww vs Mw +0.04); quick local and duration magnitudes
   differ more (ml vs md +0.19, md vs md +0.16). The trend line shows USGS is
   higher mainly for small earthquakes. Strongest events: Pazarcık 7.8 vs 7.7,
   Elbistan 7.5 vs 7.6, Samos–İzmir 2020 7.0 vs 6.6.

## 9. Cost

Athena in eu-north-1 costs **$5.00 per TB scanned**, with a minimum of 10 MB
billed per query; DDL statements and failed queries are free. S3 Standard costs
$0.023 per GB-month plus small per-request fees. Every query was logged with
its run time and data scanned in `docs/cost_log.md`; the detailed tables are in
Appendix B.

| | Cost |
|---|---:|
| Athena: 22 check queries and about 5 Power BI refreshes | about $0.002 |
| S3: 65 MB stored, about 8,000 requests | about $0.02 |
| Glue Data Catalog: a few definitions, no crawlers | $0 (free allowance) |
| **Total, estimated** | **under $0.05** |
| **Total, actual** | **$0.27** of free plan credits; **$0.00** charged |

The account is on the **AWS Free plan**: usage is paid from promotional
credits, and the account itself is never charged. Cost Explorer (13 December
2026) reports a net cost of **$0.00** across the 7 services the account used
(Figure B1); the usage cost **$0.27**, paid from the credits, with $119.73
remaining (Figure B2). The estimate covers only the pipeline's own queries and
storage at list prices; the remainder is other usage on the account that the
estimate does not model.

Even the largest query costs less than a hundredth of a cent: the 10 MB minimum
dominates, because the curated data is small and Parquet lets Athena skip most
of it. **At larger scale** the design stays cheap, because cost follows data
scanned, not data stored: with 1,000 times more data (20 GB of Parquet), a
full-table query would cost about $0.10, and the 1 GB limit would stop any query
from scanning more than that by accident.

## 10. Security

- **Private bucket.** Block Public Access is on with all four settings
  (Figure A4). No object is public; Power BI reads through Athena with IAM
  credentials.
- **Encryption at rest** with S3-managed keys (SSE-S3), the bucket default
  (Figure A5). **Encryption in transit:** all AWS and API calls use HTTPS. One
  network intercepted HTTPS traffic to S3 during the project (certificate
  errors); the fix was to use another network, not to turn off certificate
  checks, which would have exposed the credentials.
- **No root account use.** All work is done as IAM user `quakes-dev`
  (Figure A12). Its three AWS managed "full access" policies were quick to set
  up, but `AmazonS3FullAccess` covers every bucket in the account, not just
  this one; section 12 describes the tighter alternative.
- **No secrets in the repository.** Credentials live in the local AWS profile
  (`aws configure`). `.gitignore` excludes `.env`, `*.pem`, `.aws/` and local
  data, and the ODBC DSN uses the IAM profile, so the Power BI file contains no
  keys.
- **Cost guardrails.** The Free plan cannot be charged beyond its credits; on
  top of that, a zero-spend budget emails as soon as any spending appears
  (Figure A13), and the workgroup's 1 GB per-query limit stops runaway queries.

## 11. Setup and how to run it

Requirements: Python 3.11+, an AWS account with the bucket, Athena workgroup and
Glue database from section 3, and AWS credentials from `aws configure`.
Commands are for Windows PowerShell (on macOS/Linux: `source .venv/bin/activate` and `cp`).

```bash
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
copy .env.example .env                     # the project's resource names

python etl/extract.py                      # USGS, month by month
python etl/load.py                         # upload new or changed files to raw/

# AFAD: export the catalog as CSV from https://deprem.afad.gov.tr/
# (UTC switch on, Türkiye filter, at most about 10 years per file)
python etl/import_afad_export.py `
    $env:USERPROFILE\Downloads\data.csv $env:USERPROFILE\Downloads\data_1.csv `
    $env:USERPROFILE\Downloads\data_2.csv $env:USERPROFILE\Downloads\data_3.csv
python etl/extract_afad.py                 # the last 14 days from the API
python etl/load.py --source afad

python etl/transform.py --source afad      # AFAD first: USGS regions use it
python etl/transform.py
```

Then run `sql/01` to `sql/06` in the Athena console (workgroup
`earthquakes-wg`), and build or refresh the dashboard as described in
`docs/dashboard.md`.

| Folder | Contents |
|--------|----------|
| `etl/` | Extract, load and transform scripts |
| `sql/` | Athena tables, views and check queries, in run order |
| `dashboard/` | Power BI file and DAX measures |
| `docs/` | Architecture diagram, report PDF, dashboard build guide, cost log, screenshots |

## 12. Limitations and future work

- **Manual AFAD history.** AFAD's public API only returns about 10 days, so the
  history came from website exports. Running `extract_afad.py` at least every
  10 days keeps the catalog current without new exports.
- **Runs on a laptop.** For a scheduled pipeline, the same scripts could run as
  AWS Lambda functions triggered daily by Amazon EventBridge, with the
  transform triggered by new files in `raw/`.
- **Region lookup near borders.** About 7% of USGS events get a neighbouring
  province from AFAD's label for the same earthquake. A province boundary file
  (point-in-polygon lookup) would be exact.
- **Unrepaired place names.** 417 USGS place names keep their `?` because AFAD
  never uses those names; a gazetteer such as GeoNames could fix the rest.
- **Matching at midnight.** `event_matches` misses pairs that straddle 00:00 UTC
  (about 0.1%).
- **Small files.** USGS has about 30 events per month, too few for monthly
  Parquet files to be efficient; partitioning USGS by year only would suit its
  size. The current layout keeps both sources identical and easy to explain.
- **Broad IAM permissions.** A custom policy would limit `quakes-dev` to S3
  actions on `earthquakes-bi-james`, Athena actions on `earthquakes-wg` and
  Glue actions on the `quakes` database.
- **Athena results accumulate.** Pointing the console's result location at
  `athena-results/` would keep all results in one place, and an S3 lifecycle
  rule deleting them after 7 days would keep storage flat.

## 13. Keeping it running

The AWS resources are kept after the project, so the pipeline can still be
demonstrated and extended. This costs almost nothing: about 65 MB in S3 (about
$0.002 a month), and nothing runs on its own (no servers, schedules or
crawlers). The guardrails stay on: the budget alert, the 1 GB query limit and
the Free plan. While the project is idle, the access keys of `quakes-dev` are
deactivated, and `athena-results/` and `Unsaved/` can be emptied at any time,
since Athena can produce those results again.

**To delete everything**, in this order: (1) in Athena, drop the views,
tables and database (`DROP VIEW quakes.event_matches`,
`DROP VIEW quakes.turkey_events`, `DROP TABLE quakes.afad_events`,
`DROP TABLE quakes.usgs_events`, `DROP DATABASE quakes`), then delete workgroup
`earthquakes-wg`; (2) empty and delete bucket `earthquakes-bi-james`;
(3) delete the access keys of `quakes-dev`, then the user; (4) delete the budget
once the last bill has arrived; (5) on Windows, delete the `quakes-athena` DSN
and the local AWS profile. Everything can be rebuilt from this repository: the
scripts download the data again, and `sql/` recreates the tables and views.

## 14. AI usage declaration

This project was built with the help of **Claude Code**, an AI coding assistant
made by Anthropic, used through a chat interface throughout the project.

**What the AI assistant did:** wrote first versions of the Python scripts, SQL
files, DAX measures, documentation and the architecture diagram, following the
project brief, and revised them on request. It tested the code on sample data
and in a simulated S3 environment before I ran it; investigated the AFAD API
(the old endpoint needs a login, the new one only serves about 10 days); helped
diagnose errors, such as the Power BI connection failure caused by HTTPS
interception on my network; proposed design options (Parquet, partition
projection, Import mode, the region lookup) and explained the trade-offs; and
drafted this report.

**What I did:** set up the AWS account (IAM user, budget alert, S3 bucket,
Athena workgroup, Glue database); ran every script and query on my own computer
and AWS account and checked the results in the Athena console; downloaded the
AFAD exports and chose the data scope; spotted problems in the output and asked
for them to be fixed (the magnitude-0 placeholders, the inconsistent `region`
labels, the `?` in place names); built the Power BI dashboard; and reviewed the
code and this report, and can explain every part of them.

All data, numbers and screenshots in this report come from runs on my own AWS
account. The full development history is in the repository's commit log.

*Data: USGS Earthquake Catalog; AFAD (Disaster and Emergency Management
Authority) – Turkish Earthquake Data Center System.*

## Appendix A: AWS console screenshots

All screenshots are from the project's own AWS account. Click an image to see
it at full size.

| | |
|---|---|
| <img src="docs/screenshots/console_s3_bucket.png" width="100%"><br>**A1.** S3 bucket, top level. `Unsaved/` holds the results of queries run in the Athena console | <img src="docs/screenshots/console_s3_raw.png" width="100%"><br>**A2.** Raw layer: the first USGS upload, 324 monthly CSV files in `raw/usgs/ingest_date=2026-12-05/` |
| <img src="docs/screenshots/console_s3_partitions.png" width="100%"><br>**A3.** Curated layer: one `year=` folder per year under `curated/usgs_events/`, each with `month=` folders | <img src="docs/screenshots/console_s3_block_public.png" width="100%"><br>**A4.** Block Public Access: all four settings on |
| <img src="docs/screenshots/console_s3_encryption.png" width="100%"><br>**A5.** Default encryption: SSE-S3 | <img src="docs/screenshots/console_athena_workgroup.png" width="100%"><br>**A6.** Workgroup `earthquakes-wg`: data scanned limit 1 GB |
| <img src="docs/screenshots/console_athena_tables.png" height="230"><br>**A7.** Database `quakes`: the two partitioned tables and the two views | <img src="docs/screenshots/console_athena_create_table.png" width="100%"><br>**A8.** Creating `usgs_events`. DDL scans no data ("Data scanned: -") and is free |
| <img src="docs/screenshots/console_athena_check_magnitude_zero.png" width="100%"><br>**A9.** USGS check 1, before the fix: minimum magnitude 0.0, which led to finding the 122 placeholder values | <img src="docs/screenshots/console_athena_partition_pruning.png" width="100%"><br>**A10.** Partition pruning: the ten strongest earthquakes of February 2023, 7.29 KB scanned. Run before the region cleanup, so `region` still shows USGS's own text ("Nurda??, Turkey") |
| <img src="docs/screenshots/console_athena_query_stats.png" width="100%"><br>**A11.** Query statistics for USGS check 1: 9,580 input rows, 168 KB read, about one second, a third of it planning | <img src="docs/screenshots/console_iam_user.png" width="100%"><br>**A12.** IAM user `quakes-dev` and its three managed policies |
| <img src="docs/screenshots/console_budget.png" width="100%"><br>**A13.** AWS Budgets: "My Zero-Spend Budget" | |

## Appendix B: Spending summary

| | |
|---|---|
| <img src="docs/screenshots/console_billing.png" width="100%"><br>**B1.** Cost Explorer: net cost $0.00, 7 services | <img src="docs/screenshots/console_free_plan.png" width="100%"><br>**B2.** Free plan: usage covered by credits, $119.73 remaining |

**Athena queries** (full log with every query in `docs/cost_log.md`; prices
from the AWS Price List API, December 2026):

| Queries | Count | Largest scan | Cost |
|---------|------:|-------------:|-----:|
| USGS checks (step 2) | 6 | 151 KB | $0.0003 |
| AFAD and view checks (step 3) | 7 | 14.8 MB | $0.0004 |
| Re-run checks after the cleanup | 9 | 14.8 MB | $0.0005 |
| Power BI refreshes | about 5 | about 35 MB each | about $0.001 |
| **Total** | | | **about $0.002** |

**S3** ($0.023 per GB-month, $0.005 per 1,000 PUT/LIST requests, $0.0004 per
1,000 GET requests, published 2026-12-10):

| Item | Size or count | Cost |
|------|---------------|-----:|
| Raw data (USGS 1.6 MB, AFAD 40.9 MB) | 43 MB | $0.001 per month |
| Curated Parquet (USGS 2.5 MB, AFAD 19.0 MB) | 22 MB | $0.0005 per month |
| Athena results | grows with each query; tens of MB | about $0.001 per month |
| PUT/LIST requests (uploads, transform re-runs) | about 3,000 | $0.015 once |
| GET requests | about 5,000 | $0.002 once |

**Glue Data Catalog:** a handful of table definitions and no crawlers; partition
projection means no partitions are stored. Far inside the free allowance (first
million objects and requests per month).

| | Estimated | Actual |
|---|---:|---:|
| Athena | $0.002 | |
| S3 | $0.02 | |
| Glue | $0 | |
| **Total** | **under $0.05** | **$0.27** of free plan credits, **$0.00** charged |
