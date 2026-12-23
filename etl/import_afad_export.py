"""Add AFAD catalog exports, downloaded by hand from the website, to data/raw/afad/.

AFAD has no bulk API for its history (the public API keeps only about 10
days), so the history was exported from the event catalog page
(https://deprem.afad.gov.tr/event-catalog) in 10-year pieces:
  - "Türkiye" selected as the country, specifications "Earthquake" / "Just Catalog"
  - the UTC switch ON, so times are in UTC like everything else
  - the CSV icon above the table

Usage:
    python etl/import_afad_export.py Downloads/data.csv Downloads/data_1.csv Downloads/data_2.csv Downloads/data_3.csv

Each file is checked (expected columns, readable day/month/year dates) and
copied unchanged to:
    data/raw/afad/ingest_date=YYYY-MM-DD/export_<first date>_<last date>.csv
Then `python etl/load.py --source afad` uploads it with the API downloads.
"""

import argparse
import datetime as dt
import logging
import shutil
import sys
from pathlib import Path

import pandas as pd

EXPECTED_COLUMNS = ["Date", "Longitude", "Latitude", "Depth", "Rms", "Type", "Magnitude", "Location", "EventID"]
DATE_FORMAT = "%d/%m/%Y %H:%M:%S"

log = logging.getLogger("import_afad_export")


def check_export(path: Path) -> tuple:
    """Return (rows, first time, last time), or raise ValueError if the file is not an AFAD export."""
    df = pd.read_csv(path, dtype=str, encoding="utf-8-sig")
    if list(df.columns) != EXPECTED_COLUMNS:
        raise ValueError(f"unexpected columns {list(df.columns)}, expected {EXPECTED_COLUMNS}")
    times = pd.to_datetime(df["Date"], format=DATE_FORMAT, errors="coerce")
    if times.isna().any():
        bad = df.loc[times.isna(), "Date"].head(3).tolist()
        raise ValueError(f"{times.isna().sum()} dates are not day/month/year, e.g. {bad}")
    if df.empty:
        raise ValueError("the file has no events")
    return len(df), times.min(), times.max()


def main() -> int:
    parser = argparse.ArgumentParser(description="Add AFAD website exports to data/raw/afad/.")
    parser.add_argument("files", nargs="+", type=Path, help="exported CSV files")
    parser.add_argument("--out", type=Path, default=Path("data/raw/afad"), help="raw AFAD folder")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ingest_dir = args.out / f"ingest_date={dt.date.today():%Y-%m-%d}"
    ingest_dir.mkdir(parents=True, exist_ok=True)

    failed = 0
    for path in args.files:
        try:
            rows, first, last = check_export(path)
        except (ValueError, OSError, pd.errors.ParserError) as exc:
            log.error("%s: NOT IMPORTED: %s", path, exc)
            failed += 1
            continue
        target = ingest_dir / f"export_{first:%Y-%m-%d}_{last:%Y-%m-%d}.csv"
        tmp = target.with_suffix(".csv.part")
        shutil.copyfile(path, tmp)  # byte-for-byte copy: raw data is never changed
        tmp.replace(target)
        log.info("%s: %d events, %s to %s -> %s", path, rows, first, last, target)

    log.info("Done. Remember: exports must be made with the website's UTC switch ON.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
