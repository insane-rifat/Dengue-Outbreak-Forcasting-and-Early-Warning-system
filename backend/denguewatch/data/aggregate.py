"""Build weekly totals from accepted daily rows.

A week (ISO, Monday to Sunday, by report date) is "complete" when either:
- all 7 days have an observed 24-hour value  -> method "daily_sum", or
- the year-to-date total is known on the last day of this week and of the
  previous week, in the same calendar year -> method "ytd_diff".
  This still works when a daily report in between is missing.
Otherwise the week is stored with admissions = NULL and complete = False.
Incomplete weeks are never used for training or evaluation.
"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import DailyAdmission, WeeklyAdmission
from ..regions import DHAKA_DIV_TOTAL, DHAKA_PARTS


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def daily_frame(session: Session) -> pd.DataFrame:
    rows = session.execute(
        select(DailyAdmission.report_date, DailyAdmission.region, DailyAdmission.admissions_24h,
               DailyAdmission.admissions_ytd, DailyAdmission.status)
        .where(DailyAdmission.is_current.is_(True))
    ).all()
    df = pd.DataFrame(rows, columns=["report_date", "region", "admissions_24h", "admissions_ytd", "status"])
    if not df.empty:
        df["report_date"] = pd.to_datetime(df["report_date"]).dt.date
    return df


def add_derived_dhaka_total(daily: pd.DataFrame) -> pd.DataFrame:
    """Add DHAKA_DIV_TOTAL = DNCC + DSCC + DHAKA_DIV for dates that report the three parts.

    This gives one consistent 8-division series across the 10-region layout (to 25 Oct 2026)
    and the 8-division layout (from 26 Oct 2026). A sum is only formed when all three parts
    have a value; otherwise that metric stays missing. Dates that already report
    DHAKA_DIV_TOTAL directly are left alone.
    """
    if daily.empty:
        return daily
    obs = daily[daily["status"] == "observed"]
    have_total = set(obs.loc[obs["region"] == DHAKA_DIV_TOTAL, "report_date"])
    parts = obs[obs["region"].isin(DHAKA_PARTS) & ~obs["report_date"].isin(have_total)]
    rows = []
    for d, g in parts.groupby("report_date"):
        if len(g) != len(DHAKA_PARTS):
            continue
        row = {"report_date": d, "region": DHAKA_DIV_TOTAL, "status": "observed"}
        for col in ("admissions_24h", "admissions_ytd"):
            vals = g[col]
            row[col] = None if vals.isna().any() else int(vals.sum())
        rows.append(row)
    if not rows:
        return daily
    return pd.concat([daily, pd.DataFrame(rows)], ignore_index=True)


def compute_weeks(daily: pd.DataFrame) -> pd.DataFrame:
    """Pure function: daily rows -> one row per region and week."""
    out = []
    daily = add_derived_dhaka_total(daily)
    if daily.empty:
        return pd.DataFrame(columns=["region", "week_start", "admissions", "days_observed", "method", "complete"])
    obs = daily[daily["status"] == "observed"]
    for region, g in obs.groupby("region"):
        g = g.set_index("report_date")
        ytd = g["admissions_ytd"].dropna()
        daily24 = g["admissions_24h"].dropna()
        first, last = min(g.index), max(g.index)
        ws = week_start(first)
        while ws <= last:
            days = [ws + timedelta(days=i) for i in range(7)]
            present = [d for d in days if d in daily24.index]
            end, prev_end = days[-1], ws - timedelta(days=1)
            if len(present) == 7:
                value, method = int(sum(int(daily24[d]) for d in days)), "daily_sum"
            elif end in ytd.index and prev_end in ytd.index and end.year == prev_end.year:
                value, method = int(ytd[end] - ytd[prev_end]), "ytd_diff"
            else:
                value, method = None, "incomplete"
            out.append({"region": region, "week_start": ws, "admissions": value,
                        "days_observed": len(present), "method": method, "complete": value is not None})
            ws += timedelta(days=7)
    return pd.DataFrame(out)


def rebuild_weekly(session: Session) -> dict:
    """Recompute all weeks and upsert. Cheap enough to redo fully for ~10 regions x ~400 weeks."""
    weeks = compute_weeks(daily_frame(session))
    existing = {(w.region, w.week_start): w for w in session.scalars(select(WeeklyAdmission))}
    stats = {"weeks": len(weeks), "complete": int(weeks["complete"].sum()) if len(weeks) else 0, "changed": 0}
    for row in weeks.itertuples(index=False):
        iso = row.week_start.isocalendar()
        key = (row.region, row.week_start)
        w = existing.get(key)
        admissions = None if row.admissions is None or pd.isna(row.admissions) else int(row.admissions)
        if w is None:
            session.add(WeeklyAdmission(region=row.region, week_start=row.week_start, iso_year=iso[0], iso_week=iso[1],
                                        admissions=admissions, days_observed=int(row.days_observed),
                                        method=row.method, complete=bool(row.complete)))
            stats["changed"] += 1
        elif (w.admissions, w.method, w.days_observed) != (admissions, row.method, int(row.days_observed)):
            w.admissions, w.method, w.days_observed, w.complete = admissions, row.method, int(row.days_observed), bool(row.complete)
            stats["changed"] += 1
    session.flush()
    return stats


def weekly_frame(session: Session, complete_only: bool = False) -> pd.DataFrame:
    q = select(WeeklyAdmission.region, WeeklyAdmission.week_start, WeeklyAdmission.admissions,
               WeeklyAdmission.complete, WeeklyAdmission.method, WeeklyAdmission.days_observed)
    if complete_only:
        q = q.where(WeeklyAdmission.complete.is_(True))
    df = pd.DataFrame(session.execute(q).all(),
                      columns=["region", "week_start", "admissions", "complete", "method", "days_observed"])
    if not df.empty:
        df["week_start"] = pd.to_datetime(df["week_start"])
    return df.sort_values(["region", "week_start"]).reset_index(drop=True)
