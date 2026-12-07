"""Transform step: turn the raw files in S3 into clean, partitioned Parquet.

Usage:
    python etl/transform.py                                # USGS, all months
    python etl/transform.py --start 2023-02 --end 2023-02  # USGS, one month
    python etl/transform.py --source afad                  # AFAD, all months

Reads (never modifies):
    USGS: s3://<S3_BUCKET>/raw/usgs/ingest_date=<newest>/events_YYYY-MM.csv
    AFAD: s3://<S3_BUCKET>/raw/afad/ingest_date=<every one>/events_YYYY-MM.json  (API)
          s3://<S3_BUCKET>/raw/afad/ingest_date=<every one>/export_*.csv         (website export)
Writes (overwrites):
    s3://<S3_BUCKET>/curated/<source>_events/year=YYYY/month=MM/part-0.parquet

Unified schema (the same for both sources):
    event_id, source, event_time_utc, latitude, longitude, depth_km,
    magnitude, magnitude_type, place, region

Design choices:
- Parquet instead of CSV/JSON: it is columnar and compressed, so Athena reads
  only the columns a query needs and scans far fewer bytes (Athena bills per
  byte scanned). It also stores the column types, so nothing is re-parsed.
- Partitioning by year/month: a query filtered on year and month only reads
  those folders instead of the whole dataset.
- Idempotent: each month is written to one fixed file name, so re-running a
  month replaces that file. Running it twice never duplicates events.
- Re-runnable from raw: raw/ is the source of truth. If the transform has a
  bug or fails halfway, fix it and run it again, and curated/ is rebuilt.
- USGS gives a month's full history in every download, so only the newest
  download is read. AFAD comes in pieces (10-year website exports plus
  10-day API downloads), so every AFAD file is read, they are combined, and
  where they overlap the newest download wins. The result is then split
  into months.
"""

import argparse
import datetime as dt
import io
import json
import logging
import os
import sys

import boto3
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from dotenv import load_dotenv

from load import latest_in_s3, raw_objects

SCHEMA = pa.schema([
    ("event_id", pa.string()),
    ("source", pa.string()),
    ("event_time_utc", pa.timestamp("ms")),  # UTC, stored without a time zone (Athena's timestamp type)
    ("latitude", pa.float64()),
    ("longitude", pa.float64()),
    ("depth_km", pa.float64()),
    ("magnitude", pa.float64()),
    ("magnitude_type", pa.string()),
    ("place", pa.string()),
    ("region", pa.string()),
])

log = logging.getLogger("transform")


def region_from_place(place: pd.Series) -> pd.Series:
    """Remove the distance part of a USGS place name.

    "6 km W of Bahçe, Turkey" -> "Bahçe, Turkey"
    "Central Turkey"          -> "Central Turkey" (unchanged)
    """
    region = place.str.replace(r"^\d+(\.\d+)?\s*km\s+[NSEW]{1,3}\s+of\s+", "", regex=True).str.strip()
    return region.fillna("Unknown")


def clean_month(df: pd.DataFrame, year: int, month: int) -> pd.DataFrame:
    """Cleaning rules shared by both sources.

    `df` has the unified columns plus a `version` column: when an event
    appears more than once, the row with the highest version is kept.
    """
    # An event without an id, time or location cannot be used: drop it.
    # Missing magnitude or depth is kept as null.
    df = df.dropna(subset=["event_id", "event_time_utc", "latitude", "longitude"])

    # Keep only this month's events. An event exactly on a month boundary can
    # appear in two monthly files; this way it ends up in one partition only.
    df = df[(df["event_time_utc"].dt.year == year) & (df["event_time_utc"].dt.month == month)]

    # If an event appears twice, keep its newest version.
    df = df.sort_values("version", kind="stable").drop_duplicates("event_id", keep="last")

    df = df.drop(columns="version").sort_values("event_time_utc")
    df["event_time_utc"] = df["event_time_utc"].dt.tz_convert(None)  # UTC without a zone label
    return df.reset_index(drop=True)


