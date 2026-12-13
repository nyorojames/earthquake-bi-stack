# Power BI dashboard: build guide

How the dashboard was built, step by step. Power BI Desktop reads the Athena
views `quakes.turkey_events` and `quakes.event_matches` through the Amazon
Athena ODBC driver.

Sources checked in December 2026: AWS docs "Use the Amazon Athena Power BI
connector", "Amazon Athena ODBC 2.x" and its Windows and IAM-profile pages;
Microsoft Learn "Power Query Amazon Athena connector", "Get started with Azure
Maps Power BI visual", "Tips and tricks for maps" and "Scatter charts".

## What gets built

| Page | Visuals | Data |
|------|---------|------|
| 1. Overview | 3 KPI cards, 3 slicers (date, magnitude, source), map, events per month, magnitude distribution, depth vs magnitude, top 10 regions | `turkey_events` |
| 2. USGS vs AFAD | 2 KPI cards, magnitude comparison scatter, average difference by magnitude type, events per year by source | `event_matches`, `turkey_events` |

This covers all 7 dashboard items in CLAUDE.md.

### Design decisions (worth explaining in the report)

- **Date columns are split off in the Athena view.** `event_date` (UTC date),
  `event_month` (first day of the month) and `event_hour_local` (hour in
  Türkiye's time zone) are computed from `event_time_utc` in SQL. A full
  timestamp is almost unique per row (about 428,000 values), which Power BI's
  column store compresses poorly; a date has about 9,800 values. Doing it in SQL
  keeps the logic in the repository instead of inside the binary .pbix file.

- **Import mode, not DirectQuery.** The data is small (about 438,000 rows). With
  Import, Power BI queries Athena once per refresh, which scans about 35 MB and
  costs about $0.0002. Every click is then instant and free. With DirectQuery,
  every click on a slicer would send new Athena queries, each billed at least
  10 MB and taking 1-2 seconds.
- **Page 1 shows one source at a time** (Source slicer in single-select mode,
  default AFAD). USGS and AFAD record many of the same earthquakes, so adding
  them would count those twice. Page 2 is where the sources are compared.
- **The map and the depth chart show magnitude 3.5 and above.** The Azure Maps
  visual draws at most 30,000 points and a scatter chart at most 10,000.
  AFAD has 428,600 events (mostly M1-3). At M3.5+ there are 8,584 AFAD or
  5,692 USGS events, so every point is drawn and nothing is sampled.

## Step 1: prerequisites (once)

1. **Power BI Desktop**, from the Microsoft Store (free; Windows only). Use a
   version from May 2025 or later (older ones show a "Tenant switch not
   enabled" error on the Azure Maps visual).
2. **Microsoft Visual C++ Redistributable (x64)**, required by the ODBC driver
   (Microsoft's "Visual C++ Redistributable for Visual Studio" download).
3. **Administrator rights** on the computer (to install the driver and create a
   system DSN).
4. **AWS credentials from `aws configure`**, already set up as the `default` profile.
5. **One extra IAM permission.** The ODBC 2.x driver streams query results
   and needs `athena:GetQueryResultsStream`. If `quakes-dev` has
   `AmazonAthenaFullAccess` (which allows `athena:*`), nothing is needed.
   Otherwise add that action to the user's Athena policy in IAM. The driver
   also uses outbound port 444, which a home network normally allows.

## Step 2: install the Athena ODBC driver

Download **Amazon Athena ODBC 2.6.0.0 for Windows**:
<https://aws-analytics-downloads-us-east-1.s3.us-east-1.amazonaws.com/athena/ODBC/v2.6.0.0/Windows/AmazonAthenaODBC-2.6.0.0-windows-amd64.msi>

Run it: Next, accept the license, Next, Install, Finish.

(A 4.x driver also exists, but 4.0.0.0 is its first release. 2.x is the
established version that the Power BI connector documentation is written for.)

## Step 3: create the data source (DSN)

1. Start menu: right-click **ODBC Data Sources (64 bit)**, then **More**, **Run as administrator**.
2. On the **Drivers** tab, check that **Amazon Athena ODBC (x64)** is listed.
3. On the **System DSN** tab, choose **Add**, select **Amazon Athena ODBC (x64)**, then **Finish**.
4. Fill in:

   | Field | Value |
   |-------|-------|
   | Data Source Name | `quakes-athena` |
   | Description | Earthquake warehouse (Athena) |
   | Region | `eu-north-1` |
   | Catalog | `AwsDataCatalog` |
   | Database | `quakes` |
   | Workgroup | `earthquakes-wg` |
   | S3 Output Location | `s3://earthquakes-bi-james/athena-results/` |

5. Choose **Authentication Options**:
   - **Authentication Type:** `IAM Profile`
   - **AWS Profile:** `default` (the profile `aws configure` created)

   This way the driver reads your keys from `%USERPROFILE%\.aws\credentials`,
   and no key is typed into the DSN or stored in the Power BI file.
6. Choose **OK**, then **Test**. Expect **Connection successful**.

## Step 4: load the data into Power BI

1. Power BI Desktop: **Home > Get data > More...**, search **Athena**, select **Amazon Athena**, **Connect**.
2. **DSN:** `quakes-athena`. **Data Connectivity mode:** **Import**. Choose **OK**.
3. Authentication: choose **Use Data Source Configuration**, then **Connect**.
4. In the Navigator, open **AwsDataCatalog > quakes** and tick **turkey_events**
   and **event_matches**. Choose **Transform Data** (not Load).
5. In the Power Query Editor:
   - **turkey_events:** check the types: `event_time_utc` Date/Time;
     `event_date` and `event_month` Date; `event_hour_local`, `year`, `month`
     whole numbers; `magnitude`, `depth_km`, `latitude`, `longitude` decimal
     numbers. The date columns come from the Athena view (see
     `sql/04_create_turkey_events_view.sql`), so nothing needs to be added here.
   - **event_matches:** **Add Column > Custom Column**, name `type_pair`, formula
     `[usgs_magnitude_type] & " vs " & [afad_magnitude_type]`, type **Text**.
6. **Home > Close & Apply.** The first load takes a few minutes.
7. **File > Options and settings > Options > Current File > Data Load**: untick
   **Auto date/time**. The view already provides `event_date` and
   `event_month`; with this option on, Power BI would also build a hidden date
   table for every date column, which makes the file bigger and turns date axes
   into Year/Quarter/Month/Day hierarchies.
8. In **Model view**, leave the two tables unrelated. They are used on different pages.

## Step 5: measures

Create the measures in `dashboard/measures.dax`: select the table in the Data
pane, **Home > New measure**, and paste one measure at a time. Formats:
`Total Events` and `Matched Events` as whole numbers with a thousands
separator; `Average Magnitude` and `Average Difference` with 2 decimals;
`Max Magnitude` with 1 decimal.

Then select the `latitude` and `longitude` columns of `turkey_events` and, under
**Column tools > Data category**, set them to **Latitude** and **Longitude**.
For both, also set **Column tools > Summarization** to **Don't summarize**.
Otherwise Power BI averages them, and the map shows a single dot in the
middle of Türkiye instead of one dot per earthquake.

## Step 6: page 1, "Overview" (`turkey_events`)

Layout: slicers along the top, KPI cards below them, the map on the left, and
the four charts on the right.

| # | Visual | Settings |
|---|--------|----------|
| Slicer | **Slicer** on `event_date` | Style: Between (date range) |
| Slicer | **Slicer** on `magnitude` | Style: Between (slider) |
| Slicer | **Slicer** on `source` | Style: Tile; Selection: **Single select** on; select **AFAD** before saving |
| 7 | **Card** × 3 | `Total Events`; `Strongest Event`; `Average Magnitude` |
| 1 | **Azure Maps** | Location: leave empty (it is for place names that Bing looks up; the coordinates are exact). Latitude: `latitude`; Longitude: `longitude`; Size: `magnitude` (set to **Maximum**); Tooltips: `place`, `event_time_utc`, `depth_km`, `magnitude`. Filters pane, *Filters on this visual*: `magnitude` **is greater than or equal to 3.5**. Format: **Bubble layer > Size**: minimum about 2, maximum about 12, **Transparency** about 50%, so thousands of overlapping events stay readable. Title "Earthquakes M3.5+" |
| 2 | **Line chart** | X-axis: `event_month`; Y-axis: `Total Events`. Title "Events per month". The X-axis must run from 2000 to 2026. If it shows January to December instead, Auto date/time is still on (step 4.7) and Power BI is adding up all Januaries, all Februaries and so on: turn it off, then remove `event_month` from the axis and add it again |
| 3 | **Clustered column chart** | In the Data pane, right-click `magnitude`, **New group**, Bin size **0.5**. X-axis: `magnitude (bins)`; Y-axis: `Total Events`. Title "Magnitude distribution" |
| 4 | **Scatter chart** | Add the visual filter **first**: magnitude ≥ 3.5 (without it, Power BI tries to draw 428,600 points and stalls). Then Values: `event_id` (one point per earthquake); X-axis: `magnitude` (**Average**); Y-axis: `depth_km` (**Average**). Each event_id is one row, so the average is the event's own value. Format: Y-axis **Invert range** on, so depth goes down. Title "Depth vs magnitude (M3.5+)" |
| 5 | **Clustered bar chart** | Y-axis: `region`; X-axis: `Total Events`. Visual filter on `region`: **Top N**, Show items **Top 10**, By value `Total Events`. Title "Top 10 regions". Both sources use the same labels: Turkish province, else country or sea in English |

If **Azure Maps** isn't in the Visualizations pane, update Power BI Desktop.
As a fallback, use the classic **Map** visual with the same fields. Its point
limit is lower, so raise the visual filter to magnitude ≥ 4.

**Expected values (all dates, all magnitudes):**

| Source | Total Events | Strongest Event | Average Magnitude | Top region |
|--------|-------------:|-----------------|------------------:|------------|
| AFAD | about 428,600 | 7.7 · Kahramanmaraş · 2023-02-06 | 1.88 | Muğla |
| USGS | 9,580 | 7.8 · Gaziantep · 2023-02-06 | 3.75 | Muğla |

The two magnitude distributions look very different. AFAD's median is M1.7
and USGS's is M3.7, because AFAD's dense local network records many small
earthquakes that USGS's global network doesn't. That's a good point for the report.

`place` is each agency's own description ("14 km NNE of Gökçeada, Turkey");
use it in tooltips. USGS writes "?" for ı, ğ and ş ("Ku?adas?"); the transform
puts the letters back where AFAD's place names give the spelling ("Kuşadası").
That covers 1,366 of 1,783 such USGS rows; the rest (Erciş, İçmeler, towns in
Iran or Greece) keep USGS's "?". `region` is the cleaned label for grouping. For
USGS it comes from the nearest AFAD event within 25 km, because USGS gives no
province (see `etl/transform.py`). So the 2023 mainshock is "Kahramanmaraş" in
AFAD but "Gaziantep" in USGS: USGS places the epicentre about 6 km further
south, just across the provincial border. Many events USGS labels
"Greece" show as Muğla or İzmir, because AFAD assigns offshore and nearby-island
events to the nearest Turkish province.

## Step 7: page 2, "USGS vs AFAD"

| # | Visual | Settings |
|---|--------|----------|
| 7 | **Card** × 2 | `Matched Events` (expect 5,528); `Average Difference` (expect 0.13) |
| 6 | **Scatter chart** (`event_matches`) | Values: `usgs_event_id`; X-axis: `afad_magnitude`; Y-axis: `usgs_magnitude` (both **Average**, which is the pair's own value); Legend: `afad_magnitude_type`. Analytics pane: **Trend line** on. Title "Same earthquake, two agencies" |
| 6 | **Clustered bar chart** (`event_matches`) | Y-axis: `type_pair`; X-axis: `Average Difference`. Visual filter: `Matched Events` **is greater than or equal to 20**. Sort by `Average Difference`. Title "USGS minus AFAD, by magnitude type" |
| extra | **Line chart** (`turkey_events`) | X-axis: `year`; Y-axis: `Total Events`; Legend: `source`. Format, Y-axis: **Scale type Log**; X-axis: **Range** maximum 2026 (otherwise the axis runs on to 2030). Title "Events per year by source (log scale)" |

The log scale is needed because AFAD records about 45 times more events than
USGS. On a normal scale the USGS line would look flat at zero.

**Optional: events by hour of day (detection bias).** A **Clustered column
chart** with X-axis `event_hour_local` and Y-axis `Total Events`, source AFAD,
with a page-level filter or small multiples for magnitude below 2 vs 3 and above.
Earthquakes do not follow the clock, but detection does. In the AFAD data, events
below M2 are recorded about 30% more often at night (00-05 local) than during the
day (10-17), because there is less traffic and industrial noise. M3+ events are
spread evenly. There is also a spike at 12:00 local time for small events only,
most likely quarry blasts at midday that were classified as earthquakes.

Points of agreement are on the diagonal (same magnitude from both agencies).
Expected: moment magnitudes (`mwr vs mw` -0.07, `mww vs mw` +0.04) agree
best, and duration magnitudes differ more (`md vs md` +0.16).

## Step 8: credits, save, screenshots

1. Add a **Text box** at the bottom of each page:
   *Data: USGS Earthquake Catalog; AFAD (Disaster and Emergency Management
   Authority) - Turkish Earthquake Data Center System.* AFAD's terms require
   this credit.
2. **File > Save as** `dashboard/earthquakes.pbix` in the repository. Check its
   size: under 50 MB is fine to commit; GitHub refuses files over 100 MB.
3. Take screenshots of both pages into `docs/screenshots/` for the report.
4. To refresh after new data (for example `extract_afad.py` before the demo):
   **Home > Refresh**. That scans about 35 MB in Athena, about $0.0002. Add it to `docs/cost_log.md`.

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `aws s3 ls` fails with `SSL validation failed ... CERTIFICATE_VERIFY_FAILED`, and Power BI shows the `S3ClientError` network error | The network inspects HTTPS traffic to S3 and presents its own certificate (seen on the author's usual network; on a phone hotspot everything worked). Load or refresh the data on another network. Never turn off certificate checks (`--no-verify-ssl`): that would expose the AWS credentials. |
| DSN **Test** fails with AccessDenied | Add the missing action named in the message to `quakes-dev` (usually `athena:GetQueryResultsStream`). |
| DSN **Test** fails with a profile error | Check the profile name in `%USERPROFILE%\.aws\credentials` (it is `[default]` unless you used `--profile`). |
| Power BI: `[AmazonAthena][S3ClientError] ... Encountered network error when sending http request` | The connection works, but the driver's default result fetcher downloads results directly from S3, and that request fails on this computer. Make the driver fetch results through the Athena API instead: in `regedit`, open `HKEY_LOCAL_MACHINE\SOFTWARE\ODBC\ODBC.INI\quakes-athena`, add a **String Value** named `ResultFetcher` with value `GetQueryResults`, then restart Power BI Desktop. (Slower for big loads, about 1,000 rows per request, and no extra cost: Athena bills data scanned, not API calls. `GetQueryResultsStream` is faster but needs outbound port 444 and `athena:GetQueryResultsStream`.) Don't save the DSN from the ODBC dialog afterwards, because saving can drop parameters the dialog has no field for; if you do, check the value is still there. |
| Power BI: "Data source name not found" | The DSN must be in **ODBC Data Sources (64 bit)**, and preferably a **System DSN**. |
| Azure Maps missing or "Tenant switch not enabled" | Update Power BI Desktop (May 2025 or later), or use the classic Map visual (see step 6). |
| Map or scatter shows fewer points than expected | The visual hit its point limit; raise the magnitude filter. |
