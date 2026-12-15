"""Tests for etl/transform.py: the cleaning rules that turn raw rows into the curated schema."""

import io
import json

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import pytest

import transform
from conftest import afad_export_csv, usgs_csv


# ---------------------------------------------------------------------------
# USGS
# ---------------------------------------------------------------------------

def test_usgs_fallback_region_uses_the_country_or_sea():
    places = pd.Series(["14 km NNE of Gökçeada, Turkey", "Turkey-Syria border region",
                        "20 km S of Karpathos, Greece", "Aegean Sea", None])
    assert transform.usgs_fallback_region(places).tolist() == [
        "Türkiye", "Türkiye", "Greece", "Aegean Sea", "Unknown"]


def test_transform_usgs_cleans_one_month():
    text = usgs_csv(
        '2023-02-06T01:17:34.000Z,37.23,37.02,10.0,7.8,MWW,us1,2023-02-07T00:00:00.000Z,"Pazarcik earthquake, Kahramanmaras earthquake sequence",earthquake',
        # The same event again, updated later with a new magnitude: the newer row wins.
        '2023-02-06T01:17:34.000Z,37.23,37.02,10.0,7.7,MWW,us1,2023-03-01T00:00:00.000Z,"Pazarcik earthquake, Kahramanmaras earthquake sequence",earthquake',
        # Not an earthquake: dropped.
        '2023-02-10T09:00:00.000Z,40.0,30.0,0.0,2.1,ml,us2,2023-02-10T10:00:00.000Z,"5 km N of Bilecik, Turkey",quarry blast',
        # Magnitude 0 with no magnitude type is a "not measured" placeholder: kept, magnitude null.
        '2023-02-12T12:00:00.000Z,38.0,27.0,5.0,0,,us3,2023-02-12T13:00:00.000Z,"Aegean Sea",earthquake',
        # Belongs to March: dropped from the February partition.
        '2023-03-01T00:00:01.000Z,38.0,27.0,5.0,3.0,ml,us4,2023-03-01T01:00:00.000Z,"Aegean Sea",earthquake',
        # No location: unusable, dropped.
        '2023-02-15T00:00:00.000Z,,,5.0,3.0,ml,us5,2023-02-15T01:00:00.000Z,"Aegean Sea",earthquake',
    )

    df = transform.transform_usgs(text, 2023, 2)

    assert df["event_id"].tolist() == ["us1", "us3"]
    first, placeholder = df.iloc[0], df.iloc[1]
    assert first["magnitude"] == 7.7  # newest version
    assert first["magnitude_type"] == "mww"  # lower case
    assert first["event_time_utc"] == pd.Timestamp("2023-02-06 01:17:34")
    assert df["event_time_utc"].dt.tz is None  # UTC, stored without a zone label
    assert np.isnan(placeholder["magnitude"])
    assert list(df.columns) == transform.SCHEMA.names


def test_real_magnitude_zero_is_kept():
    text = usgs_csv('2023-02-12T12:00:00.000Z,38.0,27.0,5.0,0,ml,us3,2023-02-12T13:00:00.000Z,"Aegean Sea",earthquake')
    assert transform.transform_usgs(text, 2023, 2)["magnitude"].tolist() == [0.0]


def test_empty_usgs_month_gives_an_empty_table():
    df = transform.transform_usgs("", 2023, 2)
    assert df.empty
    assert list(df.columns) == transform.SCHEMA.names


# ---------------------------------------------------------------------------
# AFAD
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("location, region", [
    ("Doğanşehir (Malatya)", "Malatya"),
    ("Ege Denizi - [14.79 km] Bodrum (Muğla)", "Muğla"),
    ("Ege Denizi, Sisam Adası (Samos) - [33.78 km] Söke (Aydın)", "Aydın"),
    ("Marmara Denizi", "Sea of Marmara"),
    ("Akdeniz", "Mediterranean Sea"),
])
def test_afad_region_from_location(location, region):
    assert transform.afad_region_from_location(pd.Series([location])).tolist() == [region]


def test_afad_api_region_province_country_or_sea():
    raw = pd.DataFrame({
        "country": ["Türkiye", "Suriye", None],
        "province": ["Malatya", "Hatay", "İzmir"],
        "location": ["Doğanşehir (Malatya)", "Suriye", "Ege Denizi"],
    })
    assert transform.afad_region(raw).tolist() == ["Malatya", "Syria", "Aegean Sea"]


def test_parse_afad_export_reads_longitude_before_latitude():
    text = afad_export_csv("06/02/2023 01:17:32,37.0433,37.2256,8.6,0.6,Mw,7.7,Pazarcık (Kahramanmaraş),550231")
    row = transform.parse_afad_export(text).iloc[0]
    assert (row["latitude"], row["longitude"]) == (37.2256, 37.0433)
    assert row["event_time_utc"] == pd.Timestamp("2023-02-06 01:17:32", tz="UTC")  # day/month/year
    assert row["magnitude_type"] == "mw"
    assert row["region"] == "Kahramanmaraş"