def transform_usgs(csv_text: str, year: int, month: int) -> pd.DataFrame:
    """Clean one month of raw USGS CSV into the unified schema."""
    if not csv_text.strip():  # months with no events are saved as empty files
        return pd.DataFrame(columns=SCHEMA.names)

    raw = pd.read_csv(io.StringIO(csv_text), dtype=str)

    df = pd.DataFrame({
        "event_id": raw["id"],
        "source": "USGS",
        "event_time_utc": pd.to_datetime(raw["time"], utc=True, errors="coerce"),
        "latitude": pd.to_numeric(raw["latitude"], errors="coerce"),
        "longitude": pd.to_numeric(raw["longitude"], errors="coerce"),
        "depth_km": pd.to_numeric(raw["depth"], errors="coerce"),
        "magnitude": pd.to_numeric(raw["mag"], errors="coerce"),
        "magnitude_type": raw["magType"].str.lower(),
        "place": raw["place"],
        "region": region_from_place(raw["place"]),
        "version": pd.to_datetime(raw["updated"], utc=True, errors="coerce"),  # USGS's last update time
    })

    # Keep earthquakes only (USGS also lists quarry blasts and explosions).
    df = df[raw["type"] == "earthquake"]

    # A magnitude of exactly 0 with no magnitude type is a USGS placeholder for
    # "not measured" (122 events, all 2003-2008). Keep the event, but store the
    # magnitude as null so it does not pull down averages.
    placeholder = (df["magnitude"] == 0) & df["magnitude_type"].isna()
    df.loc[placeholder, "magnitude"] = None

    return clean_month(df, year, month)


def afad_region(raw: pd.DataFrame) -> pd.Series:
    """Region for AFAD API events: province in Türkiye, country abroad, sea name at sea.

    AFAD's `province` is always the nearest Turkish province, even for events
    in Syria or Georgia, so for those the country is the better label. Open-sea
    events have no country; their `location` is the sea, e.g. "Ege Denizi".
    """
    region = raw["country"].where(raw["country"] != "Türkiye", raw["province"])
    return region.fillna(raw["location"]).fillna("Unknown")


def afad_region_from_location(location: pd.Series) -> pd.Series:
    """Region for AFAD website exports, which only have the location text.

    The last name in brackets is the (nearest) province, as in AFAD's own
    province field (checked: same result for 99.9% of the API's events):
      "Doğanşehir (Malatya)"                                      -> Malatya
      "Ege Denizi - [14.79 km] Bodrum (Muğla)"                    -> Muğla
      "Ege Denizi, Sisam Adası (Samos) - [33.78 km] Söke (Aydın)" -> Aydın
    Open-sea events have no brackets and keep the sea's name:
      "Marmara Denizi"                                            -> Marmara Denizi
    The exports were made with the website's "Türkiye" filter, so they have
    no events abroad (the API's events abroad use afad_region instead).
    """
    last_bracket = location.str.extract(r"\(([^()]+)\)\s*$")[0]
    sea = location.str.split(" - ", n=1).str[0].str.strip()
    return last_bracket.fillna(sea).fillna("Unknown")


def parse_afad_api(text: str) -> pd.DataFrame:
    """One AFAD API download (JSON) -> unified columns."""
    events = json.loads(text) if text.strip() else []
    raw = pd.DataFrame(events, columns=["eventID", "date", "latitude", "longitude", "depth",
                                        "magnitude", "type", "location", "country", "province"])
    return pd.DataFrame({
        "event_id": raw["eventID"].astype(str),
        "source": "AFAD",
        # The API gives UTC without a zone label (checked against USGS: no offset).
        "event_time_utc": pd.to_datetime(raw["date"], utc=True, errors="coerce"),
        "latitude": pd.to_numeric(raw["latitude"], errors="coerce"),
        "longitude": pd.to_numeric(raw["longitude"], errors="coerce"),
        "depth_km": pd.to_numeric(raw["depth"], errors="coerce"),
        "magnitude": pd.to_numeric(raw["magnitude"], errors="coerce"),
        "magnitude_type": raw["type"].str.lower(),
        "place": raw["location"],
        "region": afad_region(raw),
    })


def parse_afad_export(text: str) -> pd.DataFrame:
    """One AFAD website export (CSV) -> unified columns.

    Note the export's column order: Longitude comes before Latitude.
    """
    raw = pd.read_csv(io.StringIO(text), dtype=str)
    return pd.DataFrame({
        "event_id": raw["EventID"],
        "source": "AFAD",
        # Exported with the website's UTC switch on (checked against USGS: no
        # offset in any of the files). Format is day/month/year.
        "event_time_utc": pd.to_datetime(raw["Date"], format="%d/%m/%Y %H:%M:%S",
                                         errors="coerce").dt.tz_localize("UTC"),
        "latitude": pd.to_numeric(raw["Latitude"], errors="coerce"),
        "longitude": pd.to_numeric(raw["Longitude"], errors="coerce"),
        "depth_km": pd.to_numeric(raw["Depth"], errors="coerce"),
        "magnitude": pd.to_numeric(raw["Magnitude"], errors="coerce"),
        "magnitude_type": raw["Type"].str.lower(),  # exports mix "ML" and "Ml"
        "place": raw["Location"],
        "region": afad_region_from_location(raw["Location"]),
    })


