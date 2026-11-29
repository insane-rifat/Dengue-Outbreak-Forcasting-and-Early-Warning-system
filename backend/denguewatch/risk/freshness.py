"""How old is the data, and what does that mean for the forecasts shown?

Data age is the number of days since the newest accepted DGHS report. If DGHS stops publishing
(or our collector breaks), forecasts are still shown but:
- a label says how old the data is (fresh, ageing, stale, not reliable),
- the 80% interval shown is widened as the data gets older (display only; the stored original
  forecast is never changed),
- after `not_reliable_after_days` the forecast is marked "not reliable".
"""
from __future__ import annotations

import math
from datetime import date

from ..config import get_settings


def freshness(latest_report: date | None, today: date | None = None) -> dict:
    cfg = get_settings().section("freshness")
    today = today or date.today()
    if latest_report is None:
        return {"age_days": None, "label": "no data", "reliable": False, "widen_factor": None, "config": cfg}
    age = (today - latest_report).days
    fresh, ageing, limit = cfg.get("fresh_days", 3), cfg.get("ageing_days", 7), cfg.get("not_reliable_after_days", 14)
    label = "fresh" if age <= fresh else "ageing" if age <= ageing else "stale" if age <= limit else "not reliable"
    weeks_beyond = max(0.0, (age - fresh) / 7.0)
    return {"age_days": age, "label": label, "reliable": age <= limit,
            "widen_factor": 1.0 + float(cfg.get("widen_per_week", 0.5)) * weeks_beyond, "config": cfg}


def widen(value: float | None, lo: float | None, hi: float | None, factor: float | None) -> tuple:
    """Widen an interval around the forecast on the log scale. Returns (lo, hi) for display."""
    if value is None or lo is None or hi is None or not factor:
        return lo, hi
    c = math.log1p(value)
    return (max(0.0, math.expm1(c - (c - math.log1p(lo)) * factor)), math.expm1(c + (math.log1p(hi) - c) * factor))
