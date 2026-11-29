"""Issue live forecasts 1 and 2 weeks ahead from the latest complete week.

Which model is used, per level (national / regional) and horizon:
1. the approved model version, unless the fallback rule is active for that region,
2. otherwise persistence (the safe baseline), with the reason recorded.

Forecasts are stored once per (region, origin week, horizon). Running again
for the same week adds nothing and never overwrites the original value.
"""
from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import Forecast
from ..monitoring.rules import fallback_active
from ..regions import NATIONAL
from .candidates import Persistence, add_seasonal_columns
from .registry import approved_version, feature_table, load_model


def _explain(model, row: pd.DataFrame) -> list[dict]:
    """Per-feature contributions for linear models (exact on the model's own scale); otherwise a plain note."""
    try:
        pipe = model.model
        scaler, lin = pipe[0], pipe[-1]
        x = model._X(row)[0]
        z = (x - scaler.mean_) / scaler.scale_
        contrib = z * lin.coef_
        names = list(model.cols) + [f"region={r}" for r in (model.regions if len(model.regions) > 1 else [])]
        order = np.argsort(-np.abs(contrib))[:5]
        return [{"feature": names[i], "contribution": float(contrib[i])} for i in order]
    except Exception:
        return []


def _persistence_band(session: Session, level: str, horizon: int) -> dict:
    """Error band of the persistence baseline from the newest backtest that has one."""
    from ..db import ModelVersion
    for mv in session.scalars(select(ModelVersion).where(ModelVersion.level == level, ModelVersion.horizon == horizon,
                                                         ModelVersion.model_type == "persistence")
                              .order_by(ModelVersion.id.desc())):
        band = json.loads(mv.backtest_scores or "{}").get("band") or {}
        if band:
            return band
    return {}


def issue_forecasts(session: Session) -> dict:
    horizons = get_settings().section("models").get("horizons", [1, 2])
    stats = {"issued": 0, "already_issued": 0, "fallback": 0, "skipped": []}
    handled: set[str] = set()
    tables = {level: feature_table(session, level) for level in ("national", "division", "regional")}
    newest = max((t["week_start"][t["y"].notna()].max() for t in tables.values() if not t.empty and t["y"].notna().any()),
                 default=None)
    for level, feats in tables.items():
        if feats.empty:
            stats["skipped"].append(f"{level}: no complete weeks yet")
            continue
        feats = add_seasonal_columns(feats, horizons)
        for region, g in feats.groupby("region"):
            if region in handled:
                continue  # already forecast at a higher-priority level (national, then division)
            handled.add(region)
            g = g[g["y"].notna()]
            if g.empty:
                continue
            row = g.sort_values("week_start").tail(1)
            origin = row["week_start"].iloc[0]
            if newest is not None and origin < newest:
                # This series is no longer reported (e.g. DNCC/DSCC after 25 Oct 2026). Do not
                # issue an out-of-date forecast for it.
                stats["skipped"].append(f"{region}: latest complete week {origin.date()} is older than {newest.date()}")
                continue
            for h in horizons:
                target = (origin + pd.Timedelta(weeks=h)).date()
                mv = approved_version(session, level, h)
                use_fallback, reason = False, None
                model, name = None, "persistence"
                if mv is None:
                    reason = "no approved model yet; using persistence baseline"
                elif fallback_active(session, region, h):
                    use_fallback, reason = True, "fallback rule active: approved model was worse than persistence recently"
                else:
                    try:
                        model, name = load_model(mv), mv.model_type
                        needed = [c for c in model.required() if c in row.columns]
                        if row[needed].isna().any(axis=None):
                            model, name, use_fallback = None, "persistence", True
                            reason = "inputs incomplete for the approved model (missing weeks); using persistence"
                    except FileNotFoundError as exc:
                        model, use_fallback, reason = None, True, f"{exc}; using persistence"
                if model is None:
                    model = Persistence()
                    if pd.isna(row["lag_1"].iloc[0]):
                        stats["skipped"].append(f"{region} h{h}: latest week missing")
                        continue
                current = session.scalar(select(Forecast).where(Forecast.region == region, Forecast.horizon == h,
                                                                Forecast.issued_for_week == origin.date(),
                                                                Forecast.is_current.is_(True)))
                if current is not None and current.model_name == name:
                    stats["already_issued"] += 1
                    continue
                if current is not None:
                    # The live model changed (e.g. a newly approved method). Keep the earlier forecast
                    # unchanged as history and add the new one as the current version.
                    current.is_current = False
                    stats["new_versions"] = stats.get("new_versions", 0) + 1
                value = float(model.predict(row)[0])
                band = json.loads(mv.backtest_scores).get("band", {}) if (mv and name == mv.model_type and mv.backtest_scores) else {}
                band_note = None
                if not band and name == "persistence":
                    band = _persistence_band(session, level, h)
                    band_note = "80% range from the community-data backtest of persistence" if band else None
                lo = hi = None
                if band:
                    lo = max(0.0, math.expm1(math.log1p(value) + band["log_lo"]))
                    hi = math.expm1(math.log1p(value) + band["log_hi"])
                expl = {"model": name, "note": reason, "interval_note": band_note,
                        "top_factors": _explain(model, row) if name in ("poisson", "ridge_log") else [],
                        "last_week_admissions": float(row["lag_1"].iloc[0])}
                if not pd.isna(row["lag_2"].iloc[0]) and row["lag_2"].iloc[0] > 0:
                    expl["last_weekly_change_pct"] = 100.0 * (row["lag_1"].iloc[0] / row["lag_2"].iloc[0] - 1)
                session.add(Forecast(region=region, issued_for_week=origin.date(), target_week_start=target, horizon=h,
                                     model_name=name, model_version_id=mv.id if (mv and name == mv.model_type) else None,
                                     original_value=value, corrected_value=None, lower_80=lo, upper_80=hi,
                                     used_fallback=use_fallback, explanation=json.dumps(expl)))
                stats["issued"] += 1
                stats["fallback"] += int(use_fallback)
    session.commit()
    return stats
