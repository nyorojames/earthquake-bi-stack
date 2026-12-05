-- Sanity checks after running etl/transform.py. Run them one at a time.
-- After each query, note "Run time" and "Data scanned" in docs/cost_log.md.

-- 1. Total events, date range, magnitude range
SELECT COUNT(*)             AS events,
       MIN(event_time_utc)  AS first_event,
       MAX(event_time_utc)  AS last_event,
       MIN(magnitude)       AS min_mag,
       MAX(magnitude)       AS max_mag
FROM quakes.usgs_events;

-- 2. No duplicate event ids (should return no rows)
SELECT event_id, COUNT(*) AS n
FROM quakes.usgs_events
GROUP BY event_id
HAVING COUNT(*) > 1;

-- 3. Events per year
SELECT year, COUNT(*) AS events
FROM quakes.usgs_events
GROUP BY year
ORDER BY year;

-- 4. Partition pruning demo: only reads one folder, so it scans less data than query 1
SELECT event_time_utc, magnitude, depth_km, region
FROM quakes.usgs_events
WHERE year = 2023 AND month = 2
ORDER BY magnitude DESC
LIMIT 10;
