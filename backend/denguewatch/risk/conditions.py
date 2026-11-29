"""Weather-based "conditions favour mosquito breeding" indicator (Low / Medium / High).

This looks ONLY at weather: weekly mean temperature, mean humidity and recent rain. It is not
a case count, not a forecast and not a risk level. Warm, humid weeks after rain are known to
suit Aedes mosquitoes; this indicator says how many of those three conditions were met.
It does not claim that weather causes dengue cases.

Scores (all numbers in config/settings.toml, section [conditions]):
- temperature: 1 if the weekly mean is in the favourable range, 0.5 if in the partial range
- humidity:    1 if mean humidity >= favourable, 0.5 if >= partial
- rain:        1 if rain over the last N weeks >= favourable mm, 0.5 if >= partial mm
Total 0-3: High if >= high_score (3, all fully met), Medium if >= medium_score, else Low.
A week with missing weather data gets no level (it is never treated as zero rain).
"""
from __future__ import annotations

import pandas as pd
from sqlalchemy.orm import Session

from ..config import get_settings
from ..features.build import weekly_weather
from ..regions import DIVISION_CODES, NATIONAL, series_name


def _part(value, fav, partial, higher_is_better=True) -> float | None:
    if value is None or pd.isna(value):
        return None
    if higher_is_better:
        return 1.0 if value >= fav else 0.5 if value >= partial else 0.0
    return None


def score_week(temp, hum, rain_recent, cfg: dict) -> dict:
    lo, hi = cfg.get("temp_favourable_c", [25.0, 32.0])
    plo, phi = cfg.get("temp_partial_c", [22.0, 34.0])
    t = None if pd.isna(temp) else (1.0 if lo <= temp <= hi else 0.5 if plo <= temp <= phi else 0.0)
    h = _part(hum, cfg.get("humidity_favourable_pct", 70.0), cfg.get("humidity_partial_pct", 60.0))
    r = _part(rain_recent, cfg.get("rain_favourable_mm", 20.0), cfg.get("rain_partial_mm", 5.0))
    if None in (t, h, r):
        return {"score": None, "level": None, "parts": {"temperature": t, "humidity": h, "rain": r}}
    total = t + h + r
    level = "High" if total >= cfg.get("high_score", 2.5) else "Medium" if total >= cfg.get("medium_score", 1.5) else "Low"
    return {"score": total, "level": level, "parts": {"temperature": t, "humidity": h, "rain": r}}


def conditions_table(session: Session, regions=None) -> pd.DataFrame:
    cfg = get_settings().section("conditions")
    regions = regions or [*DIVISION_CODES, NATIONAL]
    w = weekly_weather(session)
    if w.empty:
        return pd.DataFrame()
    n = int(cfg.get("rain_window_weeks", 2))
    rows = []
    for region, g in w[w["region"].isin(regions)].groupby("region"):
        g = g.sort_values("week_start").set_index("week_start")
        full = pd.date_range(g.index.min(), g.index.max(), freq="7D")
        g = g.reindex(full)
        rain_recent = g["rain_sum"].rolling(n, min_periods=n).sum()  # NaN if any week is missing
        for wk, r in g.iterrows():
            s = score_week(r["temp_mean"], r["humidity_mean"], rain_recent.loc[wk], cfg)
            rows.append({"region": region, "name": series_name(region), "week_start": wk.date().isoformat(),
                         "temp_mean": None if pd.isna(r["temp_mean"]) else round(float(r["temp_mean"]), 1),
                         "humidity_mean": None if pd.isna(r["humidity_mean"]) else round(float(r["humidity_mean"]), 1),
                         f"rain_last_{n}_weeks_mm": None if pd.isna(rain_recent.loc[wk]) else round(float(rain_recent.loc[wk]), 1),
                         **s})
    return pd.DataFrame(rows)


def latest_conditions(session: Session) -> dict:
    t = conditions_table(session)
    out = {"label": "Weather conditions for mosquito breeding (not a case count, not a forecast)",
           "note": "Based only on temperature, humidity and recent rain. It does not say that weather causes dengue cases.",
           "regions": []}
    if t.empty:
        return out
    t = t[t["level"].notna()]
    for region, g in t.groupby("region"):
        last = g.sort_values("week_start").iloc[-1].to_dict()
        last["recent"] = g.sort_values("week_start").tail(8)[["week_start", "level", "score"]].to_dict(orient="records")
        out["regions"].append(last)
    out["week_start"] = max((r["week_start"] for r in out["regions"]), default=None)
    return out
