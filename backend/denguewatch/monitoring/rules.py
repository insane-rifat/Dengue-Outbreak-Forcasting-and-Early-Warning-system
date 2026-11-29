"""Match forecasts to actuals, then run the fallback rule and the drift rule.

Evaluation: a forecast is scored only when its target week is complete.
A missing actual is never treated as zero and never triggers anything.

Fallback rule (kept simple and explainable): for a region and horizon, over
the last N evaluated forecasts made by an ML model, if the model's mean
absolute error is larger than what persistence would have scored on the same
weeks, switch that region and horizon to persistence and record why. Switch
back when the model is no longer worse.

Drift rule: the last K evaluated errors are all on the same side (all over or
all under) AND each falls outside the model's own 80% backtest error band.
It writes a warning only; it does not change forecasts by itself.

Correction (ratio adjustment) is OFF by default (config monitoring.correction_enabled)
and not applied in this version: the plan requires a historical replay to show
it helps before it may be switched on.
"""
from __future__ import annotations

import json
import math

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import Forecast, ForecastEvaluation, ModelVersion, MonitorEvent, WeeklyAdmission


def _actual(session: Session, region: str, week) -> int | None:
    w = session.scalar(select(WeeklyAdmission).where(WeeklyAdmission.region == region, WeeklyAdmission.week_start == week))
    return w.admissions if (w is not None and w.complete) else None


def evaluate_forecasts(session: Session) -> dict:
    done = set(session.scalars(select(ForecastEvaluation.forecast_id)).all())
    stats = {"evaluated": 0, "waiting": 0}
    for f in session.scalars(select(Forecast)):
        if f.id in done:
            continue
        actual = _actual(session, f.region, f.target_week_start)
        if actual is None:
            stats["waiting"] += 1
            continue
        err = f.original_value - actual
        session.add(ForecastEvaluation(forecast_id=f.id, actual=actual, error=err, abs_error=abs(err)))
        stats["evaluated"] += 1
    session.commit()
    return stats


def _last_state(session: Session, region: str, horizon: int) -> str | None:
    ev = session.scalar(select(MonitorEvent).where(MonitorEvent.region == region, MonitorEvent.horizon == horizon,
                                                   MonitorEvent.kind.in_(["fallback_on", "fallback_off"]))
                        .order_by(MonitorEvent.id.desc()))
    return ev.kind if ev else None


def fallback_active(session: Session, region: str, horizon: int) -> bool:
    return _last_state(session, region, horizon) == "fallback_on"


def _evaluated(session: Session, region: str, horizon: int):
    return session.execute(
        select(Forecast, ForecastEvaluation).join(ForecastEvaluation, ForecastEvaluation.forecast_id == Forecast.id)
        .where(Forecast.region == region, Forecast.horizon == horizon).order_by(Forecast.target_week_start)
    ).all()


def run_rules(session: Session) -> dict:
    cfg = get_settings().section("monitoring")
    n = int(cfg.get("fallback_window_weeks", 6))
    k = int(cfg.get("drift_consecutive", 3))
    stats = {"fallback_on": 0, "fallback_off": 0, "drift_warnings": 0}
    pairs = session.execute(select(Forecast.region, Forecast.horizon).distinct()).all()
    for region, h in pairs:
        rows = _evaluated(session, region, h)
        ml = [(f, e) for f, e in rows if f.model_name != "persistence"]
        # Fallback rule
        if len(ml) >= n:
            recent = ml[-n:]
            model_mae = sum(e.abs_error for _, e in recent) / n
            pers_errs = []
            for f, e in recent:
                last = _actual(session, f.region, f.issued_for_week)
                if last is not None:
                    pers_errs.append(abs(last - e.actual))
            if len(pers_errs) == n:
                pers_mae = sum(pers_errs) / n
                state = _last_state(session, region, h)
                week = recent[-1][0].target_week_start
                if model_mae > pers_mae and state != "fallback_on":
                    session.add(MonitorEvent(region=region, horizon=h, kind="fallback_on", week_start=week,
                                             reason=f"Model MAE {model_mae:.1f} > persistence MAE {pers_mae:.1f} over last {n} weeks"))
                    stats["fallback_on"] += 1
                elif model_mae <= pers_mae and state == "fallback_on":
                    session.add(MonitorEvent(region=region, horizon=h, kind="fallback_off", week_start=week,
                                             reason=f"Model MAE {model_mae:.1f} <= persistence MAE {pers_mae:.1f} over last {n} weeks"))
                    stats["fallback_off"] += 1
        # Drift rule
        if len(ml) >= k:
            last_k = ml[-k:]
            f0 = last_k[-1][0]
            mv = session.get(ModelVersion, f0.model_version_id) if f0.model_version_id else None
            band = json.loads(mv.backtest_scores).get("band", {}) if (mv and mv.backtest_scores) else {}
            if band:
                log_err = [math.log1p(e.actual) - math.log1p(f.original_value) for f, e in last_k]
                outside = [le < band["log_lo"] or le > band["log_hi"] for le in log_err]
                same_side = all(le > 0 for le in log_err) or all(le < 0 for le in log_err)
                if all(outside) and same_side:
                    week = f0.target_week_start
                    seen = session.scalar(select(MonitorEvent.id).where(MonitorEvent.region == region, MonitorEvent.horizon == h,
                                                                        MonitorEvent.kind == "drift_warning", MonitorEvent.week_start == week))
                    if not seen:
                        side = "under" if log_err[0] > 0 else "over"
                        session.add(MonitorEvent(region=region, horizon=h, kind="drift_warning", week_start=week,
                                                 reason=f"Last {k} forecasts all {side}-forecast beyond the 80% backtest band"))
                        stats["drift_warnings"] += 1
    session.commit()
    return stats
