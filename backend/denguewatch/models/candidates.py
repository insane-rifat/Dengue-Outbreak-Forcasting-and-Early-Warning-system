"""Forecasting models: two baselines and four machine-learning candidates.

Every model has the same interface:
    model.fit(train_rows, horizon)      train_rows = feature table rows with a known target
    model.predict(rows) -> np.ndarray   forecasts of weekly admissions, never negative

Baselines
- persistence: next weeks = this week (lag_1). Very hard to beat at 1 week.
- seasonal_naive: the same week last year. Undefined in each series' first year.

Trend methods (added 30 Nov 2026; they work on week-to-week CHANGE, so they do not depend on
the size of past seasons)
- damped_trend: continue the recent growth rate, slowing it down each week (no training)
- trend_weather: Ridge regression of the change from this week, using recent growth,
  time of year and lagged weather (trained)

Candidates (one pooled model across regions; region is a feature)
- poisson: Poisson regression (counts-aware, a linear model on the log scale)
- ridge_log: Ridge regression on log(1 + admissions)
- random_forest: can never predict above the highest value seen in training
- hist_gb_poisson: scikit-learn HistGradientBoostingRegressor with Poisson loss
  (used instead of XGBoost: same family, no extra install)
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import PoissonRegressor, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ..features.build import feature_columns


class Persistence:
    name = "persistence"
    is_baseline = True

    def fit(self, train: pd.DataFrame, horizon: int):
        return self

    def predict(self, rows: pd.DataFrame) -> np.ndarray:
        return rows["lag_1"].to_numpy(dtype=float)

    def required(self) -> list[str]:
        return ["lag_1"]


class SeasonalNaive:
    """Same week last year, for target week t+h: value of week t+h-52 = lag shift handled here."""

    name = "seasonal_naive"
    is_baseline = True

    def fit(self, train: pd.DataFrame, horizon: int):
        self.horizon = horizon
        return self

    def predict(self, rows: pd.DataFrame) -> np.ndarray:
        return rows[f"seasonal_h{self.horizon}"].to_numpy(dtype=float)

    def required(self) -> list[str]:
        return [f"seasonal_h{self.horizon}"]


class DampedTrend:
    """Next weeks = this week x recent growth, damped. Settings in [trend]."""

    name = "damped_trend"
    is_baseline = True

    def fit(self, train: pd.DataFrame, horizon: int):
        from ..config import get_settings
        cfg = get_settings().section("trend")
        self.horizon = horizon
        self.k = int(cfg.get("growth_weeks", 2))
        self.phi = float(cfg.get("damping", 0.8))
        self.cap = float(np.log(cfg.get("max_weekly_change", 1.5)))
        return self

    def predict(self, rows: pd.DataFrame) -> np.ndarray:
        last = rows["lag_1"].to_numpy(dtype=float)
        older = rows[f"lag_{self.k + 1}"].to_numpy(dtype=float)
        g = np.clip((np.log1p(last) - np.log1p(older)) / self.k, -self.cap, self.cap)
        steps = sum(self.phi ** i for i in range(1, self.horizon + 1))
        return np.clip(np.expm1(np.log1p(last) + g * steps), 0, None)

    def required(self) -> list[str]:
        return ["lag_1", f"lag_{getattr(self, 'k', 2) + 1}"]


class TrendWeather:
    """Ridge regression of log change (week t+h vs week t) on recent growth, season and weather.
    No level or region features, so it carries over between years of very different size."""

    name = "trend_weather"
    is_baseline = False
    use_weather = True

    @staticmethod
    def _cols(df: pd.DataFrame) -> list[str]:
        weather = [c for c in feature_columns(df, True) if "_lag" in c and not c.startswith("log_")]
        return ["woy_sin", "woy_cos"] + weather

    def _X(self, rows: pd.DataFrame) -> np.ndarray:
        g1 = rows["log_lag_1"] - rows["log_lag_2"]
        g2 = rows["log_lag_2"] - rows["log_lag_3"]
        g3 = rows["log_lag_3"] - rows["log_lag_4"]
        return np.column_stack([g1, g2, g3, rows[self.cols].to_numpy(dtype=float)])

    def fit(self, train: pd.DataFrame, horizon: int):
        self.horizon = horizon
        self.cols = self._cols(train)
        y = np.log1p(train[f"target_{horizon}"].to_numpy(dtype=float)) - train["log_lag_1"].to_numpy(dtype=float)
        self.model = make_pipeline(StandardScaler(), Ridge(alpha=10.0))
        self.model.fit(self._X(train), y)
        return self

    def predict(self, rows: pd.DataFrame) -> np.ndarray:
        return np.clip(np.expm1(rows["log_lag_1"].to_numpy(dtype=float) + self.model.predict(self._X(rows))), 0, None)

    def required(self) -> list[str]:
        return ["log_lag_1", "log_lag_2", "log_lag_3", "log_lag_4"] + list(getattr(self, "cols", []))


class _Pooled:
    """Shared code: region one-hot + feature columns, target on its natural or log scale."""

    is_baseline = False
    log_target = False

    def __init__(self, use_weather: bool = True):
        self.use_weather = use_weather

    def _X(self, rows: pd.DataFrame) -> np.ndarray:
        X = rows[self.cols].to_numpy(dtype=float)
        if self.regions and len(self.regions) > 1:
            onehot = np.stack([(rows["region"] == r).to_numpy(dtype=float) for r in self.regions], axis=1)
            X = np.hstack([X, onehot])
        return X

    def fit(self, train: pd.DataFrame, horizon: int):
        self.horizon = horizon
        self.cols = feature_columns(train, self.use_weather)
        self.regions = sorted(train["region"].unique())
        y = train[f"target_{horizon}"].to_numpy(dtype=float)
        self.model = self.make()
        self.model.fit(self._X(train), np.log1p(y) if self.log_target else y)
        return self

    def predict(self, rows: pd.DataFrame) -> np.ndarray:
        p = self.model.predict(self._X(rows))
        if self.log_target:
            p = np.expm1(p)
        return np.clip(p, 0, None)

    def required(self) -> list[str]:
        return list(self.cols) if hasattr(self, "cols") else []

    def make(self):
        raise NotImplementedError


class PoissonModel(_Pooled):
    name = "poisson"

    def make(self):
        return make_pipeline(StandardScaler(), PoissonRegressor(alpha=1e-3, max_iter=2000))


class RidgeLog(_Pooled):
    name = "ridge_log"
    log_target = True

    def make(self):
        return make_pipeline(StandardScaler(), Ridge(alpha=1.0))


class RandomForest(_Pooled):
    name = "random_forest"

    def make(self):
        return RandomForestRegressor(n_estimators=200, min_samples_leaf=3, random_state=42, n_jobs=-1)


class HistGBPoisson(_Pooled):
    name = "hist_gb_poisson"

    def make(self):
        return HistGradientBoostingRegressor(loss="poisson", max_iter=300, learning_rate=0.05,
                                             min_samples_leaf=10, random_state=42)


BASELINES = {"persistence": Persistence, "seasonal_naive": SeasonalNaive, "damped_trend": DampedTrend}
CANDIDATES = {"trend_weather": TrendWeather, "poisson": PoissonModel, "ridge_log": RidgeLog, "random_forest": RandomForest,
              "hist_gb_poisson": HistGBPoisson}
ALL_MODELS = {**BASELINES, **CANDIDATES}


def make_model(name: str):
    return ALL_MODELS[name]()


def add_seasonal_columns(df: pd.DataFrame, horizons=(1, 2)) -> pd.DataFrame:
    """seasonal_h{h} = admissions in week t+h-52 (known at time t because h < 52)."""
    out = []
    for _, g in df.groupby("region"):
        g = g.sort_values("week_start").copy()
        for h in horizons:
            g[f"seasonal_h{h}"] = g["y"].shift(52 - h)
        out.append(g)
    return pd.concat(out, ignore_index=True) if out else df
