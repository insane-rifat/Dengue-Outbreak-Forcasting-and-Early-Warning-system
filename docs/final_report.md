# DengueWatch Bangladesh: final project report

Student capstone, BSc Software Engineering. Report date: 30 November 2026.

- Live website: https://insane-rifat.github.io/Dengue-Outbreak-Forcasting-and-Early-Warning-system/
- Code: https://github.com/insane-rifat/Dengue-Outbreak-Forcasting-and-Early-Warning-system

> This system is decision support, not an official warning. Forecasts are statistical estimates. Factors shown are associations, not causes.

## 1. Summary

DengueWatch Bangladesh is a working web system that collects the official DGHS daily dengue press releases, checks them, turns them into weekly hospital-admission totals and forecasts admissions one and two weeks ahead for Bangladesh and its 8 divisions. It shows a risk level (Low, Moderate, High), a weather-based "conditions favour mosquito breeding" indicator, and how old the data is. A scheduled GitHub job updates the public website every day.

Main results:

- The data pipeline works on real data. It read 78 official DGHS reports (4 Sep to 29 Nov 2026), accepted 76 and held back 2 that failed the checks (a DGHS error on 9 to 10 Sep).
- Models were trained on community datasets (2019 to 2024) and tested once on the official 2026 weeks. **No model chosen in advance beat the simple persistence baseline ("next week = this week") on the official test.** At the owner's request the site shows the most accurate method other than persistence on those test weeks: about 2 to 7% worse than persistence at 1 week ahead, and 9 to 21% better at 2 weeks ahead (section 5.1). This is reported as it is.
- All 39 automated tests pass (`cd backend && python -m pytest -q`).

## 2. Problem and aim

Dengue admissions in Bangladesh rise sharply each monsoon. Health managers need a short warning of where admissions are heading. The aim was an end-to-end prototype that:

1. collects official data automatically and never invents or silently changes numbers,
2. forecasts weekly admissions 1 and 2 weeks ahead per region,
3. turns forecasts into easy risk levels with advice in English and Bangla,
4. watches its own errors, and
5. shows everything on a website.

Out of scope: patient-level data, district or ward predictions, SMS, IoT and production deployment.

## 3. Data

| Data | Period | Use | Status |
|---|---|---|---|
| DGHS daily press releases (PDF) | 4 Sep to 29 Nov 2026 (78 reports) | testing, live forecasts, monitoring | official |
| Community data: Kaggle-style upload | 27 Aug 2019 to 30 Dec 2021 (gaps) | training, risk thresholds | unverified secondary |
| Community data: Mendeley z5mvwrfgsz | 2022 to 2024 | training, risk thresholds | unverified secondary |
| Weather: Open-Meteo ERA5 (NASA POWER backup) | 2019 to 22 Nov 2026 | model features, conditions indicator | reanalysis |

The older official archive (about 1,880 reports, Dec 2021 to Sep 2026) is listed on the DGHS dashboard, but its file server returned errors (HTTP 502) for every request during the project, also from the project owner's own browser. So the official history is short, and community data was used for training on the owner's instruction. Community data is kept in a separate table and is never mixed with official totals.

Data rules the system enforces:

- A report is accepted only if its regions add up exactly to its own national total and year-to-date totals never fall. Anything else goes to a review queue.
- A missing day is never counted as zero. A week with a missing day is either rebuilt from year-to-date totals or marked incomplete (empty).
- Revised figures are stored as new versions; forecasts are stored once and never overwritten.
- Collecting twice adds nothing (files are kept by their SHA-256 hash).

A real data problem found and handled: from 26 Oct 2026 DGHS stopped reporting the two Dhaka city corporations separately. The system keeps one consistent series, "Dhaka Division (including city corporations)", built from the three parts before that date and read directly after it.

## 4. Method

**Weekly features** (only past information): admissions in the last four weeks, their log values, 4-week mean, growth, week-of-year, and rain, temperature and humidity lagged 2 to 8 weeks. A test proves that changing a future value never changes a past feature row.

