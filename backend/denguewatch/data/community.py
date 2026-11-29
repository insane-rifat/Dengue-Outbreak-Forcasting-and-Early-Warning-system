"""Community (secondary, unverified) dengue data, used ONLY for training and thresholds.

Source file: data/seed/community/combined_division_daily.csv, built by the data-audit thread from
- the user-uploaded Kaggle-style file (8 divisions, daily, 2019-08-27 to 2021-12-30 used), and
- Mendeley dataset z5mvwrfgsz (8 divisions, daily, 2022 to 2024, CC BY 4.0).
Rows with verified=True are official DGHS 2026 rows; we ignore them here because official data
enters through the normal validated pipeline. Dhaka in these files is the whole division
including the city corporations (DHAKA_DIV_TOTAL).

Rules kept: a week is complete only if all 7 days have a value (no year-to-date totals exist in
these files to fill gaps); the national series is the sum of the 8 divisions only when all 8
are complete that week. Nothing is filled in.
"""
from __future__ import annotations

from datetime import timedelta

import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..db import CommunityWeekly
from ..regions import DIVISION_CODES, NATIONAL


def load_community_daily(path) -> pd.DataFrame:
    df = pd.read_csv(path, parse_dates=["date"])
    df = df[(df["verified"].astype(str).str.lower() != "true") & df["region"].isin(DIVISION_CODES)]
    return df.dropna(subset=["admissions_24h"])


def community_weeks(daily: pd.DataFrame) -> pd.DataFrame:
    d = daily.copy()
    d["week_start"] = (d["date"] - pd.to_timedelta(d["date"].dt.weekday, unit="D")).dt.date
    g = d.groupby(["region", "week_start"])
    w = pd.DataFrame({
        "days": g["date"].nunique(),
        "sum": g["admissions_24h"].sum(),
        "sources": g["source"].agg(lambda s: ",".join(sorted(set(s)))),
    }).reset_index()
    w["complete"] = w["days"] == 7
    w["admissions"] = w["sum"].where(w["complete"])
    wide = w.pivot(index="week_start", columns="region", values="admissions")
    nat = wide[DIVISION_CODES].dropna() if set(DIVISION_CODES) <= set(wide.columns) else pd.DataFrame()
    nat_rows = pd.DataFrame({"region": NATIONAL, "week_start": nat.index, "admissions": nat.sum(axis=1).values,
                             "days": 7, "complete": True, "sources": "sum of 8 divisions"}) if len(nat) else pd.DataFrame()
    out = pd.concat([w[["region", "week_start", "admissions", "days", "complete", "sources"]], nat_rows], ignore_index=True)
    return out.sort_values(["region", "week_start"]).reset_index(drop=True)


def load_community(session: Session, path) -> dict:
    """Replace the community_weekly table from the CSV (it is a derived table, safe to rebuild)."""
    weeks = community_weeks(load_community_daily(path))
    session.execute(delete(CommunityWeekly))
    for r in weeks.itertuples(index=False):
        session.add(CommunityWeekly(region=r.region, week_start=r.week_start,
                                    admissions=None if pd.isna(r.admissions) else int(r.admissions),
                                    days_observed=int(r.days), complete=bool(r.complete), sources=r.sources))
    session.commit()
    return {"weeks": len(weeks), "complete": int(weeks["complete"].sum()),
            "first": str(weeks["week_start"].min()), "last": str(weeks["week_start"].max())}


def community_frame(session: Session) -> pd.DataFrame:
    rows = session.execute(select(CommunityWeekly.region, CommunityWeekly.week_start, CommunityWeekly.admissions,
                                  CommunityWeekly.complete)).all()
    df = pd.DataFrame(rows, columns=["region", "week_start", "admissions", "complete"])
    if not df.empty:
        df["week_start"] = pd.to_datetime(df["week_start"])
        df.loc[~df["complete"], "admissions"] = None
    return df.sort_values(["region", "week_start"]).reset_index(drop=True)
