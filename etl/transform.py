"""Transform step: turn the raw files in S3 into clean, partitioned Parquet.

Usage:
    python etl/transform.py                                # USGS, all months
    python etl/transform.py --start 2023-02 --end 2023-02  # USGS, one month
    python etl/transform.py --source afad                  # AFAD, all months

Reads (never modifies):
    USGS: s3://<S3_BUCKET>/raw/usgs/ingest_date=<newest>/events_YYYY-MM.csv
    AFAD: s3://<S3_BUCKET>/raw/afad/ingest_date=<every one>/events_YYYY-MM.json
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
  download is read. AFAD's API only keeps about 10 days, so every download of
  a month is read and combined; where downloads overlap, the newest wins.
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

from load import all_in_s3, latest_in_s3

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
    """Province for events in Türkiye, country for events abroad, sea name for events at sea.

    AFAD's `province` is always the nearest Turkish province, even for events
    in Syria or Georgia, so for those the country is the better label. Sea
    events have no country; their `location` is the sea, e.g. "Ege Denizi".
    """
    region = raw["country"].where(raw["country"] != "Türkiye", raw["province"])
    return region.fillna(raw["location"]).fillna("Unknown")


def transform_afad(json_texts: list, year: int, month: int) -> pd.DataFrame:
    """Combine every download of one month of AFAD JSON into the unified schema.

    `json_texts` must be ordered oldest download first: where downloads
    overlap, the newest copy of an event wins.
    """
    frames = []
    for download_number, text in enumerate(json_texts):
        events = json.loads(text) if text.strip() else []
        if events:
            frame = pd.DataFrame(events)
            frame["version"] = download_number
            frames.append(frame)
    if not frames:
        return pd.DataFrame(columns=SCHEMA.names)
    raw = pd.concat(frames, ignore_index=True)

    df = pd.DataFrame({
        "event_id": raw["eventID"].astype(str),
        "source": "AFAD",
        # AFAD's API gives UTC without a zone label (checked against USGS: no offset).
        "event_time_utc": pd.to_datetime(raw["date"], utc=True, errors="coerce"),
        "latitude": pd.to_numeric(raw["latitude"], errors="coerce"),
        "longitude": pd.to_numeric(raw["longitude"], errors="coerce"),
        "depth_km": pd.to_numeric(raw["depth"], errors="coerce"),
        "magnitude": pd.to_numeric(raw["magnitude"], errors="coerce"),
        "magnitude_type": raw["type"].str.lower(),
        "place": raw["location"],
        "region": afad_region(raw),
        "version": raw["version"],
    })
    return clean_month(df, year, month)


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
    # {events_YYYY-MM.csv/json: [raw keys to read]}
    if args.source == "usgs":
        raw_files = {name: [v[2]] for name, v in latest_in_s3(s3, bucket, "usgs").items()}
    else:
        raw_files = all_in_s3(s3, bucket, "afad")
    if not raw_files:
        log.error("No raw files in s3://%s/raw/%s/. Run etl/load.py first.", bucket, args.source)
        return 1
    curated_prefix = f"curated/{args.source}_events/"

    stats = {"months": 0, "empty_months": 0, "events": 0, "failed": 0}
    for filename in sorted(raw_files):
        year, month = int(filename[7:11]), int(filename[12:14])  # events_YYYY-MM.csv
        if not (args.start <= (year, month) <= args.end):
            continue
        out_key = f"{curated_prefix}year={year}/month={month:02d}/part-0.parquet"
        try:
            bodies = [s3.get_object(Bucket=bucket, Key=k)["Body"].read().decode("utf-8")
                      for k in raw_files[filename]]
            if args.source == "usgs":
                df = transform_usgs(bodies[0], year, month)
            else:
                df = transform_afad(bodies, year, month)
            if df.empty:
                # No events: make sure no old file is left behind for this month.
                s3.delete_object(Bucket=bucket, Key=out_key)
                stats["empty_months"] += 1
                log.info("%d-%02d: 0 events, no partition", year, month)
                continue
            s3.put_object(Bucket=bucket, Key=out_key, Body=to_parquet_bytes(df))
            stats["months"] += 1
            stats["events"] += len(df)
            log.info("%d-%02d: %d events -> s3://%s/%s", year, month, len(df), bucket, out_key)
        except Exception as exc:  # one bad month should not stop the run
            log.error("%d-%02d: FAILED: %s", year, month, exc)
            stats["failed"] += 1

    log.info("Done: %s", stats)
    return 1 if stats["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
