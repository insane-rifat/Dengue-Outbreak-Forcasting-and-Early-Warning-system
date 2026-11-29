# Data audit (Phase 1)

Everything here was collected automatically by the scripts in `scripts/`. Originals are kept unchanged with
sha256 hashes and source URLs. Missing values are left empty, never 0.

| File | What it is | Trust |
|---|---|---|
| `output/dghs_daily_parsed.csv` | DGHS daily press releases 4 Sep to 29 Nov 2026 (78 PDFs), per region and national | Official. 77/78 pass sum checks |
| `output/news_national_daily.csv` | National daily figures from UNB news articles (DGHS numbers copied by UNB), 2023 onward | Use rows with `ytd_check=pass` |
| `output/combined_division_daily.csv` | One tidy table of daily admissions for the 8 divisions, 2019 to 2026, with a `source` and `verified` column | Only `dghs_official_2026` rows are verified |
| `output/weather_daily.csv` | Open-Meteo ERA5 daily weather, 10 regions, 2019-01-01 to 2026-11-22 | CC BY 4.0, "Weather data by Open-Meteo.com" |
| `output/weather_daily_nasa.csv` | NASA POWER backup copy of the same | |
| `output/pdf_inventory*.csv`, `output/download_manifest.csv`, `output/news_manifest.csv` | What was found and downloaded, with hashes | |
| `raw/secondary/*` | Community datasets (Mendeley z5mvwrfgsz daily 2022-24, Mendeley cgwjshkx5k monthly 2020-25, GitHub HEOC scrape 2026, user upload 2019-23) with `PROVENANCE.csv` | Cross-check / training with caveat |
| `samples/` | 8 real DGHS PDFs used as parser test files | |

Key findings
- The old DGHS archive (1,878 PDFs, 2019 to 3 Sep 2026) was offline (HTTP 502) during the whole audit on 29-30 Nov 2026. `scripts/download.py` resumes it when the server returns.
- DGHS changed format on 26 Oct 2026: before, 10 regions incl. DNCC and DSCC (English chart PDF); after, 8 divisions only (Bangla table) with Dhaka city merged into Dhaka division. The combined table therefore uses 8 divisions (`DHAKA_DIV_TOTAL`).
- No official report on the DGHS list for 18 and 21 to 27 Sep and 9 to 10 Oct 2026.
- Community daily data (Mendeley vs user upload) agree on about 95% of division-days; 24 all-zero days in the upload are treated as missing.
- One DGHS report (9 Sep 2026) printed Rajshahi's daily count under Rangpur; regional YTD decreases should be flagged for review.
