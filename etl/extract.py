"""Extract step: download Türkiye earthquakes from the USGS API, one CSV per month.

Usage:
    python etl/extract.py --start 2023-02 --end 2023-02   # one month (test)
    python etl/extract.py                                 # full history, 2000-01 to now

Output:
    data/raw/usgs/events_YYYY-MM.csv   (exactly what the API returned, untouched)

Design choices (explained in the report / video):
- Monthly windows: USGS refuses queries that match more than 20,000 events
  (HTTP 400). One month of Türkiye data is normally far below that. If a month
  is ever bigger (e.g. after a large quake), the window is split in half until
  every piece fits, and the pieces are joined back into one monthly file.
- Retries: network errors, HTTP 429 and 5xx are retried with exponential
  backoff. HTTP 400 is a bad request and is not retried.
- Skip finished months: if a month's file already exists it is not downloaded
  again, so a crashed run can simply be restarted. The current month is still
  in progress, so it is always re-downloaded.
- Atomic writes: data goes to a .part file first and is renamed only when the
  download is complete, so a crash never leaves a half-written CSV that would
  be mistaken for a finished month.
"""

import argparse
import datetime as dt
import logging
import sys
import time
from pathlib import Path

import requests

API_URL = "https://earthquake.usgs.gov/fdsnws/event/1"
MAX_EVENTS_PER_QUERY = 20_000

# Türkiye bounding box (approximate)
TURKEY_BBOX = {
    "minlatitude": 35.5,
    "maxlatitude": 42.5,
    "minlongitude": 25.5,
    "maxlongitude": 45.0,
}

MAX_RETRIES = 5
TIMEOUT_SECONDS = 60
PAUSE_BETWEEN_REQUESTS = 1.0  # be polite to the free public API

log = logging.getLogger("extract")


# ---------------------------------------------------------------------------
# HTTP with retries
# ---------------------------------------------------------------------------

def get_with_retry(url: str, params: dict) -> requests.Response:
    """GET a URL, retrying temporary failures with exponential backoff (2, 4, 8, ... s)."""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = requests.get(url, params=params, timeout=TIMEOUT_SECONDS)
            if resp.status_code in (200, 204):
                return resp
            if resp.status_code == 429 or resp.status_code >= 500:
                reason = f"HTTP {resp.status_code}"
            else:
                # 400 and other client errors will not fix themselves: fail now.
                raise RuntimeError(
                    f"USGS rejected the request (HTTP {resp.status_code}): {resp.text[:300]}"
                )
        except (requests.ConnectionError, requests.Timeout) as exc:
            reason = type(exc).__name__

        if attempt == MAX_RETRIES:
            raise RuntimeError(f"Giving up after {MAX_RETRIES} attempts ({reason})")
        wait = 2 ** attempt
        log.warning("  %s, retrying in %ss (attempt %d/%d)", reason, wait, attempt, MAX_RETRIES)
        time.sleep(wait)


# ---------------------------------------------------------------------------
# USGS queries
# ---------------------------------------------------------------------------

def window_params(start: dt.datetime, end: dt.datetime) -> dict:
    return {
        "starttime": start.isoformat(),  # USGS treats times without a zone as UTC
        "endtime": end.isoformat(),
        "orderby": "time-asc",
        **TURKEY_BBOX,
    }


def count_events(start: dt.datetime, end: dt.datetime) -> int:
    resp = get_with_retry(f"{API_URL}/count", window_params(start, end))
    return int(resp.text.strip())


def fetch_csv(start: dt.datetime, end: dt.datetime) -> str:
    """Return the CSV text for [start, end], splitting the window if it exceeds the 20k limit."""
    n = count_events(start, end)
    time.sleep(PAUSE_BETWEEN_REQUESTS)

    if n > MAX_EVENTS_PER_QUERY:
        middle = start + (end - start) / 2
        log.info("  %d events in %s..%s is over the limit, splitting", n, start, end)
        first = fetch_csv(start, middle)
        second = fetch_csv(middle, end)
        return join_csv(first, second)

    if n == 0:
        return ""

    resp = get_with_retry(f"{API_URL}/query", {"format": "csv", **window_params(start, end)})
    time.sleep(PAUSE_BETWEEN_REQUESTS)
    return resp.text


def join_csv(a: str, b: str) -> str:
    """Concatenate two CSV texts that share a header, keeping a single header."""
    if not a:
        return b
    if not b:
        return a
    b_rows = b.split("\n", 1)[1] if "\n" in b else ""
    return a.rstrip("\n") + "\n" + b_rows


# ---------------------------------------------------------------------------
# Month loop
# ---------------------------------------------------------------------------

def month_starts(first: dt.date, last: dt.date):
    """Yield the first day of every month from `first` to `last` (inclusive)."""
    y, m = first.year, first.month
    while (y, m) <= (last.year, last.month):
        yield dt.datetime(y, m, 1)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def next_month(d: dt.datetime) -> dt.datetime:
    return dt.datetime(d.year + 1, 1, 1) if d.month == 12 else dt.datetime(d.year, d.month + 1, 1)


def download_month(month: dt.datetime, out_dir: Path, force: bool) -> str:
    """Download one month. Returns 'skipped', 'downloaded' or 'empty'."""
    out_file = out_dir / f"events_{month:%Y-%m}.csv"
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    is_current_month = (month.year, month.month) == (now.year, now.month)

    if out_file.exists() and not force and not is_current_month:
        return "skipped"

    end = min(next_month(month), now)
    text = fetch_csv(month, end)

    tmp = out_file.with_suffix(".csv.part")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(out_file)  # atomic rename: the file only "exists" once complete

    rows = max(text.count("\n") - 1, 0) if text else 0
    log.info("%s: %d events -> %s", f"{month:%Y-%m}", rows, out_file)
    return "downloaded" if rows else "empty"


def parse_month(s: str) -> dt.date:
    return dt.datetime.strptime(s, "%Y-%m").date()


def main() -> int:
    today = dt.date.today()
    parser = argparse.ArgumentParser(description="Download Türkiye earthquakes from USGS, month by month.")
    parser.add_argument("--start", type=parse_month, default=parse_month("2000-01"), help="first month, YYYY-MM")
    parser.add_argument("--end", type=parse_month, default=today, help="last month, YYYY-MM (default: this month)")
    parser.add_argument("--out", type=Path, default=Path("data/raw/usgs"), help="output folder")
    parser.add_argument("--force", action="store_true", help="re-download months that already exist")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args.out.mkdir(parents=True, exist_ok=True)

    stats = {"downloaded": 0, "empty": 0, "skipped": 0, "failed": 0}
    for month in month_starts(args.start, args.end):
        try:
            stats[download_month(month, args.out, args.force)] += 1
        except Exception as exc:  # one bad month should not stop the whole run
            log.error("%s: FAILED: %s", f"{month:%Y-%m}", exc)
            stats["failed"] += 1

    log.info("Done: %s", stats)
    return 1 if stats["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
