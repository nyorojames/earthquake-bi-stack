-- View event_matches: the same earthquake as recorded by USGS and by AFAD.
-- Used for the dashboard's "USGS vs AFAD magnitude" chart.
--
-- Two records are taken to be the same earthquake when they are at most
-- 60 seconds and 50 km apart. If several AFAD events qualify for one USGS
-- event, the closest one is kept (smallest seconds + km).
--
-- great_circle_distance(lat1, lon1, lat2, lon2) returns the distance in km
-- along the Earth's surface.
--
-- Performance: the join also requires the same UTC day. Without an equality
-- in the join, Athena would compare every USGS event with every AFAD event
-- (about 10,000 x 430,000 = 4 billion pairs). With it, events are paired up
-- day by day. Trade-off: two records on opposite sides of midnight (within
-- 60 s of 00:00) are not matched, about 0.1% of pairs.
--
-- Magnitudes often differ because the agencies use different magnitude
-- scales (e.g. USGS mb vs AFAD ML), which is why both types are shown.

CREATE OR REPLACE VIEW quakes.event_matches AS
WITH pairs AS (
  SELECT
    u.event_id        AS usgs_event_id,
    a.event_id        AS afad_event_id,
    u.event_time_utc  AS usgs_time_utc,
    a.event_time_utc  AS afad_time_utc,
    u.magnitude       AS usgs_magnitude,
    a.magnitude       AS afad_magnitude,
    u.magnitude_type  AS usgs_magnitude_type,
    a.magnitude_type  AS afad_magnitude_type,
    u.depth_km        AS usgs_depth_km,
    a.depth_km        AS afad_depth_km,
    a.region          AS region,
    u.latitude        AS latitude,
    u.longitude       AS longitude,
    abs(date_diff('millisecond', u.event_time_utc, a.event_time_utc)) / 1000.0 AS seconds_apart,
    great_circle_distance(u.latitude, u.longitude, a.latitude, a.longitude)  AS km_apart
  FROM quakes.usgs_events u
  JOIN quakes.afad_events a
    ON CAST(a.event_time_utc AS date) = CAST(u.event_time_utc AS date)
   AND a.event_time_utc BETWEEN u.event_time_utc - INTERVAL '60' SECOND
                            AND u.event_time_utc + INTERVAL '60' SECOND
),
ranked AS (
  SELECT *,
         row_number() OVER (PARTITION BY usgs_event_id ORDER BY seconds_apart + km_apart) AS rn
  FROM pairs
  WHERE km_apart <= 50
)
SELECT usgs_event_id, afad_event_id, usgs_time_utc, afad_time_utc,
       CAST(usgs_time_utc AS date) AS event_date,
       usgs_magnitude, afad_magnitude, usgs_magnitude - afad_magnitude AS magnitude_difference,
       usgs_magnitude_type, afad_magnitude_type, usgs_depth_km, afad_depth_km,
       region, latitude, longitude, seconds_apart, km_apart
FROM ranked
WHERE rn = 1;
