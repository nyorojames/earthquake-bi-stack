-- Checks after creating afad_events, turkey_events and event_matches.
-- Run them one at a time and log "Data scanned" in docs/cost_log.md.

-- 1. AFAD totals: expect about 433,600 events, 2000-01-04 to today, max M7.7
SELECT COUNT(*) AS events, MIN(event_time_utc) AS first_event, MAX(event_time_utc) AS last_event,
       MIN(magnitude) AS min_mag, MAX(magnitude) AS max_mag
FROM quakes.afad_events;

-- 2. No duplicate AFAD ids (should return no rows)
SELECT event_id, COUNT(*) AS n FROM quakes.afad_events GROUP BY event_id HAVING COUNT(*) > 1;

-- 3. The combined view, per source (expect USGS 9,580 and AFAD about 428,600)
SELECT source, COUNT(*) AS events, MIN(event_time_utc) AS first_event, MAX(event_time_utc) AS last_event
FROM quakes.turkey_events
GROUP BY source;

-- 4. Matched events: how many, and the biggest ones. Expected (computed offline
--    from the same data): about 5,500 matches, USGS on average ~0.13 higher.
--    Top: 2023-02-06 Pazarcık (USGS 7.8 / AFAD 7.7), Elbistan (7.5 / 7.6),
--    2020-10-30 Samos/İzmir (7.0 / 6.6).
SELECT COUNT(*) AS matched_events, AVG(magnitude_difference) AS avg_usgs_minus_afad
FROM quakes.event_matches;

SELECT * FROM quakes.event_matches ORDER BY usgs_magnitude DESC LIMIT 10;

-- 4b. Average difference by magnitude type pair (different scales, different offsets).
--     Expect mww/mw close to 0 (both moment magnitude) and md/md about +0.16.
SELECT usgs_magnitude_type, afad_magnitude_type, COUNT(*) AS n,
       ROUND(AVG(magnitude_difference), 2) AS avg_difference
FROM quakes.event_matches
GROUP BY usgs_magnitude_type, afad_magnitude_type
HAVING COUNT(*) >= 20
ORDER BY n DESC;

-- 5. Top AFAD regions (provinces): expect Muğla, Balıkesir, Malatya, İzmir, Kahramanmaraş
SELECT region, COUNT(*) AS events FROM quakes.afad_events GROUP BY region ORDER BY events DESC LIMIT 10;

-- 5b. Top USGS regions: provinces now too (taken from the nearest AFAD event).
--     Expect Muğla, İzmir, Çanakkale, Antalya, Aegean Sea
SELECT region, COUNT(*) AS events FROM quakes.usgs_events GROUP BY region ORDER BY events DESC LIMIT 10;

-- 6. Derived date columns in turkey_events. Expect for the Pazarcık mainshock
--    (01:17 UTC): event_date 2023-02-06, event_month 2023-02-01,
--    event_hour_local 4 (Türkiye is UTC+3).
SELECT source, event_time_utc, event_date, event_month, event_hour_local, magnitude, region
FROM quakes.turkey_events
WHERE year = 2023 AND month = 2 AND magnitude >= 7.5
ORDER BY source, event_time_utc;
