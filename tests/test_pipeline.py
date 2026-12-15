"""End-to-end test: local raw files -> load.py -> fake S3 -> transform.py -> curated Parquet.

Runs the real main() of each script, in the documented order, against moto's
fake S3. Checks the promises the design makes:
  - every month lands in its own year=/month= partition
  - USGS events get the province of the nearest AFAD event, and their place names repaired
  - running everything a second time changes nothing (idempotent, no duplicates)
  - transform.py never changes raw/
"""

import io
import json
import sys

import pandas as pd
import pytest

import load
import transform
from conftest import BUCKET, REGION, afad_export_csv, usgs_csv

AFAD_EXPORT = afad_export_csv(
    "06/02/2023 01:17:32,37.0433,37.2256,8.6,0.6,Mw,7.7,Pazarcık (Kahramanmaraş),550231",
    "06/02/2023 10:24:47,37.2390,38.0814,7.0,0.6,Mw,7.6,Elbistan (Kahramanmaraş),550409",
    "20/02/2023 17:04:29,36.0225,36.0368,21.7,0.5,Mw,6.4,Defne (Hatay),552711",
    "15/03/2023 08:00:00,37.8800,38.0900,6.0,0.4,ML,3.2,Doğanşehir (Malatya),560001",
)
AFAD_API = [{"eventID": 690001, "date": "2026-12-01T10:00:00", "latitude": "38.1", "longitude": "27.2",
             "depth": "7.0", "magnitude": "2.4", "type": "ML", "location": "Seferihisar (İzmir)",
             "country": "Türkiye", "province": "İzmir"}]
USGS_FEB = usgs_csv(
    '2023-02-06T01:17:34.000Z,37.2256,37.0143,10.0,7.8,mww,us6000jllz,2023-03-01T00:00:00.000Z,"Pazarcik earthquake, Kahramanmaras earthquake sequence",earthquake',
    '2023-02-20T17:04:30.000Z,36.1090,36.0170,16.0,6.3,mww,us6000jrh4,2023-03-01T00:00:00.000Z,"1 km SSW of Uzunba?, Turkey",earthquake',
)
USGS_MAR = usgs_csv(
    '2023-03-15T08:00:01.000Z,38.1000,37.8900,8.0,3.3,mb,us7000aaaa,2023-03-16T00:00:00.000Z,"9 km WSW of Do?an?ehir, Turkey",earthquake',
)


@pytest.fixture
def data_dir(tmp_path):
    """data/raw/ as extract.py, extract_afad.py and import_afad_export.py leave it."""
    afad = tmp_path / "afad" / "ingest_date=2026-12-07"
    afad.mkdir(parents=True)
    (afad / "export_2023-02-06_2023-03-15.csv").write_text(AFAD_EXPORT, encoding="utf-8-sig")
    (afad / "events_2026-12.json").write_text(json.dumps(AFAD_API))
    usgs = tmp_path / "usgs"
    usgs.mkdir()
    (usgs / "events_2023-02.csv").write_text(USGS_FEB)
    (usgs / "events_2023-03.csv").write_text(USGS_MAR)
    return tmp_path


def run(monkeypatch, module, *args):
    """Run a script's main() as if called from the command line."""
    monkeypatch.setattr(sys, "argv", [module.__name__ + ".py", *args])
    assert module.main() == 0


def run_pipeline(monkeypatch, data_dir):
    run(monkeypatch, load, "--source", "afad", "--src", str(data_dir / "afad"))
    run(monkeypatch, load, "--source", "usgs", "--src", str(data_dir / "usgs"))
    run(monkeypatch, transform, "--source", "afad")
    run(monkeypatch, transform, "--source", "usgs")


def snapshot(s3, prefix):
    """{key: ETag} of everything under a prefix (the ETag changes whenever the content does)."""
    objects = s3.list_objects_v2(Bucket=BUCKET, Prefix=prefix).get("Contents", [])
    return {o["Key"]: o["ETag"] for o in objects}


def read_parquet(s3, key):
    return pd.read_parquet(io.BytesIO(s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()))


@pytest.fixture
def pipeline_env(s3, monkeypatch):
    monkeypatch.setenv("S3_BUCKET", BUCKET)
    monkeypatch.setenv("AWS_REGION", REGION)
    # Do not read a local .env: the test must never pick up the real bucket.
    monkeypatch.setattr(load, "load_dotenv", lambda: None)
    monkeypatch.setattr(transform, "load_dotenv", lambda: None)
    return s3


def test_full_pipeline(pipeline_env, monkeypatch, data_dir):
    s3 = pipeline_env
    run_pipeline(monkeypatch, data_dir)

    assert sorted(snapshot(s3, "curated/")) == [
        "curated/afad_events/year=2023/month=02/part-0.parquet",
        "curated/afad_events/year=2023/month=03/part-0.parquet",
        "curated/afad_events/year=2026/month=12/part-0.parquet",
        "curated/usgs_events/year=2023/month=02/part-0.parquet",
        "curated/usgs_events/year=2023/month=03/part-0.parquet",
    ]

    feb = read_parquet(s3, "curated/usgs_events/year=2023/month=02/part-0.parquet").set_index("event_id")
    # The USGS place name has no province; the nearest AFAD event (1 km away) gives it.
    assert feb.loc["us6000jllz", "region"] == "Kahramanmaraş"
    assert feb.loc["us6000jrh4", "region"] == "Hatay"
    mar = read_parquet(s3, "curated/usgs_events/year=2023/month=03/part-0.parquet")
    assert mar["place"].tolist() == ["9 km WSW of Doğanşehir, Turkey"]
    assert mar["region"].tolist() == ["Malatya"]


def test_running_twice_changes_nothing(pipeline_env, monkeypatch, data_dir):
    s3 = pipeline_env
    run_pipeline(monkeypatch, data_dir)
    raw_before, curated_before = snapshot(s3, "raw/"), snapshot(s3, "curated/")

    run_pipeline(monkeypatch, data_dir)

    assert snapshot(s3, "raw/") == raw_before          # nothing uploaded twice
    assert snapshot(s3, "curated/") == curated_before  # same files, same content
    afad_feb = read_parquet(s3, "curated/afad_events/year=2023/month=02/part-0.parquet")
    assert afad_feb["event_id"].is_unique


def test_transform_never_changes_raw(pipeline_env, monkeypatch, data_dir):
    s3 = pipeline_env
    run(monkeypatch, load, "--source", "afad", "--src", str(data_dir / "afad"))
    run(monkeypatch, load, "--source", "usgs", "--src", str(data_dir / "usgs"))
    raw_before = snapshot(s3, "raw/")

    run(monkeypatch, transform, "--source", "afad")
    run(monkeypatch, transform, "--source", "usgs")

    assert snapshot(s3, "raw/") == raw_before
