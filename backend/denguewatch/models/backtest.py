"""Walk-forward backtest: train only on the past, forecast the next weeks, repeat.

For each test week t (in the evaluation years, excluding the held-out years):
- training rows are those whose TARGET week ends before t (target week = t' + h <= t),
  so no training label comes from week t or later,
- the model is refitted every `refit_every` weeks (to keep it fast),
- the forecast for t + h is compared with the actual.

Every model, baseline or not, is scored on exactly the same rows (rows where all
models can produce a forecast), so the comparison is fair.

The held-out years (config models.holdout_years) are used only by `final_test`,
once, after the model choice.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..features.build import feature_columns
from .candidates import ALL_MODELS, add_seasonal_columns, make_model


@dataclass
class BacktestResult:
    predictions: pd.DataFrame  # region, week_start (origin), target_week, horizon, model, forecast, actual
    summary: pd.DataFrame      # model, horizon, mae, rmse, n

    def to_json(self) -> str:
        return self.summary.to_json(orient="records")


def _usable(df: pd.DataFrame, horizon: int, models: dict) -> pd.Series:
    mask = df[f"target_{horizon}"].notna()
    for m in models.values():
        for c in m.required():
            if c in df.columns:
                mask &= df[c].notna()
    return mask


def walk_forward(features: pd.DataFrame, horizon: int, eval_start: pd.Timestamp, eval_end: pd.Timestamp,
                 model_names: list[str] | None = None, refit_every: int = 4, min_train_rows: int = 52) -> pd.DataFrame:
    df = add_seasonal_columns(features, (horizon,))
    names = model_names or list(ALL_MODELS)
    preds = []
    origins = sorted(df.loc[(df["week_start"] >= eval_start) & (df["week_start"] <= eval_end), "week_start"].unique())
    fitted: dict[str, object] = {}
    last_fit_idx = -10**9
    for i, t in enumerate(origins):
        t = pd.Timestamp(t)
        target_week = t + pd.Timedelta(weeks=horizon)
        train = df[(df["week_start"] + pd.Timedelta(weeks=horizon) < t) & df[f"target_{horizon}"].notna()]
        if i - last_fit_idx >= refit_every or not fitted:
            fitted = {}
            for n in names:
                m = make_model(n)
                tr = train
                if not m.is_baseline:
                    cols = feature_columns(train, getattr(m, "use_weather", True))
                    tr = train.dropna(subset=cols + [f"target_{horizon}"])
                    if len(tr) < min_train_rows:
                        continue
                fitted[n] = m.fit(tr, horizon)
            last_fit_idx = i
        rows = df[df["week_start"] == t]
        rows = rows[rows[f"target_{horizon}"].notna()]
        if rows.empty:
            continue
        for n, m in fitted.items():
            req = [c for c in m.required() if c in rows.columns]
            ok = rows.dropna(subset=req)
            if ok.empty:
                continue
            p = m.predict(ok)
            for (_, r), v in zip(ok.iterrows(), p):
                preds.append({"region": r["region"], "origin_week": t, "target_week": target_week,
                              "horizon": horizon, "model": n, "forecast": float(v),
                              "actual": float(r[f"target_{horizon}"])})
    return pd.DataFrame(preds)


def common_rows(preds: pd.DataFrame) -> pd.DataFrame:
    """Keep only (region, origin, horizon) where every model produced a forecast."""
    if preds.empty:
        return preds
    n_models = preds["model"].nunique()
    counts = preds.groupby(["region", "origin_week", "horizon"])["model"].transform("nunique")
    return preds[counts == n_models]


def summarise(preds: pd.DataFrame, by: list[str] | None = None) -> pd.DataFrame:
    by = by or ["model", "horizon"]
    if preds.empty:
        return pd.DataFrame(columns=by + ["mae", "rmse", "n"])
    e = preds.assign(err=preds["forecast"] - preds["actual"])
    g = e.groupby(by)
    out = pd.DataFrame({"mae": g["err"].apply(lambda s: float(np.mean(np.abs(s)))),
                        "rmse": g["err"].apply(lambda s: float(np.sqrt(np.mean(s ** 2)))),
                        "n": g["err"].size()}).reset_index()
    return out.sort_values(by).reset_index(drop=True)


def skill_vs_persistence(summary: pd.DataFrame) -> pd.DataFrame:
    """MAE skill = 1 - MAE(model) / MAE(persistence). Positive means better than persistence."""
    rows = []
    for h, g in summary.groupby("horizon"):
        base = g.loc[g["model"] == "persistence", "mae"]
        if base.empty or base.iloc[0] == 0:
            continue
        for _, r in g.iterrows():
            rows.append({"model": r["model"], "horizon": h, "mae": r["mae"], "skill_vs_persistence": 1 - r["mae"] / base.iloc[0]})
    return pd.DataFrame(rows)


def error_band(preds: pd.DataFrame, model: str, horizon: int, level: float = 0.8) -> dict:
    """Empirical 80% band of log errors, used for intervals and for the drift rule."""
    p = preds[(preds["model"] == model) & (preds["horizon"] == horizon)]
    if len(p) < 20:
        return {}
    le = np.log1p(p["actual"]) - np.log1p(p["forecast"])
    lo, hi = np.quantile(le, [(1 - level) / 2, 1 - (1 - level) / 2])
    covered = float(np.mean((le >= lo) & (le <= hi)))
    return {"log_lo": float(lo), "log_hi": float(hi), "n": int(len(p)), "coverage_in_sample": covered}


def run_backtest(features: pd.DataFrame, horizons, eval_start, eval_end, model_names=None, refit_every=4) -> BacktestResult:
    allp = [walk_forward(features, h, pd.Timestamp(eval_start), pd.Timestamp(eval_end), model_names, refit_every)
            for h in horizons]
    preds = pd.concat([p for p in allp if not p.empty], ignore_index=True) if any(not p.empty for p in allp) else pd.DataFrame()
    preds = pd.concat([common_rows(preds[preds["horizon"] == h]) for h in horizons], ignore_index=True) if not preds.empty else preds
    return BacktestResult(predictions=preds, summary=summarise(preds))


def summary_json(result: BacktestResult) -> str:
    return json.dumps({"summary": json.loads(result.summary.to_json(orient="records")),
                       "skill": json.loads(skill_vs_persistence(result.summary).to_json(orient="records"))})
