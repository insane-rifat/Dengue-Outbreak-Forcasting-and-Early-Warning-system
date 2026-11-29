# Seed datasets (committed so anyone can rebuild the system)

Collected by the data-audit thread on 29-30 Nov 2026. Every file keeps its source URL and SHA-256
(see the manifests and PROVENANCE.csv files). Missing values are empty, never 0.

| Folder | Contents | Trust |
|---|---|---|
| `official/dghs_daily_parsed.csv` | Numbers read from 78 official DGHS daily press-release PDFs, 4 Sep to 29 Nov 2026 (10 regions until 25 Oct, 8 divisions after) | **Official.** Used for testing and live forecasts |
| `official/download_manifest.csv`, `pdf_inventory*.csv` | Every PDF found/downloaded with URL, date, hash | |
| `community/combined_division_daily.csv` | Daily admissions for 8 divisions, 2019 to 2024 (community) plus 2026 official rows, with `source` and `verified` columns | Community rows are **unverified secondary data**, used only for training |
| `community/raw/` | Original community files: Mendeley z5mvwrfgsz (daily 2022-24, CC BY 4.0), Mendeley cgwjshkx5k (monthly), a GitHub HEOC scrape, and the user-uploaded Kaggle-style file, each with PROVENANCE.csv | |
| `weather/weather_daily.csv` | Open-Meteo ERA5 daily weather for 10 region points, 2019-01-01 to 2026-11-22 (CC BY 4.0, "Weather data by Open-Meteo.com") | |
| `weather/weather_daily_nasa.csv` | NASA POWER copy (backup source) | |
| `news/` | National daily figures copied from UNB news reports, cross-check only | |
| `AUDIT_README.md`, `audit_scripts/` | The audit's own notes and download/parse scripts | |

Load everything into a fresh database with `python -m denguewatch load-seed` (run from `backend/`).
