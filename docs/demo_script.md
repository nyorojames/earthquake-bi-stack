# Demo video plan (8–10 minutes)

Record the screen with your own voice. Have these open before you start:
VS Code with the repository, the AWS console (S3 and Athena), and Power BI
with `dashboard/Earthquakes Analysis.pbix`. Use the phone hotspot if you
refresh Power BI.

| Time | Show | Say (in your own words) |
|------|------|-------------------------|
| 0:00–0:45 | README top, architecture diagram | The goal: a cloud data warehouse for earthquakes in Türkiye. Two sources, USGS and AFAD. Python ETL, S3, Athena, Power BI |
| 0:45–2:30 | VS Code: `etl/extract.py`, then `load.py` | Monthly windows because of USGS's 20,000-event limit. Retries with backoff. Months already downloaded are skipped. AFAD's API only gives about 10 days, so the history came from website exports. `load.py` uploads only new or changed files, into a new `ingest_date` folder, so raw is never overwritten |
| 2:30–4:00 | VS Code: `etl/transform.py`; S3 console: `raw/`, then `curated/…/year=2023/month=02/` | One Parquet file per month, same schema for both sources, UTC times. Data quality fixes: magnitude-0 placeholders, duplicate versions, region labels, `?` in USGS names. **Why Parquet:** columnar, typed, compressed; Athena reads only the columns it needs. **Why partitioning:** a month filter reads one folder (7 KB instead of 151 KB); a month is the unit that gets rewritten |
| 4:00–4:45 | README section 5, "What happens if the ETL fails" | Raw is append-only, curated is disposable. Any failure is fixed by running the same command again. No duplicates, because each month is overwritten, never appended |
| 4:45–6:15 | Athena console: tables and views; run `SELECT source, COUNT(*) FROM quakes.turkey_events GROUP BY source;` and point at "Data scanned"; open the `event_matches` SQL | External tables with partition projection. The two views. Matching: same earthquake = within 60 s and 50 km; same-day join so Athena doesn't compare 4 billion pairs. Cost: $5 per TB, 10 MB minimum, so each query costs a fraction of a cent. 1 GB per-query limit in the workgroup |
| 6:15–8:30 | Power BI: page 1, click AFAD/USGS, drag the date slicer to February 2023; then page 2 | KPIs, map, monthly series with the 2023 spike, magnitude distribution (AFAD sees many more small events), depth, top regions (Muğla steady; Balıkesir from the 2025 Sındırgı sequence). Page 2: USGS is on average 0.13 higher; moment magnitudes agree best. Import mode: one Athena scan per refresh, then every click is free |
| 8:30–9:30 | README sections 9 and 10 | Cost: $0.27 of free plan credits, $0.00 charged. Security: private bucket, encryption, IAM user instead of root, no keys in the repository. What you would improve: a scoped IAM policy, scheduled Lambda runs |
| 9:30–10:00 | | Wrap up. Nothing runs on its own, so the resources are kept at almost no cost, and everything can be rebuilt from the repository |

**Likely interview questions** (answers are in the README):
- Why Parquet and not CSV? (section 5)
- Why partition by year and month? What is partition projection? (sections 5, 6)
- What happens if the ETL fails halfway? (section 5)
- Why Import mode in Power BI? (section 7)
- How do you know AFAD's times are UTC? (section 5, data quality table)
- How does the USGS–AFAD matching work? (section 6)
- What did the project cost, and why so little? (section 9)