def test_parse_afad_api_json():
    events = [{"eventID": 690001, "date": "2026-12-01T10:00:00", "latitude": "38.1", "longitude": "27.2",
               "depth": "7.0", "magnitude": "2.4", "type": "ML", "location": "Seferihisar (İzmir)",
               "country": "Türkiye", "province": "İzmir"}]
    row = transform.parse_afad_api(json.dumps(events)).iloc[0]
    assert row["event_id"] == "690001"
    assert row["event_time_utc"] == pd.Timestamp("2026-12-01 10:00:00", tz="UTC")
    assert (row["magnitude"], row["region"]) == (2.4, "İzmir")


def test_transform_afad_combines_downloads_and_splits_months():
    older_export = afad_export_csv(
        "31/01/2023 23:59:59,30.0,40.0,5.0,0.5,ML,2.0,Sapanca (Sakarya),100",
        "06/02/2023 01:17:32,37.0433,37.2256,8.6,0.6,Mw,7.6,Pazarcık (Kahramanmaraş),101",
        "07/02/2023 10:00:00,38.0,38.0,5.0,0.5,ML,0.0,Yeşilyurt (Malatya),102",
    )
    # A later download of the same event with a corrected magnitude.
    newer_export = afad_export_csv(
        "06/02/2023 01:17:32,37.0433,37.2256,8.6,0.6,Mw,7.7,Pazarcık (Kahramanmaraş),101",
    )

    months = transform.transform_afad([("export_a.csv", older_export), ("export_b.csv", newer_export)])

    assert sorted(months) == [(2023, 1), (2023, 2)]
    feb = months[(2023, 2)].set_index("event_id")
    assert feb.index.tolist() == ["101", "102"]  # one row per event
    assert feb.loc["101", "magnitude"] == 7.7  # the newer download wins
    assert np.isnan(feb.loc["102", "magnitude"])  # 0.0 is a placeholder


# ---------------------------------------------------------------------------
# Regions and place names for USGS events, from AFAD's catalog
# ---------------------------------------------------------------------------

def test_haversine_one_degree_of_latitude_is_about_111_km():
    assert transform.haversine_km(38.0, 35.0, 39.0, 35.0) == pytest.approx(111.2, abs=0.1)
    assert transform.haversine_km(38.0, 35.0, 38.0, 35.0) == 0


def test_region_comes_from_the_nearest_afad_event_within_25_km():
    afad = pd.DataFrame({
        "latitude": [37.20, 37.25, 39.90],
        "longitude": [37.00, 37.20, 32.80],
        "region": ["Kahramanmaraş", "Gaziantep", "Ankara"],
    })  # sorted by latitude, as load_afad_reference returns it
    usgs = pd.DataFrame({
        "latitude": [37.21, 37.24, 39.90, 42.0],
        "longitude": [37.01, 37.19, 33.20, 30.0],
    })
    # 1) next to the Kahramanmaraş event  2) next to the Gaziantep one
    # 3) 34 km from Ankara: too far       4) nothing within the latitude band
    assert transform.regions_from_nearest_afad(usgs, afad).tolist() == [
        "Kahramanmaraş", "Gaziantep", None, None]


def test_place_names_get_their_turkish_letters_back():
    lookup = transform.place_name_lookup(pd.Series([
        "Doğanşehir (Malatya)",
        "Marmara Ereğlisi (Tekirdağ)",
        "Kuşadası (Aydın)", "Kuğadası",  # made up, so that two names fit "Ku?adas?"
    ]))
    places = pd.Series([
        "9 km WSW of Do?an?ehir, Turkey",
        "Marmara Ere?lisi, Turkey",
        "3 km N of Ku?adas?, Turkey",
        "20 km S of Karpathos, Greece",
        None,
    ])
    repaired = transform.repair_place(places, lookup)
    assert repaired[:4].tolist() == [
        "9 km WSW of Doğanşehir, Turkey",
        "Marmara Ereğlisi, Turkey",
        "3 km N of Ku?adas?, Turkey",  # ambiguous: left as it was, never guessed
        "20 km S of Karpathos, Greece",
    ]
    assert pd.isna(repaired[4])  # a missing place stays missing


# ---------------------------------------------------------------------------
# Parquet output
# ---------------------------------------------------------------------------

def test_parquet_has_the_curated_schema():
    text = usgs_csv('2023-02-06T01:17:34.000Z,37.23,37.02,10.0,7.8,mww,us1,2023-02-07T00:00:00.000Z,"Aegean Sea",earthquake')
    table = pq.read_table(io.BytesIO(transform.to_parquet_bytes(transform.transform_usgs(text, 2023, 2))))
    assert table.schema.equals(transform.SCHEMA, check_metadata=False)
    assert table.num_rows == 1
