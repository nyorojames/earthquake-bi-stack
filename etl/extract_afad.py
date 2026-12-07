"""Extract step for AFAD: download recent Türkiye earthquakes from AFAD's public API.

Usage:
    python etl/extract_afad.py            # everything the API has (about the last 10 days)
    python etl/extract_afad.py --days 3   # only the last 3 days

Output:
    data/raw/afad/ingest_date=YYYY-MM-DD/events_YYYY-MM.json   (exactly what the API returned)

Data: AFAD (Disaster and Emergency Management Authority) - Turkish Earthquake
Data Center System. AFAD's terms ask that the source is credited wherever the
data is used.

What we found when checking the API (December 2026):
- The old endpoint POST /EventData/GetEventsByFilter now needs a browser login
  session (HTTP 401 "session_required"), so it is not used.
- The public API below works without a key, but it only serves roughly the last
  10 days. Older dates return an empty list.
- Times are UTC. AFAD events matched USGS events within 2 seconds with no
  offset, so no conversion from Turkish local time is needed.

Because the API only keeps about 10 days, each run is saved in its own
ingest_date= folder and nothing is overwritten. The history (2000 onwards)
comes from website exports instead (see import_afad_export.py); this script
keeps the most recent days up to date. transform.py combines all of them and
removes the overlap.
"""

import argparse
import datetime as dt
import logging
import sys
import time
from pathlib import Path

from extract import PAUSE_BETWEEN_REQUESTS, TURKEY_BBOX, get_with_retry, month_starts, next_month

API_URL = "https://servisnet.afad.gov.tr/apigateway/deprem/apiv2/event/filter"

# Same area as the USGS download; AFAD calls the parameters minlat/maxlat/minlon/maxlon.
AFAD_BBOX = {
    "minlat": TURKEY_BBOX["minlatitude"],
    "maxlat": TURKEY_BBOX["maxlatitude"],
    "minlon": TURKEY_BBOX["minlongitude"],
    "maxlon": TURKEY_BBOX["maxlongitude"],
}

log = logging.getLogger("extract_afad")


def fetch_window(start: dt.datetime, end: dt.datetime) -> tuple:
    """Return (response text, parsed list of events) for one time window."""
    params = {"start": start.isoformat(), "end": end.isoformat(), "format": "json", **AFAD_BBOX}
    resp = get_with_retry(API_URL, params)
    events = resp.json() if resp.text.strip() else []
    if not isinstance(events, list):
        raise RuntimeError(f"Unexpected response from AFAD: {resp.text[:300]}")
    return resp.text, events


def main() -> int:
    parser = argparse.ArgumentParser(description="Download recent Türkiye earthquakes from AFAD.")
    parser.add_argument("--days", type=int, default=14,
                        help="how many days back to ask for (default 14; the API keeps about 10)")
    parser.add_argument("--out", type=Path, default=Path("data/raw/afad"), help="output folder")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, microsecond=0)
    start = now - dt.timedelta(days=args.days)
    ingest_dir = args.out / f"ingest_date={now:%Y-%m-%d}"
    ingest_dir.mkdir(parents=True, exist_ok=True)

    total, failed = 0, 0
    # One request per calendar month, so each file holds one month (like USGS).
    for month in month_starts(start.date(), now.date()):
        w_start, w_end = max(month, start), min(next_month(month), now)
        try:
            text, events = fetch_window(w_start, w_end)
        except Exception as exc:
            log.error("%s: FAILED: %s", f"{month:%Y-%m}", exc)
            failed += 1
            continue
        time.sleep(PAUSE_BETWEEN_REQUESTS)

        if not events:
            log.info("%s: 0 events (%s to %s)", f"{month:%Y-%m}", w_start, w_end)
            continue
        out_file = ingest_dir / f"events_{month:%Y-%m}.json"
        tmp = out_file.with_suffix(".json.part")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(out_file)  # atomic rename, as in extract.py
        dates = sorted(e["date"] for e in events)
        log.info("%s: %d events, %s to %s -> %s", f"{month:%Y-%m}", len(events), dates[0], dates[-1], out_file)
        total += len(events)

    log.info("Done: %d events, %d failed months", total, failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
