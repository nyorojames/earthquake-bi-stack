"""Shared test helpers: a fake S3 bucket and small sample files.

No test talks to real AWS or to the real USGS/AFAD APIs. S3 is replaced by
moto, which keeps a fake S3 in memory, and HTTP calls are replaced by fakes
inside the tests that need them.
"""

import boto3
import pytest
from moto import mock_aws

BUCKET = "test-bucket"
REGION = "eu-north-1"


@pytest.fixture
def s3(monkeypatch):
    """An empty, fake S3 bucket. Everything is thrown away after the test."""
    # Fake credentials, so boto3 can never pick up the real ones from `aws configure`.
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", REGION)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        client.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION})
        yield client


# ---------------------------------------------------------------------------
# Sample raw files, in the same format the real sources use
# ---------------------------------------------------------------------------

USGS_HEADER = "time,latitude,longitude,depth,mag,magType,id,updated,place,type"


def usgs_csv(*rows: str) -> str:
    """A USGS CSV download with the given data rows (only the columns transform.py reads)."""
    return "\n".join([USGS_HEADER, *rows]) + "\n"


AFAD_EXPORT_HEADER = "Date,Longitude,Latitude,Depth,Rms,Type,Magnitude,Location,EventID"


def afad_export_csv(*rows: str) -> str:
    """An AFAD website export. Note: Longitude before Latitude, dates as day/month/year."""
    return "\n".join([AFAD_EXPORT_HEADER, *rows]) + "\n"
