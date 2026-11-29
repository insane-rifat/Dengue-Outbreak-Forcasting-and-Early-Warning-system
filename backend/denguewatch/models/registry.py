"""Train candidate models, store them, and use only approved ones for live forecasts.

- train_candidates() trains every model on all complete data except held-out
  years, runs the walk-forward backtest, and saves a "candidate" row per model
  and horizon. It never deploys anything.
- approve(version_id) is the admin's decision (Gate 2). Only approved versions
  are used live. Until one is approved, live forecasts use persistence.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import joblib
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..data.aggregate import weekly_frame
from ..db import ModelVersion
from ..features.build import build_features, feature_columns, weekly_weather
from ..regions import DIVISION_CODES, NATIONAL, REGION_CODES

LEVEL_SERIES = {"national": [NATIONAL], "division": DIVISION_CODES, "regional": REGION_CODES}
from .backtest import error_band, run_backtest, skill_vs_persistence, summarise
from .candidates import CANDIDATES, make_model


def feature_table(session: Session, level: str) -> pd.DataFrame:
    weekly = weekly_frame(session)
    if weekly.empty:
        return pd.DataFrame()
    weekly.loc[~weekly["complete"], "admissions"] = None
    codes = LEVEL_SERIES[level]
    weekly = weekly[weekly["region"].isin(codes)]
    if level in ("regional", "division"):
        # Start from the first week where every series of this level has a complete value.
        wide = weekly.pivot(index="week_start", columns="region", values="admissions")
        full_weeks = wide.dropna().index
        if len(full_weeks) == 0:
            return pd.DataFrame()
        first = full_weeks.min()
        weekly = weekly[weekly["week_start"] >= first]
    horizons = get_settings().section("models").get("horizons", [1, 2])
    return build_features(weekly, weekly_weather(session), horizons)


def default_eval_window(features: pd.DataFrame) -> tuple[pd.Timestamp, pd.Timestamp] | None:
    """Evaluate on everything after the first full year of history, up to the held-out years."""
    if features.empty:
        return None
    holdout = get_settings().section("models").get("holdout_years", [])
    start = features["week_start"].min() + pd.Timedelta(weeks=int(get_settings().section("models").get("min_train_weeks", 52)))
    end_candidates = features.loc[~features["week_start"].dt.year.isin(holdout), "week_start"]
    if end_candidates.empty or start > end_candidates.max():
        return None
    return start, end_candidates.max()


def train_candidates(session: Session, level: str, refit_every: int = 4, model_names: list[str] | None = None) -> dict:
    feats = feature_table(session, level)
    window = default_eval_window(feats)
    if window is None:
        return {"level": level, "error": "not enough complete weeks to backtest"}
    horizons = get_settings().section("models").get("horizons", [1, 2])
    names = model_names or ["persistence", "seasonal_naive", *CANDIDATES]
    result = run_backtest(feats, horizons, *window, model_names=names, refit_every=refit_every)
    holdout = get_settings().section("models").get("holdout_years", [])
    train_rows = feats[~feats["week_start"].dt.year.isin(holdout)]
    model_dir = get_settings().path("model_dir")
    model_dir.mkdir(parents=True, exist_ok=True)
    stamp = date.today().isoformat()
    created = []
    for h in horizons:
        summ = summarise(result.predictions[result.predictions["horizon"] == h]) if not result.predictions.empty else pd.DataFrame()
        per_season = summarise(result.predictions[result.predictions["horizon"] == h].assign(
            season=lambda d: pd.to_datetime(d["target_week"]).dt.year), ["model", "season"]) if not result.predictions.empty else pd.DataFrame()
        for name in names:
            m = make_model(name)
            path = None
            if name in CANDIDATES:
                cols = feature_columns(train_rows)
                tr = train_rows.dropna(subset=cols + [f"target_{h}"])
                if len(tr) < 52:
                    continue
                m.fit(tr, h)
                path = model_dir / f"{level}_{name}_h{h}_{stamp}.joblib"
                joblib.dump(m, path)
            scores = {
                "overall": json.loads(summ[summ["model"] == name].to_json(orient="records")) if not summ.empty else [],
                "per_season": json.loads(per_season[per_season["model"] == name].to_json(orient="records")) if not per_season.empty else [],
                "band": error_band(result.predictions, name, h),
                "eval_window": [str(window[0].date()), str(window[1].date())],
            }
            mv = ModelVersion(name=f"{level}-{name}-h{h}", model_type=name, level=level, horizon=h,
                              features=json.dumps(m.required() if name in CANDIDATES else (["lag_1"] if name == "persistence" else [f"seasonal_h{h}"])),
                              train_start=feats["week_start"].min().date(), train_end=train_rows["week_start"].max().date(),
                              backtest_scores=json.dumps(scores), file_path=str(path) if path else None, status="candidate")
            session.add(mv)
            created.append(mv)
    session.commit()
    skill = skill_vs_persistence(result.summary)
    return {"level": level, "versions_created": len(created), "summary": result.summary.to_dict(orient="records"),
            "skill": skill.to_dict(orient="records"), "predictions": result.predictions}


def approve(session: Session, version_id: int, approved_by: str) -> ModelVersion:
    mv = session.get(ModelVersion, version_id)
    if mv is None:
        raise ValueError(f"no model version {version_id}")
    for other in session.scalars(select(ModelVersion).where(ModelVersion.level == mv.level, ModelVersion.horizon == mv.horizon,
                                                             ModelVersion.status == "approved")):
        other.status = "retired"
    mv.status, mv.approved_by = "approved", approved_by
    session.commit()
    return mv


def approved_version(session: Session, level: str, horizon: int) -> ModelVersion | None:
    return session.scalar(select(ModelVersion).where(ModelVersion.level == level, ModelVersion.horizon == horizon,
                                                     ModelVersion.status == "approved").order_by(ModelVersion.id.desc()))


def load_model(mv: ModelVersion):
    if mv.model_type in CANDIDATES:
        path = Path(mv.file_path) if mv.file_path else None
        if path is not None and not path.exists():
            # The database may have moved to another machine (e.g. the GitHub job): look in model_dir.
            path = get_settings().path("model_dir") / path.name
        if path is None or not path.exists():
            raise FileNotFoundError(f"model file missing: {mv.file_path}")
        return joblib.load(path)
    m = make_model(mv.model_type)
    return m.fit(pd.DataFrame(), mv.horizon)
