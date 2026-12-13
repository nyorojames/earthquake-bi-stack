-- External table over the curated USGS Parquet files.
-- Run in the Athena console with workgroup earthquakes-wg.
--
-- "External" means Athena only stores the table definition. The data stays in
-- S3, and dropping the table does not delete any files.
--
-- Partition projection: instead of registering every year/month folder in the
-- Glue catalog (MSCK REPAIR TABLE), Athena works out the folder names from the
-- rules below. New months are queryable as soon as transform.py writes them.

CREATE DATABASE IF NOT EXISTS quakes;

CREATE EXTERNAL TABLE IF NOT EXISTS quakes.usgs_events (
  event_id        string,
  source          string,
  event_time_utc  timestamp,
  latitude        double,
  longitude       double,
  depth_km        double,
  magnitude       double,
  magnitude_type  string,
  place           string,
  region          string
)
PARTITIONED BY (year int, month int)
STORED AS PARQUET
LOCATION 's3://earthquakes-bi-james/curated/usgs_events/'
TBLPROPERTIES (
  'projection.enabled'          = 'true',
  'projection.year.type'        = 'integer',
  'projection.year.range'       = '2000,2030',
  'projection.month.type'       = 'integer',
  'projection.month.range'      = '1,12',
  'projection.month.digits'     = '2',
  'storage.location.template'   = 's3://earthquakes-bi-james/curated/usgs_events/year=${year}/month=${month}/'
);
