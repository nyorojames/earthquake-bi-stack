"""Tests for etl/extract.py: month windows, retries, the 20,000-event split, safe file writes.

The USGS API is never called: requests.get, time.sleep and the count/fetch
functions are replaced with fakes, so the tests are fast and work offline.
"""

import datetime as dt

import pytest
import requests

import extract


class FakeResponse:
    def __init__(self, status_code, text=""):
        self.status_code = status_code
        self.text = text


@pytest.fixture
def no_sleep(monkeypatch):
    """Record the waits instead of sleeping, so retry tests run instantly."""
    waits = []
    monkeypatch.setattr(extract.time, "sleep", waits.append)
    return waits


def fake_get(monkeypatch, outcomes):
    """Make requests.get return (or raise) the given outcomes in order. Returns the call log."""
    calls = []

    def get(url, params, timeout):
        calls.append(url)
        outcome = outcomes[len(calls) - 1]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(extract.requests, "get", get)
    return calls


# ---------------------------------------------------------------------------
# Month windows
# ---------------------------------------------------------------------------

def test_month_starts_crosses_the_year_boundary():
    months = list(extract.month_starts(dt.date(2022, 11, 15), dt.date(2023, 2, 1)))
    assert months == [dt.datetime(2022, 11, 1), dt.datetime(2022, 12, 1),
                      dt.datetime(2023, 1, 1), dt.datetime(2023, 2, 1)]


def test_next_month_after_december_is_january():
    assert extract.next_month(dt.datetime(2023, 12, 1)) == dt.datetime(2024, 1, 1)
    assert extract.next_month(dt.datetime(2023, 2, 1)) == dt.datetime(2023, 3, 1)


# ---------------------------------------------------------------------------
# Retries
# ---------------------------------------------------------------------------

def test_retry_recovers_from_temporary_server_errors(monkeypatch, no_sleep):
    calls = fake_get(monkeypatch, [FakeResponse(503), FakeResponse(429), FakeResponse(200, "ok")])
    resp = extract.get_with_retry("https://example/query", {})
    assert resp.text == "ok"
    assert len(calls) == 3
    assert no_sleep == [2, 4]  # exponential backoff


def test_retry_recovers_from_a_dropped_connection(monkeypatch, no_sleep):
    fake_get(monkeypatch, [requests.ConnectionError("reset"), FakeResponse(200, "ok")])
    assert extract.get_with_retry("https://example/query", {}).text == "ok"


def test_bad_request_fails_at_once_without_retrying(monkeypatch, no_sleep):
    calls = fake_get(monkeypatch, [FakeResponse(400, "too many events")])
    with pytest.raises(RuntimeError, match="HTTP 400"):
        extract.get_with_retry("https://example/query", {})
    assert len(calls) == 1
    assert no_sleep == []


def test_retry_gives_up_after_max_attempts(monkeypatch, no_sleep):
    calls = fake_get(monkeypatch, [FakeResponse(503)] * extract.MAX_RETRIES)
    with pytest.raises(RuntimeError, match="Giving up after 5 attempts"):
        extract.get_with_retry("https://example/query", {})
    assert len(calls) == 5
    assert no_sleep == [2, 4, 8, 16]


# ---------------------------------------------------------------------------
# The 20,000-event limit
# ---------------------------------------------------------------------------

def test_join_csv_keeps_one_header():
    a = "time,mag\n2023-02-01,4.0\n"
    b = "time,mag\n2023-02-20,5.0\n"
    assert extract.join_csv(a, b) == "time,mag\n2023-02-01,4.0\n2023-02-20,5.0\n"
    assert extract.join_csv("", b) == b
    assert extract.join_csv(a, "") == a


def test_window_over_the_limit_is_split_in_half(monkeypatch, no_sleep):
    start, end = dt.datetime(2023, 2, 1), dt.datetime(2023, 3, 1)
    middle = dt.datetime(2023, 2, 15)

    # The whole month is over the limit, each half is under it.
    def count_events(s, e):
        return 30_000 if (s, e) == (start, end) else 15_000

    queried = []

    def get_with_retry(url, params):
        queried.append((params["starttime"], params["endtime"]))
        return FakeResponse(200, f"time,mag\n{params['starttime']},4.0\n")

    monkeypatch.setattr(extract, "count_events", count_events)
    monkeypatch.setattr(extract, "get_with_retry", get_with_retry)

    text = extract.fetch_csv(start, end)

    assert queried == [(start.isoformat(), middle.isoformat()), (middle.isoformat(), end.isoformat())]
    assert text.splitlines() == ["time,mag", f"{start.isoformat()},4.0", f"{middle.isoformat()},4.0"]


def test_window_without_events_is_not_downloaded(monkeypatch, no_sleep):
    monkeypatch.setattr(extract, "count_events", lambda s, e: 0)
    monkeypatch.setattr(extract, "get_with_retry", lambda url, params: pytest.fail("should not download"))
    assert extract.fetch_csv(dt.datetime(2023, 2, 1), dt.datetime(2023, 3, 1)) == ""


# ---------------------------------------------------------------------------
# Writing monthly files
# ---------------------------------------------------------------------------

def test_finished_month_already_on_disk_is_skipped(monkeypatch, tmp_path):
    (tmp_path / "events_2023-02.csv").write_text("time,mag\n")
    monkeypatch.setattr(extract, "fetch_csv", lambda s, e: pytest.fail("should not download"))
    assert extract.download_month(dt.datetime(2023, 2, 1), tmp_path, force=False) == "skipped"


def test_force_downloads_again_and_leaves_no_part_file(monkeypatch, tmp_path):
    (tmp_path / "events_2023-02.csv").write_text("old")
    monkeypatch.setattr(extract, "fetch_csv", lambda s, e: "time,mag\n2023-02-06,7.8\n")

    assert extract.download_month(dt.datetime(2023, 2, 1), tmp_path, force=True) == "downloaded"
    assert (tmp_path / "events_2023-02.csv").read_text() == "time,mag\n2023-02-06,7.8\n"
    assert list(tmp_path.glob("*.part")) == []


def test_current_month_is_always_downloaded_again(monkeypatch, tmp_path):
    now = dt.datetime.now(dt.timezone.utc)
    this_month = dt.datetime(now.year, now.month, 1)
    (tmp_path / f"events_{this_month:%Y-%m}.csv").write_text("old")
    monkeypatch.setattr(extract, "fetch_csv", lambda s, e: "")

    assert extract.download_month(this_month, tmp_path, force=False) == "empty"