**Models compared:** persistence (baseline), Poisson regression, Ridge regression on log counts, Random Forest, and gradient boosting with Poisson loss. Seasonal naive was left out because it needs last year's value and there is no 2025 data.

**Study design** (decided before looking at the test):

1. Walk-forward backtest on community data; the model with the lowest mean absolute error (MAE) on the 2024 season is "chosen" for each level (national, divisions) and horizon (1, 2 weeks).
2. Every model is refit on all community weeks 2019 to 2024.
3. Each model forecasts the official weeks from 1 Sep 2026 using only official inputs. All models are scored on the same rows. This is done once.
4. The chosen model is approved for live use only if it beats persistence on that test.

## 5. Results

MAE in weekly admissions (lower is better). Bold is the best on the official test.

**National, 1 week ahead** (5 test weeks)

| Model | 2024 community season | Official 2026 test |
|---|---|---|
| Poisson (chosen) | 332 | 2,274 |
| Ridge (log) | 340 | 2,251 |
| Random Forest | 353 | 1,476 |
| Gradient boosting | 359 | 1,548 |
| Persistence | 372 | **1,441** |

**National, 2 weeks ahead** (4 test weeks)

| Model | 2024 community season | Official 2026 test |
|---|---|---|
| Gradient boosting (chosen) | 438 | 2,735 |
| Poisson | 524 | 2,692 |
| Ridge (log) | 537 | 3,406 |
| Random Forest | 588 | **2,092** |
| Persistence | 594 | 2,306 |

**8 divisions, 1 week ahead** (40 test forecasts)

| Model | 2024 community season | Official 2026 test |
|---|---|---|
| Poisson (chosen) | 43 | 287 |
| Random Forest | 43 | 284 |
| Persistence | 51 | **226** |
| Ridge (log) | 53 | 345 |
| Gradient boosting | 60 | 352 |

**8 divisions, 2 weeks ahead** (32 test forecasts)

| Model | 2024 community season | Official 2026 test |
|---|---|---|
| Poisson (chosen) | 62 | 359 |
| Random Forest | 64 | 290 |
| Gradient boosting | 71 | **239** |
| Ridge (log) | 75 | 504 |
| Persistence | 79 | 303 |

What this means:

- On the community 2024 season, every machine-learning model beat persistence, so the models did learn something about seasonal patterns.
- On the official 2026 weeks, none of the models chosen in advance beat persistence. Likely reasons: 2026 admissions are on a different scale from the community years (the 2026 national weekly peak was about 13,000); the community data is secondary and has gaps; and the test is only about ten weeks at the end of one season, when admissions were falling. These results are indicative, not conclusive.

### 5.1 Trend methods and what the site shows (added 30 Nov 2026)

Persistence repeats last week's number, which the project owner did not want shown. Two methods that work on week-to-week change (so they do not depend on how big past seasons were) were added and tested the same way:

- **Damped trend**: continue the average growth of the last two weeks, slowing it to 80% each further week, capped at x1.5 per week. No training.
- **Trend + weather**: Ridge regression of the change from this week, using the last three weekly changes, time of year and lagged weather; trained on community data.

The site now shows, for each level and horizon, the method other than persistence with the lowest error on the official 2026 test. This choice was made on the test weeks themselves, so these scores are optimistic. Persistence stays as the comparison.

| Level, horizon | Method shown | Its test error | Persistence | Difference |
|---|---|---|---|---|
| National, 1 week | Random forest | 1,476 | 1,441 | 2% worse |
| National, 2 weeks | Random forest | 2,092 | 2,306 | 9% better |
| Divisions, 1 week | Damped trend | 243 | 226 | 7% worse |
| Divisions, 2 weeks | Gradient boosting | 239 | 303 | 21% better |

Damped trend's and trend + weather's own test errors are in `docs/community_study.md` (for example, national 1 week: damped trend 1,498, trend + weather 2,183). In short: at 1 week ahead, repeating last week is still slightly more accurate than any method tried; at 2 weeks ahead, the methods shown do better than persistence on these few test weeks. The Forecast page states these numbers.

