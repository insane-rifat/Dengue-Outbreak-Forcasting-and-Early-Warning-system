# Phase 1 data audit (in progress)

Status on 29 Nov 2026: **not finished.** No real report has been parsed yet. Gate 1 cannot be decided until this file has real coverage numbers.

## What is known

- The official DGHS archive page (https://dghs.gov.bd/pages/static-pages/dengue-press-release-gxrgtg-6a9eb4cc7a024513d1b8c896) lists about 1,878 PDF links: about 1,720 at `https://dashboard.dghs.gov.bd/osource/images/docs/vpr/YYYYMMDD_dengue_all.pdf` from 2021-12-13 to 2026-09-03, plus about 158 older 2019 to 2021 files under a `docs/Notice/` path. (Counted by the audit thread from the page; not yet downloaded.)
- Releases from 2026-09-04 onward appear on a separate DGHS "miscellaneous info" listing page. The collector must be pointed at it too once its format is checked.
- On 29 Nov 2026 the PDF host dashboard.dghs.gov.bd answered 502 Bad Gateway for every file, so downloads are being retried.
- One 2025 report read earlier is a text PDF (not a scan) with 24-hour and year-to-date admissions for DNCC, DSCC, "Dhaka Division (Out of CC)" and the other seven divisions.

## Still to answer (Gate 1)

1. First date with all ten regions reported.
2. Which years only split Dhaka vs outside Dhaka.
3. How stable the PDF layout is across years; which column is 24-hour vs year-to-date.
4. How zeros and missing days appear.
5. Extraction accuracy: at least 10 numbers checked by eye against the PDFs.
6. Agreement with the Mendeley 2022 to 2024 daily set (cross-check only).

## How the pipeline protects against a wrong parser

Every report must add up to its own national total. If the parser reads a wrong column, the sums fail and the report goes to the review queue (`python -m denguewatch quality-report`), so wrong numbers do not reach the forecasts.
