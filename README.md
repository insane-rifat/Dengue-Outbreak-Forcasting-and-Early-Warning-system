# DengueWatch Bangladesh

A software-only web system that forecasts weekly dengue hospital admissions for each DGHS reporting region of Bangladesh, one and two weeks ahead, and shows a simple risk level (Low, Moderate, High) on a dashboard.

**Live demo:** https://insane-rifat.github.io/Dengue-Outbreak-Forcasting-and-Early-Warning-system/ (updated every day at 21:30 Bangladesh time by a GitHub Actions job; see "The live website" below).

**Status:** student capstone (BSc Software Engineering), working prototype. The code runs end to end and its tests pass. It runs on 76 days of real, official DGHS reports (4 Sep to 29 Nov 2026). The older official archive (2019 to 2026) could not be downloaded because the DGHS server was down, so the models are **trained on community datasets** (2019 to 2024, unverified secondary data) and **tested on the official 2026 weeks**. On that test no model chosen in advance beat the simple persistence baseline. The site shows the most accurate method other than persistence on those test weeks (about 2 to 7% worse than persistence at 1 week ahead, 9 to 21% better at 2 weeks ahead) and says so on the Forecast page (see `docs/community_study.md` and `docs/final_report.md`). The synthetic numbers in most tests are made by a formula and are never real data; `tests/test_real_pdfs.py` uses real DGHS PDFs.

**This is decision support, not an official warning.** Forecasts are statistical estimates. Factors shown are associations, not causes.

## What it does

- Downloads DGHS daily dengue press-release PDFs automatically, keeps every original file with its hash, and never downloads the same file twice.
- Reads the numbers for ten regions (8 divisions, with Dhaka Division split into Dhaka North City Corporation, Dhaka South City Corporation and the rest of Dhaka Division). Since 26 Oct 2026 DGHS reports only 8 divisions, with Dhaka including the city corporations; the system keeps one consistent "Dhaka Division (including city corporations)" series across both formats.
- Checks every report: the regions must add up to the report's own national total, and year-to-date totals must not go down. A report that fails goes to a review queue, not into the forecasts.
- Builds weekly totals. A missing report is never counted as zero; a week with missing days is either rebuilt from the year-to-date totals or marked incomplete.
- Fetches daily weather (Open-Meteo, NASA POWER as backup).
- Compares two baselines (persistence, seasonal naive) with four models (Poisson regression, Ridge on log counts, Random Forest, gradient boosting with Poisson loss) using a walk-forward backtest.
- Issues 1 and 2 week forecasts. Until an admin approves a model, it uses the persistence baseline.
- Turns forecasts into risk levels, with a rule that High needs two updates in a row, and writes English and Bangla advisories.
- Watches its own errors: if the approved model is worse than persistence for a region recently, it falls back to persistence and records why.
- Trains models on community data (2019 to 2024) and tests them once on official DGHS 2026 weeks; a model is used live only if it beat persistence on that test.
- Shows a weather-based "conditions favour mosquito breeding" indicator (Low / Medium / High) per division. It is weather only, not a case count.
- Shows how old the data is. As data gets older the forecast range shown gets wider, and after 14 days forecasts are marked "not reliable".
- Shows it all on a website: Overview, Regional Explorer, Forecast Center, Mosquito conditions, Model study and Admin (laptop only).

It does not diagnose anyone, use patient-level data, or replace DGHS, IEDCR or any official warning.

## How it is built

```
config/settings.toml        every tunable number (thresholds, rules, source URLs)
backend/denguewatch/
  ingest/    DGHS discovery + download, PDF parser, CSV import, weather
  data/      validation, weekly totals, data quality report
  features/  weekly feature table (past information only)
  models/    baselines, candidate models, backtest, model registry, live forecasts
  monitoring/ forecast evaluation, fallback rule, drift rule
  risk/      thresholds, two-update rule, advisories, alerts
  pipeline/  the daily job (lock, job log, step order)
  api/       FastAPI app and admin login
backend/tests/              automated tests (synthetic data only)
frontend/                   React + Vite website (JavaScript, Recharts)
scripts/                    scheduler helpers (Windows Task Scheduler, cron)
docs/                       decisions log, data audit, reports
```

Two separate processes share one database (SQLite, WAL mode):
1. **The daily job** (`python -m denguewatch run-daily`) does all collecting, checking, forecasting and monitoring. Windows Task Scheduler starts it on a laptop; cron starts it on a server. It is the only thing that writes data.
2. **The website** (FastAPI + React) only reads, plus the admin actions. If a run fails, the site keeps showing the last good results with a "data may be out of date" warning.

## Set up on your laptop (Windows, PowerShell)

You need Python 3.11 or newer, Node.js 20 or newer, and Git.

```powershell
git clone https://github.com/insane-rifat/Dengue-Outbreak-Forcasting-and-Early-Warning-system.git
cd Dengue-Outbreak-Forcasting-and-Early-Warning-system
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements.txt
cd frontend; npm install; cd ..
```

Create the admin password:

```powershell
copy .env.example .env
cd backend
python -m denguewatch hash-password     # type a password, copy the line it prints
```