When the live method changed, the earlier persistence forecasts for the week of 23 Nov were kept unchanged as history and the new forecasts were added as the current version.

## 6. The system

- **Daily pipeline** (`python -m denguewatch run-daily`): collect DGHS reports, read and check them, collect weather, build weekly totals, evaluate past forecasts, run monitoring rules, issue forecasts, set risk levels. It has a lock (no two runs at once) and a job log. A failed step skips only the steps that depend on it.
- **Monitoring**: if an approved model does worse than persistence over the last 6 weeks, the system falls back to persistence and records why. Drift warnings are raised for repeated errors outside the expected range.
- **Risk levels**: per region, the 75th and 90th percentile of in-season weeks (June to November). Where official history is too short, community data 2019 to 2024 is used and the source is shown. "High" needs two High updates in a row, to avoid false alarms.
- **Mosquito conditions indicator**: weather only. Each week scores up to 3: mean temperature 25 to 32 °C, mean humidity at least 70%, at least 20 mm of rain in the last two weeks (half points when partly met). High means all three fully met; Medium means a score of 1.5 or more. It is labelled "not a case count, not a forecast". Over 2019 to 2026 it is High mainly from May to September (often April and October too), which matches the usual dengue season, but it does not claim that weather causes cases.
- **Data freshness**: the site shows the date of the newest DGHS report and its age. Fresh up to 3 days, ageing up to 7, stale up to 14, then forecasts are marked "not reliable". The range shown widens by 50% per week of age. The browser works this out, so the warning appears even if the daily job stops.
- **Website**: Overview, Regional Explorer (map grid and chart), Forecast Center (with CSV download), Mosquito conditions, Model study, and Admin (login, data quality, job runs, CSV upload, model approval; laptop version only). English and Bangla.
- **Live hosting**: GitHub Pages. A GitHub Actions job runs every day at 21:30 Dhaka time: it restores yesterday's database, runs the pipeline online, exports every public API answer as JSON, builds the site and publishes it. No server or paid account is needed.

## 7. Testing

39 automated tests, all passing. They cover: collecting twice adds nothing; a missing day is never zero; revisions keep the old version; forecasts are never overwritten; features and training never use the future; a failed step does not damage results; admin pages need a login; real 2026 PDFs of both layouts are read correctly (golden tests); community weeks with a missing day stay incomplete; the conditions indicator; freshness labels; loading the seed twice adds nothing; the study trains on community data and tests only on official weeks; and the static export. Test data is synthetic and labelled so, except the real PDF tests.

## 8. Limitations

- Training data is unverified community data; the official test is short (one part of one season).
- The older official archive could not be downloaded; the collector keeps trying every day.
- One weather point per region; a schematic map, not a district map.
- Bangla text needs checking by a native speaker before any public use.
- Risk thresholds from community years may not fit 2026 levels.

## 9. Future work

1. Download the 2021 to 2026 official archive when the DGHS server works, then retrain and retest on official data only.
2. Use a full official season as the test.
3. Add a district map and more weather points.
4. Ask DGHS or IEDCR experts to review thresholds and advisory wording.

## 10. How to run and check it

```
pip install -r requirements.txt
cd backend
python -m pytest -q                       # 39 tests pass
python -m denguewatch load-seed           # load the saved datasets
python -m denguewatch community-study     # about 6 minutes
python -m denguewatch run-daily --offline
uvicorn denguewatch.api.main:app          # API at http://localhost:8000/docs
```

Full steps are in the README. Design decisions and their reasons are in `docs/decisions.md`; the data audit is in `docs/data_audit.md`.

## Data credits

DGHS daily dengue press releases. Mendeley Data z5mvwrfgsz (CC BY 4.0). A Kaggle-style daily division file provided by the project owner. Open-Meteo (CC BY 4.0). NASA POWER.
