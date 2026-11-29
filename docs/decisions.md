# Decisions log

One dated line per decision and its reason. This becomes the method chapter.

- 2026-11-29: Train only on DGHS daily press releases. Other datasets (e.g. Mendeley daily 2022-24) are cross-checks only. Reason: they are copies of DGHS figures with coarser regions or unclear cleaning; an official source is easiest to defend.
- 2026-11-29: News-site copies of DGHS PDFs may fill dates the official archive lacks, with provenance recorded per file (`add-file --kind news_copy --provenance ...`).
- 2026-11-29: Two model levels: national (all years) and a pooled ten-region model (only weeks where all ten regions are reported). Reason: ten-region history may be short; one pooled model overfits less than ten separate ones.
- 2026-11-29: JavaScript (not TypeScript), Recharts, scikit-learn HistGradientBoostingRegressor (Poisson loss) instead of XGBoost, SQLite in WAL mode. Reason: fewer tools to learn and defend; no extra installs.
- 2026-11-29: The daily job is a separate command, not inside the web server. Reason: a website restart must not stop data collection, and two web workers must not run jobs twice.
- 2026-11-29: Until an admin approves a model, live forecasts use persistence. Reason: only validated models may be shown; persistence is the honest default.
- 2026-11-29: Weekly totals use ISO weeks (Monday to Sunday) by report date. Provisional until the audit confirms the DGHS EPI-week definition. Weeks with a missing day are rebuilt from year-to-date differences when both week ends are known in the same year; otherwise they stay incomplete.
- 2026-11-29: A report is accepted only if regions sum exactly to its own national total (24-hour and year-to-date) and year-to-date never falls. Everything else goes to review.
- 2026-11-29: Risk uses the 1-week forecast; thresholds are each region's 75th and 90th percentiles of in-season (June to November) weeks in training years; High needs two consecutive High updates. Pending Gate 3 review.
- 2026-11-29: Forecast ratio correction is off. Fallback to persistence is on (window 6 weeks). Drift warnings need 3 same-direction errors outside the 80% backtest band and do not change forecasts.
- 2026-11-29: Password hashing uses scrypt from the Python standard library and a signed cookie, so no extra auth library is needed.
- 2026-11-29: DGHS stopped splitting Dhaka city corporations on 26 Oct 2026. Added series DHAKA_DIV_TOTAL (reported directly from 26 Oct; derived as DNCC + DSCC + Dhaka outside CC before that, only when all three parts are known). Live forecasts skip any series that is no longer reported. Pending the owner's Gate 1 decision.
- 2026-11-29: When two different reports claim the same date (e.g. a typo in a PDF's printed date), neither is used until a person decides. The PDF's printed date otherwise wins over the list date.
- 2026-11-29: A region missing from a report (no bar in a chart) stays missing; the report is still accepted if the regions that are present add up exactly to the printed national total.
