"""Load step: upload the raw USGS CSVs from data/raw/usgs/ to S3.

Usage:
    python etl/load.py --dry-run   # show what would be uploaded, touch nothing
    python etl/load.py             # upload

S3 layout:
    s3://<S3_BUCKET>/raw/usgs/ingest_date=YYYY-MM-DD/events_YYYY-MM.csv

Configuration comes from environment variables (or a local .env file):
    AWS_REGION, S3_BUCKET
AWS credentials come from `aws configure` (never from this repo).

Design choices:
- raw/ is append-only. Files are never changed or deleted there. A new
  download of a month goes into a new ingest_date= folder, so S3 keeps the
  history of what the API returned and when. The transform step reads the
  newest ingest_date for each month.
- No duplicate uploads. Before uploading, the script lists what is already in
  raw/usgs/. If the newest copy of a month has the same content (same MD5
  checksum) as the local file, the month is skipped. So re-running is cheap,
  and only new or changed months (usually just the current one) are uploaded.
"""

import argparse
import datetime as dt
import hashlib
import logging
import os
import re
import sys
from pathlib import Path

import boto3
from dotenv import load_dotenv

RAW_PREFIX = "raw/usgs/"
KEY_PATTERN = re.compile(r"^raw/usgs/ingest_date=(\d{4}-\d{2}-\d{2})/(events_\d{4}-\d{2}\.csv)$")

log = logging.getLogger("load")


def md5_of(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def latest_in_s3(s3, bucket: str) -> dict:
    """Return {filename: (ingest_date, etag, key)} for the newest copy of each month in raw/usgs/.

    Also used by transform.py to find which raw file to read for each month.
    """
    latest = {}
    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket, Prefix=RAW_PREFIX):
        for obj in page.get("Contents", []):
            match = KEY_PATTERN.match(obj["Key"])
            if not match:
                continue
            ingest_date, filename = match.groups()
            etag = obj["ETag"].strip('"')
            if filename not in latest or ingest_date > latest[filename][0]:
                latest[filename] = (ingest_date, etag, obj["Key"])
    return latest


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload raw USGS CSVs to S3.")
    parser.add_argument("--src", type=Path, default=Path("data/raw/usgs"), help="local folder with events_YYYY-MM.csv")
    parser.add_argument("--dry-run", action="store_true", help="only print what would be uploaded")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    load_dotenv()  # reads .env in the current folder, if there is one

    bucket = os.environ.get("S3_BUCKET")
    region = os.environ.get("AWS_REGION")
    if not bucket or not region:
        log.error("Set S3_BUCKET and AWS_REGION (see .env.example)")
        return 1

    files = sorted(args.src.glob("events_*.csv"))
    if not files:
        log.error("No events_*.csv files in %s. Run etl/extract.py first.", args.src)
        return 1

    s3 = boto3.client("s3", region_name=region)
    already = latest_in_s3(s3, bucket)
    ingest_date = dt.date.today().isoformat()

    stats = {"uploaded": 0, "unchanged": 0}
    for path in files:
        # S3's ETag equals the file's MD5 for simple uploads with default encryption.
        previous = already.get(path.name)
        if previous and previous[1] == md5_of(path):
            stats["unchanged"] += 1
            continue

        key = f"{RAW_PREFIX}ingest_date={ingest_date}/{path.name}"
        if args.dry_run:
            log.info("would upload %s -> s3://%s/%s", path, bucket, key)
        else:
            s3.upload_file(str(path), bucket, key, ExtraArgs={"ContentType": "text/csv"})
            log.info("uploaded %s -> s3://%s/%s", path, bucket, key)
        stats["uploaded"] += 1

    if args.dry_run:
        log.info("Dry run, nothing uploaded. Would upload %d, unchanged %d", stats["uploaded"], stats["unchanged"])
    else:
        log.info("Done: %s", stats)
    return 0


if __name__ == "__main__":
    sys.exit(main())
