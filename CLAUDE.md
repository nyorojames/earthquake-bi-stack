# Project 27: Cloud Data Warehouse and Report Dashboard (Earthquakes)

Cloud computing final project. Student number: 9231118121.
Goal: an AWS data pipeline that ingests earthquake data, stores it in S3, queries it with Athena, and shows it in a Power BI dashboard with at least 5 charts.

## Architecture

```
USGS API ──┐                                   ┌→ raw/ (JSON/CSV, as downloaded)
           ├→ Python ETL → S3 ────────────────┤
AFAD API ──┘                (private bucket)   └→ curated/ (Parquet, partitioned)
                                                       ↓
                                        Glue catalog → Athena (SQL views) → Power BI
```

## Data sources

- **USGS** (main): `https://earthquake.usgs.gov/fdsnws/event/1/query`, no API key, supports `format=csv` or `geojson`.
  - Hard limit: 20,000 events per query (HTTP 400 above that). Pull in monthly windows.
  - Scope: Türkiye region (bbox approx. lat 35.5-42.5, lon 25.5-45) from 2000 to now, plus a global M4.5+ slice for context.
- **AFAD** (optional second source): earthquake catalog for Türkiye.
  - One known endpoint is a POST of a JSON date filter to `https://deprem.afad.gov.tr/EventData/GetEventsByFilter`. VERIFY it still works before building on it. Check AFAD's current API or terms. If it is awkward, skip it. The project does not depend on AFAD.

## S3 layout (private bucket, no public access)

```
raw/usgs/ingest_date=YYYY-MM-DD/events_YYYY-MM.csv
raw/afad/ingest_date=YYYY-MM-DD/events_YYYY-MM.json
curated/usgs_events/year=YYYY/month=MM/part-0.parquet
curated/afad_events/year=YYYY/month=MM/part-0.parquet
athena-results/
```

Never modify `raw/`. Transforms must be re-runnable from raw.

## Unified schema (curated)

`event_id, source, event_time_utc, latitude, longitude, depth_km, magnitude, magnitude_type, place, region`
- Convert all timestamps to UTC (AFAD may be local Turkish time).
- Cast types, drop duplicates, handle nulls.
- Make the ETL idempotent: re-running a month overwrites that partition, no duplicates.

## Athena

1. External tables `usgs_events`, `afad_events` over the curated Parquet (use partition projection or MSCK REPAIR TABLE).
2. View `turkey_events`: UNION ALL of both, filtered to the Türkiye bbox.
3. Optional view: match USGS and AFAD events within about 60 s and 50 km, to compare magnitudes.

## Dashboard (Power BI), at least 5 charts

1. Map of events sized by magnitude
2. Events per month (time series)
3. Magnitude distribution
4. Depth vs. magnitude
5. Top 10 regions by count
6. USGS vs. AFAD magnitude comparison
7. KPI cards (total events, strongest event, average magnitude); filters for date, magnitude, source

## Build order

1. AWS setup: budget alert, limited IAM user (no root), private S3 bucket
2. USGS ETL end to end (API → S3 raw → Parquet → Athena) before touching AFAD
3. AFAD ETL and unified view
4. Dashboard
5. README report (5-10 pages: purpose, architecture, services, results, cost), architecture diagram, console screenshots, cost summary, AI usage declaration
6. Demo video (8-10 min, own voice), then delete AWS resources
7. Commit regularly. Commit history across the semester is graded.

## AWS config (already created)
- Region: eu-north-1
- S3 bucket: earthquakes-bi-james (private, public access blocked; prefixes raw/, curated/, athena-results/)
- Athena workgroup: earthquakes-wg (1 GB per-query scan limit, results in athena-results/)
- Glue/Athena database: quakes
- Credentials: IAM user quakes-dev, configured locally via `aws configure`. Never commit keys.
- Read config from environment variables: AWS_REGION, S3_BUCKET, ATHENA_WORKGROUP, ATHENA_DATABASE.
  Commit a `.env.example` with the resource names (no credentials), and keep the real `.env` in .gitignore.

## Rules for this repo

- NEVER commit AWS credentials, keys or .env files. Use `aws configure` or SSO. Keep a `.gitignore` for `.env`, `*.pem`, `__pycache__`, `data/`.
- Keep a cost log as you go: query time, bytes scanned, cost per query (needed for the report).
- Keep code simple and explainable. The student must explain it in the video and the Zoom interview (why Parquet, why partitioning, what happens if the ETL fails).
- Suggested layout: `etl/` (extract.py, transform.py, load.py), `sql/` (DDL and views), `docs/` (diagram, screenshots), `README.md`.

## Grading

Code and repo 30%, working system and cloud usage 30%, report 20%, demo video and interview 20%.
