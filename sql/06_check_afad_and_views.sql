-- Checks after creating afad_events, turkey_events and event_matches.
-- Run them one at a time and log "Data scanned" in docs/cost_log.md.

-- 1. AFAD totals: expect about 1,000 events, starting 2026-11-27
SELECT COUNT(*) AS events, MIN(event_time_utc) AS first_event, MAX(event_time_utc) AS last_event,
       MIN(magnitude) AS min_mag, MAX(magnitude) AS max_mag
FROM quakes.afad_events;

-- 2. No duplicate AFAD ids (should return no rows)
SELECT event_id, COUNT(*) AS n FROM quakes.afad_events GROUP BY event_id HAVING COUNT(*) > 1;

-- 3. The combined view, per source
SELECT source, COUNT(*) AS events, MIN(event_time_utc) AS first_event, MAX(event_time_utc) AS last_event
FROM quakes.turkey_events
GROUP BY source;

-- 4. Matched events (expect a handful while AFAD only covers a few weeks)
SELECT * FROM quakes.event_matches ORDER BY usgs_time_utc DESC;

-- 5. Top AFAD regions (provinces)
SELECT region, COUNT(*) AS events FROM quakes.afad_events GROUP BY region ORDER BY events DESC LIMIT 10;
