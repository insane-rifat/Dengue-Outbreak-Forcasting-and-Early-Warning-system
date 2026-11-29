# Phase 1 data audit (first findings, 29 Nov 2026)

Status: **partly done.** Recent 2026 data is in and checked. The 2019 to Sep 2026 history is listed but not yet downloaded, because the old DGHS file host was down all day.

## What we have now

| Item | Result |
|---|---|
| Reports downloaded and read | 78 PDFs from the newer DGHS list page, dated 4 Sep to 29 Nov 2026 (files on DGHS object storage) |
| Accepted by the pipeline | 76 report dates (after the audit fixed the date typo) |
| Sent to review | 2 dates (see below) |
| Missing dates (no report on the list) | 18 and 21 to 26 Sep, 9 and 10 Oct, 23 Nov 2026 |
| Complete weeks per series | 12 of 13 weeks (national and each division); the first week starts mid-week |

The audit thread's national figures match the national numbers reported by UNB news on every bulletin day it checked.

## Two report layouts in 2026

1. **English charts, 4 Sep to 25 Oct 2026.** A 10-page dashboard export. All ten regions, including DNCC, DSCC and Dhaka Division outside the city corporations. Region numbers are chart labels. A region with no bar on a day (for example Rajshahi and Sylhet on 4 Sep 24-hour admissions) is left empty, never zero.
2. **Bangla table, from 26 Oct 2026.** Eight divisions only. **Dhaka Division now includes both city corporations**; DNCC and DSCC are no longer reported separately. Six numbers per row: 24-hour admissions and deaths, year-to-date admissions and deaths, year-to-date discharged, currently admitted.

The parser (`backend/denguewatch/ingest/layouts_2026.py`) reads both layouts and gives exactly the same numbers as the audit thread's independent parse on four real PDFs (tests in `backend/tests/test_real_pdfs.py`).

## Problems the checks caught

- **Two reports claim 22 Nov 2026.** The report listed as 23 Nov prints the date 22 Nov, but its year-to-date total (174,840) equals 22 Nov's (173,473) plus its own 24-hour count (1,367). So it is the 23 Nov report with a typo in its printed date. The pipeline refused both until a person decided. The audit thread then used the year-to-date order to date it 23 Nov and recorded why; both weeks are now complete.
- **Rangpur year-to-date goes down:** 1,342 on 9 Sep, then 1,266 on 10 Sep. Checked by eye: the 9 Sep PDF really prints Rangpur 174 (24 hours) and 1,342 (year to date), while Rajshahi is missing that day. DGHS most likely put Rajshahi's figure under Rangpur and corrected it on 10 Sep. 10 and 11 Sep stay in review; a later improvement should also flag the day before a fall (here 9 Sep).

## What this means for the plan

- **Geography.** Since 26 Oct 2026, the ten-region split no longer exists in DGHS reports. For live forecasts the system now uses eight divisions plus national, with "Dhaka Division (including city corporations)". For earlier dates this series is the sum DNCC + DSCC + Dhaka (outside CC). DNCC and DSCC stay in the history but get no new forecasts.
- **Models and risk levels need the history.** About 12 weeks of one season cannot train or test a model, and risk thresholds need at least one earlier season. Until the 2021 to 2026 archive is downloaded, the live forecast is persistence (next week = last week) and risk levels show "–".

## Still to answer

1. Download the archive (about 1,720 PDFs, 13 Dec 2021 to 3 Sep 2026, plus 158 from 2019 to 2020) once dashboard.dghs.gov.bd works again, then check how far back the ten-region split goes and whether the older layout needs a third parser.
2. A person checks at least 10 extracted numbers by eye against the PDFs (Gate 1 requirement).
3. Cross-check against the Mendeley 2022 to 2024 daily set.
