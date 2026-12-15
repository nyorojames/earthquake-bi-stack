"""Tests for etl/import_afad_export.py: only real AFAD exports with day/month/year dates are accepted."""

import pandas as pd
import pytest

from conftest import afad_export_csv
from import_afad_export import check_export

ROW_1 = "01/01/2000 03:15:00,27.1,38.4,10.0,0.4,ML,3.1,Seferihisar (İzmir),1"
ROW_2 = "31/12/2009 22:00:00,39.2,38.6,7.0,0.5,ML,2.8,Sivrice (Elazığ),2"


def write(tmp_path, text, encoding="utf-8"):
    path = tmp_path / "data.csv"
    path.write_text(text, encoding=encoding)
    return path


def test_good_export_returns_rows_and_date_range(tmp_path):
    rows, first, last = check_export(write(tmp_path, afad_export_csv(ROW_1, ROW_2)))
    assert rows == 2
    assert first == pd.Timestamp("2000-01-01 03:15:00")
    assert last == pd.Timestamp("2009-12-31 22:00:00")


def test_export_with_a_byte_order_mark_is_accepted(tmp_path):
    # The website's CSV starts with a BOM; without utf-8-sig the first column would be "﻿Date".
    rows, _, _ = check_export(write(tmp_path, afad_export_csv(ROW_1), encoding="utf-8-sig"))
    assert rows == 1


def test_wrong_columns_are_rejected(tmp_path):
    with pytest.raises(ValueError, match="unexpected columns"):
        check_export(write(tmp_path, "time,latitude,longitude\n2000-01-01,38.4,27.1\n"))


def test_month_day_year_dates_are_rejected(tmp_path):
    american = "12/31/2009 22:00:00,39.2,38.6,7.0,0.5,ML,2.8,Sivrice (Elazığ),2"
    with pytest.raises(ValueError, match="not day/month/year"):
        check_export(write(tmp_path, afad_export_csv(american)))


def test_export_without_events_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="no events"):
        check_export(write(tmp_path, afad_export_csv()))
