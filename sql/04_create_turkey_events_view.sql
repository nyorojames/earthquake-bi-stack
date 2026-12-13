-- View turkey_events: both sources in one table, limited to the Türkiye box.
-- This is what the Power BI dashboard reads.
--
-- A view stores only the query, not data: every time it is queried, Athena
-- runs it against the two tables. The `source` column ('USGS' or 'AFAD') lets
-- the dashboard filter by source.
--
-- Both APIs are already asked for this box, so the WHERE clause is a safety net
-- (and documents the area in one place).
--
-- Note: the same earthquake can appear twice here, once per source. That is
-- intended (the dashboard compares sources); event_matches pairs them up.
--
-- Extra columns for the dashboard, derived from event_time_utc:
--   event_date        the UTC date: for date slicers and axes. A full timestamp
--                     is almost unique per row (428,000 values), which Power BI
--                     compresses poorly; a date has only ~9,800 values.
--   event_month       first day of the month: one point per month in time series.
--   event_hour_local  hour of day in Türkiye's local time (Europe/Istanbul,
--                     including the old daylight-saving rules before 2016).
--                     Shows detection bias: small quakes are recorded ~30% more
--                     often at night, when there is less traffic/industry noise.
-- Athena's session time zone is UTC, so AT TIME ZONE converts UTC to local time.

CREATE OR REPLACE VIEW quakes.turkey_events AS
WITH both_sources AS (
  SELECT event_id, source, event_time_utc, latitude, longitude, depth_km,
         magnitude, magnitude_type, place, region, year, month
  FROM quakes.usgs_events
  WHERE latitude BETWEEN 35.5 AND 42.5
    AND longitude BETWEEN 25.5 AND 45.0

  UNION ALL

  SELECT event_id, source, event_time_utc, latitude, longitude, depth_km,
         magnitude, magnitude_type, place, region, year, month
  FROM quakes.afad_events
  WHERE latitude BETWEEN 35.5 AND 42.5
    AND longitude BETWEEN 25.5 AND 45.0
)
SELECT event_id, source, event_time_utc, latitude, longitude, depth_km,
       magnitude, magnitude_type, place, region, year, month,
       CAST(event_time_utc AS date)                         AS event_date,
       CAST(date_trunc('month', event_time_utc) AS date)    AS event_month,
       hour(event_time_utc AT TIME ZONE 'Europe/Istanbul')  AS event_hour_local
FROM both_sources;
