from datetime import date, timedelta

import pandas as pd
from sqlalchemy import func, select

from conftest import synthetic_daily, to_csv
from denguewatch.data.aggregate import compute_weeks, rebuild_weekly, weekly_frame
from denguewatch.data.validate import check_report
from denguewatch.db import DailyAdmission, WeeklyAdmission
from denguewatch.ingest.process import import_csv


def test_sum_mismatch_goes_to_review():
    from denguewatch.regions import REGION_CODES
    vals = {c: {"admissions_24h": 1, "admissions_ytd": 10} for c in REGION_CODES}
    vals["NATIONAL"] = {"admissions_24h": 11, "admissions_ytd": 100}
    res = check_report(vals)
    assert not res.ok and any("sum" in r for r in res.reasons)


def test_ytd_decrease_flagged():
    from denguewatch.regions import REGION_CODES
    vals = {c: {"admissions_24h": 1, "admissions_ytd": 10} for c in REGION_CODES}
    vals["NATIONAL"] = {"admissions_24h": 10, "admissions_ytd": 100}
    res = check_report(vals, previous_ytd={"DNCC": 50})
    assert not res.ok and any("fell" in r for r in res.reasons)


def test_import_twice_adds_nothing(session):
    content = to_csv(synthetic_daily(date(2024, 1, 1), date(2024, 1, 31)))
    first = import_csv(session, content, "a.csv", "synthetic test data")
    n = session.scalar(select(func.count()).select_from(DailyAdmission))
    second = import_csv(session, content, "a.csv", "synthetic test data")
    assert first["accepted_dates"] == 31
    assert second["duplicate_file"] is True
    assert session.scalar(select(func.count()).select_from(DailyAdmission)) == n


def test_missing_day_never_zero(session):
    gap = date(2024, 1, 10)
    content = to_csv(synthetic_daily(date(2024, 1, 1), date(2024, 1, 31), skip={gap}))
    import_csv(session, content, "b.csv", "synthetic")
    rows = session.scalars(select(DailyAdmission).where(DailyAdmission.report_date == gap)).all()
    assert rows == []  # nothing invented
    rebuild_weekly(session)
    wk = weekly_frame(session)
    # Week of 8 Jan 2024 (Mon) is missing one day; it is still complete via the year-to-date difference.
    w = wk[(wk.region == "DNCC") & (wk.week_start == pd.Timestamp(2024, 1, 8))].iloc[0]
    assert w.method == "ytd_diff" and w.complete


def test_week_incomplete_when_no_ytd():
    rows = [{"report_date": date(2024, 1, 1) + timedelta(days=i), "region": "DNCC",
             "admissions_24h": 5, "admissions_ytd": None, "status": "observed"} for i in range(14) if i != 3]
    weeks = compute_weeks(pd.DataFrame(rows))
    first = weeks.iloc[0]
    assert not first.complete and pd.isna(first.admissions)  # missing stays missing, not 0
    assert weeks.iloc[1].admissions == 35


def test_revision_keeps_old_version(session):
    rows = synthetic_daily(date(2024, 2, 1), date(2024, 2, 3))
    import_csv(session, to_csv(rows), "c.csv", "synthetic")
    # Revise one day: DNCC +5 on 2 Feb, national and later YTD adjusted so checks still pass.
    revised = []
    for r in rows:
        r = dict(r)
        if r["report_date"] >= "2024-02-02" and r["region"] in ("DNCC", "NATIONAL"):
            r["admissions_ytd"] += 5
            if r["report_date"] == "2024-02-02":
                r["admissions_24h"] += 5
        revised.append(r)
    import_csv(session, to_csv(revised), "c2.csv", "synthetic revision")
    versions = session.scalars(select(DailyAdmission).where(DailyAdmission.report_date == date(2024, 2, 2),
                                                           DailyAdmission.region == "DNCC")
                               .order_by(DailyAdmission.version)).all()
    assert len(versions) == 2
    assert versions[0].is_current is False and versions[1].is_current is True
    assert versions[1].admissions_24h == versions[0].admissions_24h + 5


def test_two_reports_claiming_same_date_go_to_review(session):
    rows = synthetic_daily(date(2024, 3, 1), date(2024, 3, 3))
    dup = [dict(r, admissions_24h=r["admissions_24h"] + 1, admissions_ytd=r["admissions_ytd"] + 1)
           for r in rows if r["report_date"] == "2024-03-02"]
    out = import_csv(session, to_csv(rows + dup), "dup.csv", "synthetic")
    assert "2024-03-02" in out["review_reasons"]
    assert session.scalars(select(DailyAdmission).where(DailyAdmission.report_date == date(2024, 3, 2))).all() == []


def test_eight_division_report_and_partial_24h():
    from denguewatch.regions import DIVISION_CODES, REGION_CODES
    eight = {c: {"admissions_24h": 2, "admissions_ytd": 20} for c in DIVISION_CODES}
    eight["NATIONAL"] = {"admissions_24h": 16, "admissions_ytd": 160}
    assert check_report(eight).ok
    ten = {c: {"admissions_24h": 1, "admissions_ytd": 10} for c in REGION_CODES}
    ten["SYLHET"]["admissions_24h"] = None  # no bar in the chart: stays missing
    ten["NATIONAL"] = {"admissions_24h": 9, "admissions_ytd": 100}
    assert check_report(ten).ok


def test_dhaka_total_is_derived_only_when_all_parts_known():
    from denguewatch.data.aggregate import add_derived_dhaka_total
    d = date(2026, 10, 1)
    daily = pd.DataFrame([
        {"report_date": d, "region": "DNCC", "admissions_24h": 5, "admissions_ytd": 50, "status": "observed"},
        {"report_date": d, "region": "DSCC", "admissions_24h": None, "admissions_ytd": 60, "status": "observed"},
        {"report_date": d, "region": "DHAKA_DIV", "admissions_24h": 7, "admissions_ytd": 70, "status": "observed"},
    ])
    out = add_derived_dhaka_total(daily)
    tot = out[out.region == "DHAKA_DIV_TOTAL"].iloc[0]
    assert tot.admissions_ytd == 180 and pd.isna(tot.admissions_24h)
