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

CREATE OR REPLACE VIEW quakes.turkey_events AS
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
  AND longitude BETWEEN 25.5 AND 45.0;
