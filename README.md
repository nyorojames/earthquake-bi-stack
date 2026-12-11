# earthquake-bi-stack

Cloud data warehouse and report dashboard for earthquakes in Türkiye: an AWS
pipeline that downloads earthquake catalogs, stores them in S3, queries them
with Athena, and shows them in a Power BI dashboard.

## Data sources

- **USGS** Earthquake Catalog (FDSN event web service),
  https://earthquake.usgs.gov/fdsnws/event/1/. Public domain.
- **AFAD**: data from the Disaster and Emergency Management Authority (AFAD),
  Turkish Earthquake Data Center System, https://deprem.afad.gov.tr/.
  AFAD's terms require that the source is credited wherever the data is used.

## Pipeline

| Step | Script | What it does |
|------|--------|--------------|
| Extract | `etl/extract.py` | USGS, monthly CSV downloads, 2000 to now |
| Extract | `etl/extract_afad.py` | AFAD public API (about the last 10 days), JSON |
| Extract | `etl/import_afad_export.py` | AFAD history: CSV exports from the website, 2000 to now |
| Load | `etl/load.py [--source afad]` | Uploads raw files to `s3://<bucket>/raw/` |
| Transform | `etl/transform.py --source afad`, then `etl/transform.py` | Raw → partitioned Parquet in `curated/`. AFAD first: USGS events take their province from the nearest AFAD event |
| Query | `sql/*.sql` | Athena tables and views, run in order |
| Dashboard | `dashboard/`, `docs/dashboard.md` | Power BI over the Athena views (Import mode); build guide and DAX measures |

Configuration: copy `.env.example` to `.env` and fill in. AWS credentials come
from `aws configure` and are never committed.