def transform_afad(downloads: list) -> dict:
    """Combine all AFAD downloads into {(year, month): DataFrame in the unified schema}.

    `downloads` is a list of (filename, text), oldest download first: where
    downloads overlap, the newest copy of an event wins.
    """
    frames = []
    for number, (filename, text) in enumerate(downloads):
        df = parse_afad_export(text) if filename.startswith("export_") else parse_afad_api(text)
        frames.append(df.assign(version=number))
    if not frames:
        return {}
    df = pd.concat(frames, ignore_index=True)

    # Magnitude exactly 0.0 is a placeholder (151 events in 2000-2019, and none
    # at all at 0.1-0.3), as in USGS. Keep the events, store magnitude as null.
    df.loc[df["magnitude"] == 0, "magnitude"] = None

    df = df.dropna(subset=["event_time_utc"])
    t = df["event_time_utc"]
    return {(int(y), int(m)): clean_month(group, int(y), int(m))
            for (y, m), group in df.groupby([t.dt.year, t.dt.month])}


def to_parquet_bytes(df: pd.DataFrame) -> bytes:
    table = pa.Table.from_pandas(df, schema=SCHEMA, preserve_index=False)
    buf = io.BytesIO()
    pq.write_table(table, buf, compression="snappy")
    return buf.getvalue()


def parse_month(s: str) -> tuple:
    d = dt.datetime.strptime(s, "%Y-%m")
    return (d.year, d.month)


def main() -> int:
    parser = argparse.ArgumentParser(description="Transform raw earthquake files in S3 into partitioned Parquet.")
    parser.add_argument("--source", choices=["usgs", "afad"], default="usgs")
    parser.add_argument("--start", type=parse_month, default=(2000, 1), help="first month, YYYY-MM")
    parser.add_argument("--end", type=parse_month, default=(9999, 12), help="last month, YYYY-MM")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    load_dotenv()
    bucket = os.environ.get("S3_BUCKET")
    region = os.environ.get("AWS_REGION")
    if not bucket or not region:
        log.error("Set S3_BUCKET and AWS_REGION (see .env.example)")
        return 1

    s3 = boto3.client("s3", region_name=region)
    curated_prefix = f"curated/{args.source}_events/"
    stats = {"months": 0, "empty_months": 0, "events": 0, "failed": 0}

    def write_month(year: int, month: int, df: pd.DataFrame) -> None:
        out_key = f"{curated_prefix}year={year}/month={month:02d}/part-0.parquet"
        if df.empty:
            # No events: make sure no old file is left behind for this month.
            s3.delete_object(Bucket=bucket, Key=out_key)
            stats["empty_months"] += 1
            log.info("%d-%02d: 0 events, no partition", year, month)
            return
        s3.put_object(Bucket=bucket, Key=out_key, Body=to_parquet_bytes(df))
        stats["months"] += 1
        stats["events"] += len(df)
        log.info("%d-%02d: %d events -> s3://%s/%s", year, month, len(df), bucket, out_key)

    def read(key: str) -> str:
        return s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode("utf-8-sig")  # -sig: drop a BOM

    if args.source == "usgs":
        raw_files = latest_in_s3(s3, bucket, "usgs")  # {events_YYYY-MM.csv: (ingest_date, etag, key)}
        if not raw_files:
            log.error("No raw files in s3://%s/raw/usgs/. Run etl/load.py first.", bucket)
            return 1
        for filename in sorted(raw_files):
            year, month = int(filename[7:11]), int(filename[12:14])  # events_YYYY-MM.csv
            if not (args.start <= (year, month) <= args.end):
                continue
            try:
                write_month(year, month, transform_usgs(read(raw_files[filename][2]), year, month))
            except Exception as exc:  # one bad month should not stop the run
                log.error("%d-%02d: FAILED: %s", year, month, exc)
                stats["failed"] += 1
    else:
        objects = sorted(raw_objects(s3, bucket, "afad"), key=lambda o: (o["ingest_date"], o["filename"]))
        if not objects:
            log.error("No raw files in s3://%s/raw/afad/. Run etl/load.py --source afad first.", bucket)
            return 1
        log.info("Reading %d AFAD raw files", len(objects))
        months = transform_afad([(o["filename"], read(o["key"])) for o in objects])
        for (year, month), df in sorted(months.items()):
            if not (args.start <= (year, month) <= args.end):
                continue
            try:
                write_month(year, month, df)
            except Exception as exc:
                log.error("%d-%02d: FAILED: %s", year, month, exc)
                stats["failed"] += 1

    log.info("Done: %s", stats)
    return 1 if stats["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
