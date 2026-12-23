"""Tests for etl/load.py: which raw files get uploaded to S3, and that raw/ is never overwritten.

S3 is moto's in-memory fake (the `s3` fixture in conftest.py).
"""

import datetime as dt
import hashlib

import pytest

import load
from conftest import BUCKET

TODAY = dt.date.today().isoformat()


def put(s3, key, body: bytes):
    s3.put_object(Bucket=BUCKET, Key=key, Body=body)


@pytest.mark.parametrize("key, ok", [
    ("raw/usgs/ingest_date=2026-12-07/events_2023-02.csv", True),
    ("raw/afad/ingest_date=2026-12-07/events_2026-12.json", True),
    ("raw/afad/ingest_date=2026-12-07/export_2000-01-01_2009-12-31.csv", True),
    ("raw/usgs/ingest_date=2026-12-07/events_2023-02.csv.part", False),  # unfinished download
    ("raw/usgs/events_2023-02.csv", False),                               # no ingest_date folder
    ("curated/usgs_events/year=2023/month=02/part-0.parquet", False),
])
def test_key_pattern(key, ok):
    assert bool(load.KEY_PATTERN.match(key)) == ok


def test_md5_matches_hashlib(tmp_path):
    f = tmp_path / "events_2023-02.csv"
    f.write_bytes(b"time,mag\n")
    assert load.md5_of(f) == hashlib.md5(b"time,mag\n").hexdigest()


def test_latest_in_s3_picks_the_newest_download_of_each_month(s3):
    put(s3, "raw/usgs/ingest_date=2026-12-01/events_2023-02.csv", b"old")
    put(s3, "raw/usgs/ingest_date=2026-12-07/events_2023-02.csv", b"new")
    put(s3, "raw/usgs/ingest_date=2026-12-01/events_2023-03.csv", b"march")
    put(s3, "raw/usgs/ingest_date=2026-12-07/notes.txt", b"ignored")

    latest = load.latest_in_s3(s3, BUCKET, "usgs")

    assert sorted(latest) == ["events_2023-02.csv", "events_2023-03.csv"]
    assert latest["events_2023-02.csv"][0] == "2026-12-07"
    assert latest["events_2023-02.csv"][1] == hashlib.md5(b"new").hexdigest()  # ETag = MD5


def test_plan_usgs_uploads_only_new_or_changed_months(s3, tmp_path):
    put(s3, "raw/usgs/ingest_date=2026-12-01/events_2023-01.csv", b"january")
    put(s3, "raw/usgs/ingest_date=2026-12-01/events_2023-02.csv", b"february")
    (tmp_path / "events_2023-01.csv").write_bytes(b"january")             # unchanged
    (tmp_path / "events_2023-02.csv").write_bytes(b"february, updated")   # changed
    (tmp_path / "events_2023-03.csv").write_bytes(b"march")               # new

    to_upload = load.plan_usgs(s3, BUCKET, tmp_path)

    assert [(p.name, key) for p, key in to_upload] == [
        ("events_2023-02.csv", f"raw/usgs/ingest_date={TODAY}/events_2023-02.csv"),
        ("events_2023-03.csv", f"raw/usgs/ingest_date={TODAY}/events_2023-03.csv"),
    ]


def test_plan_afad_never_overwrites_a_file_in_raw(s3, tmp_path, caplog):
    folder = tmp_path / "ingest_date=2026-12-07"
    folder.mkdir()
    (folder / "events_2026-11.json").write_bytes(b"[]")                    # already in S3, same
    (folder / "events_2026-12.json").write_bytes(b"[1]")                   # already in S3, different
    (folder / "export_2000-01-01_2009-12-31.csv").write_bytes(b"Date\n")   # not in S3 yet
    put(s3, "raw/afad/ingest_date=2026-12-07/events_2026-11.json", b"[]")
    put(s3, "raw/afad/ingest_date=2026-12-07/events_2026-12.json", b"[0]")

    to_upload = load.plan_afad(s3, BUCKET, tmp_path)

    assert [key for _, key in to_upload] == ["raw/afad/ingest_date=2026-12-07/export_2000-01-01_2009-12-31.csv"]
    assert "different content" in caplog.text