Open `.env` and paste that line after `DENGUEWATCH_ADMIN_PASSWORD_HASH=`. Also replace the session secret with any long random text. Never commit `.env`.

On macOS or Linux use `source .venv/bin/activate` and `cp` instead of `copy`.

## Run it

All commands below are run from the `backend` folder with the virtual environment active.

1. **Check the code works:** `python -m pytest -q` (about 2 minutes; all 33 tests should pass).
2. **Collect data:** `python -m denguewatch run-daily`. The first run downloads every report in the DGHS archive (around 1,900 PDFs at one per second, so allow about an hour) and the weather history. Later runs only fetch what is new.
   - To try it on a few files first: `python -m denguewatch collect --limit 20`, then `python -m denguewatch run-daily --offline`.
3. **See what came in:** `python -m denguewatch quality-report` lists each region's date range, missing days and the review queue.
4. **Start the API:** `uvicorn denguewatch.api.main:app --reload`, then open http://localhost:8000/docs to see every endpoint.
5. **Start the website** in a second window: `cd frontend`, `npm run dev`, then open http://localhost:5173.
   - For a demo you can instead run `npm run build` once; the API at http://localhost:8000 then serves the website too.
6. **Schedule the daily job (Windows):** `powershell -ExecutionPolicy Bypass -File scripts\register_task.ps1`. It runs at 10:00 every day and at log-in, so a day missed while the laptop was off is caught up.

### Load the saved datasets (fastest start)

```powershell
python -m denguewatch load-seed            # official 2026 figures, weather 2019-2026, community data 2019-2024
python -m denguewatch community-study      # about 6 minutes: train on community, test on official 2026
python -m denguewatch run-daily --offline  # weekly totals, forecasts, risk
```

`load-seed` reads `data/seed/` (see `data/seed/README.md`). Running it twice adds nothing.

### The live website (GitHub Pages)

`.github/workflows/site.yml` runs every day, on every push to `main`, and by hand (Actions tab, "Daily update and website", "Run workflow"). It restores yesterday's database, collects new DGHS reports and weather, runs the daily pipeline, exports every public API answer as JSON (`python -m denguewatch export-static`), builds the React site in static mode and publishes it to the `gh-pages` branch. If DGHS is down, it still publishes the last good data, and the site shows the data age. The public site is read-only; the Admin page only works on the laptop version.

To build the same static site on your laptop: `bash scripts/build_site.sh` (add `OFFLINE=1` to skip internet steps), then open `frontend/dist/index.html` through any static server, for example `cd frontend/dist; python -m http.server`.

### Choosing a model (Gate 2)

```powershell
python -m denguewatch train-candidate --level national    # all years
python -m denguewatch train-candidate --level regional    # years where all ten regions exist
python -m denguewatch list-models
python -m denguewatch approve-model <ID> --by "your name"
```

`train-candidate` runs the backtest and saves every model as a candidate with its scores. It never deploys anything. Only an approved model is used for live forecasts; until then the system uses persistence. You can also approve from the Admin page.

## How to verify the important rules

| Rule | How to check |
|---|---|
| Collecting twice adds nothing | Run `run-daily` twice; the second run reports `downloaded: 0`. Test: `test_import_twice_adds_nothing`, `test_store_document_is_idempotent`, `test_daily_job_offline_and_idempotent` |
| Missing is never zero | Test: `test_missing_day_never_zero`, `test_week_incomplete_when_no_ytd`, `test_missing_week_is_a_gap_not_zero` |
| Revised figures keep the old version | Test: `test_revision_keeps_old_version` |
| Original forecasts are never overwritten | Forecasts are stored once per region, week and horizon. Test: `test_daily_job_offline_and_idempotent` |
| No future data in features or training | Test: `test_features_do_not_use_the_future`, `test_walk_forward_never_trains_on_future` |
| A failed step does not damage results | Test: `test_failed_step_skips_dependents`, `test_lock_prevents_overlap` |
| Admin pages need a login | Test: `test_api` |

## Known limits of this version

- Training data is community (secondary, unverified) data; only about ten official weeks exist for testing, so the model comparison is indicative only.
- The PDF reader is tested on the two 2026 layouts only. Reports from 2019 to Sep 2026 may use other layouts; any it cannot read fail the sum check and go to the review queue. See `docs/data_audit.md`.
- A week is an ISO week (Monday to Sunday, by report date) until the audit confirms how DGHS defines its EPI weeks.
- Weather uses one point per region; both Dhaka city corporations share the same weather.
- The Regional Explorer shows a simple grid of regions, not yet a district map.
- Forecast correction is switched off. It may only be switched on if a historical replay shows it helps.
- Bangla text needs checking by a native speaker before any public use.

## Data sources and credits

- DGHS (Directorate General of Health Services) daily dengue press releases: official data, used for testing, live forecasts and monitoring.
- Community datasets, used only for training and for risk thresholds where official history is missing, always labelled unverified: a Kaggle-style daily division file uploaded by the project owner (2019 to 2021) and Mendeley Data z5mvwrfgsz (2022 to 2024, CC BY 4.0). Provenance: `data/seed/community/raw/`.
- Weather: [Open-Meteo](https://open-meteo.com/) (CC BY 4.0), backup [NASA POWER](https://power.larc.nasa.gov/).
