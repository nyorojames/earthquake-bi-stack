"""Load step: upload the raw files from data/raw/ to S3.

Usage:
    python etl/load.py --dry-run                # USGS: show what would be uploaded
    python etl/load.py                          # USGS: upload
    python etl/load.py --source afad --dry-run  # AFAD: show what would be uploaded
    python etl/load.py --source afad            # AFAD: upload

S3 layout:
    s3://<S3_BUCKET>/raw/usgs/ingest_date=YYYY-MM-DD/events_YYYY-MM.csv
    s3://<S3_BUCKET>/raw/afad/ingest_date=YYYY-MM-DD/events_YYYY-MM.json            (API)
    s3://<S3_BUCKET>/raw/afad/ingest_date=YYYY-MM-DD/export_<first>_<last>.csv      (website export)

Configuration comes from environment variables (or a local .env file):
    AWS_REGION, S3_BUCKET
AWS credentials come from `aws configure` (never from this repo).

Design choices:
- raw/ is append-only. Files are never changed or deleted there, so S3 keeps
  the history of what each API returned and when.
- USGS: every download contains a month's full history, so only months whose
  content changed are uploaded (MD5 checksum compared with the newest copy in
  S3), into a folder named after today's date. transform.py reads the newest
  copy of each month.
- AFAD: the API only keeps about 10 days and the website exports are
  10-year pieces, so every file is a partial snapshot and all of them are
  kept. Local files already sit in their ingest_date= folder (made by
  extract_afad.py or import_afad_export.py) and are uploaded to the same
  path. A file already in S3 is never overwritten. transform.py combines them.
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

KEY_PATTERN = re.compile(
    r"^raw/(usgs|afad)/ingest_date=(\d{4}-\d{2}-\d{2})/"
    r"(events_\d{4}-\d{2}\.(?:csv|json)|export_\d{4}-\d{2}-\d{2}_\d{4}-\d{2}-\d{2}\.csv)$"
)
AFAD_LOCAL_PATTERNS = ["ingest_date=*/events_*.json", "ingest_date=*/export_*.csv"]

log = logging.getLogger("load")


def md5_of(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def raw_objects(s3, bucket: str, source: str) -> list:
    """List raw files of one source in S3 as dicts with key, ingest_date, filename, etag."""
    found = []
    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket, Prefix=f"raw/{source}/"):
        for obj in page.get("Contents", []):
            match = KEY_PATTERN.match(obj["Key"])
            if match and match.group(1) == source:
                found.append({
                    "key": obj["Key"],
                    "ingest_date": match.group(2),
                    "filename": match.group(3),
                    "etag": obj["ETag"].strip('"'),  # equals the MD5 for one-piece uploads
                })
    return found


def latest_in_s3(s3, bucket: str, source: str = "usgs") -> dict:
    """{filename: (ingest_date, etag, key)} for the newest copy of each month. Used for USGS."""
    latest = {}
    for obj in raw_objects(s3, bucket, source):
        name = obj["filename"]
        if name not in latest or obj["ingest_date"] > latest[name][0]:
            latest[name] = (obj["ingest_date"], obj["etag"], obj["key"])
    return latest


def plan_usgs(s3, bucket: str, src: Path) -> list:
    """(local path, key) pairs to upload: months whose newest S3 copy differs from the local file."""
    already = latest_in_s3(s3, bucket, "usgs")
    ingest_date = dt.date.today().isoformat()
    to_upload = []
    for path in sorted(src.glob("events_*.csv")):
        previous = already.get(path.name)
        if previous and previous[1] == md5_of(path):
            continue
        to_upload.append((path, f"raw/usgs/ingest_date={ingest_date}/{path.name}"))
    return to_upload


def afad_local_files(src: Path) -> list:
    return sorted(p for pattern in AFAD_LOCAL_PATTERNS for p in src.glob(pattern))


def plan_afad(s3, bucket: str, src: Path) -> list:
    """(local path, key) pairs to upload: snapshot files not yet in S3."""
    existing = {o["key"]: o["etag"] for o in raw_objects(s3, bucket, "afad")}
    to_upload = []
    for path in afad_local_files(src):
        key = f"raw/afad/{path.parent.name}/{path.name}"
        if key not in existing:
            to_upload.append((path, key))
        elif existing[key] != md5_of(path):
            # Same day, different content (extract_afad.py was run twice that day).
            log.warning("%s is already in S3 with different content. raw/ is never "
                        "overwritten, so it is skipped. Run it again on another day.", key)
    return to_upload


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload raw earthquake files to S3.")
    parser.add_argument("--source", choices=["usgs", "afad"], default="usgs")
    parser.add_argument("--src", type=Path, help="local folder (default: data/raw/<source>)")
    parser.add_argument("--dry-run", action="store_true", help="only print what would be uploaded")
    args = parser.parse_args()
    src = args.src or Path("data/raw") / args.source

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    load_dotenv()  # reads .env in the current folder, if there is one

    bucket = os.environ.get("S3_BUCKET")
    region = os.environ.get("AWS_REGION")
    if not bucket or not region:
        log.error("Set S3_BUCKET and AWS_REGION (see .env.example)")
        return 1

    local_files = list(src.glob("events_*.csv")) if args.source == "usgs" else afad_local_files(src)
    if not local_files:
        script = "extract.py" if args.source == "usgs" else "extract_afad.py or import_afad_export.py"
        log.error("No raw files in %s. Run etl/%s first.", src, script)
        return 1

    s3 = boto3.client("s3", region_name=region)
    to_upload = plan_usgs(s3, bucket, src) if args.source == "usgs" else plan_afad(s3, bucket, src)

    for path, key in to_upload:
        content_type = "application/json" if path.suffix == ".json" else "text/csv"
        if args.dry_run:
            log.info("would upload %s -> s3://%s/%s", path, bucket, key)
        else:
            # One-piece upload (not upload_file, which splits files over 8 MB into
            # parts): only then is the S3 ETag the file's MD5, which the
            # "unchanged" check relies on. Our files are at most a few tens of MB.
            s3.put_object(Bucket=bucket, Key=key, Body=path.read_bytes(), ContentType=content_type)
            log.info("uploaded %s -> s3://%s/%s", path, bucket, key)

    stats = {"uploaded": len(to_upload), "unchanged": len(local_files) - len(to_upload)}
    if args.dry_run:
        log.info("Dry run, nothing uploaded. Would upload %d, unchanged %d", stats["uploaded"], stats["unchanged"])
    else:
        log.info("Done: %s", stats)
    return 0


if __name__ == "__main__":
    sys.exit(main())
