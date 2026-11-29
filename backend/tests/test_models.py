from datetime import date

import numpy as np
import pandas as pd

from denguewatch.features.build import build_features
from denguewatch.models.backtest import walk_forward, summarise
from denguewatch.risk.classify import apply_persistence, Thresholds, raw_level


def synthetic_weekly(n_weeks=200, regions=("DNCC", "DSCC"), seed=1):
    """SYNTHETIC weekly series for logic tests only."""
    rng = np.random.default_rng(seed)
    weeks = pd.date_range("2021-01-04", periods=n_weeks, freq="7D")
    rows = []
    for i, r in enumerate(regions):
        for k, w in enumerate(weeks):
            season = np.exp(-((w.dayofyear - 255) / 45) ** 2)
            rows.append({"region": r, "week_start": w, "admissions": float(rng.poisson(5 + 300 * (i + 1) * season))})
    return pd.DataFrame(rows)


def test_features_do_not_use_the_future():
    wk = synthetic_weekly()
    f1 = build_features(wk, None)
    t = pd.Timestamp("2022-06-06")
    changed = wk.copy()
    changed.loc[changed["week_start"] > t, "admissions"] = 99999.0
    f2 = build_features(changed, None)
    cols = [c for c in f1.columns if not c.startswith("target_") and c not in ("y", "region")]
    a = f1[f1.week_start == t].set_index("region")[cols]
    b = f2[f2.week_start == t].set_index("region")[cols]
    pd.testing.assert_frame_equal(a, b)


def test_missing_week_is_a_gap_not_zero():
    wk = synthetic_weekly()
    wk.loc[wk.week_start == pd.Timestamp("2022-06-06"), "admissions"] = np.nan
    f = build_features(wk, None)
    row = f[(f.week_start == pd.Timestamp("2022-06-13")) & (f.region == "DNCC")].iloc[0]
    assert np.isnan(row["lag_2"]) and np.isnan(row["roll_mean_4"])


def test_walk_forward_never_trains_on_future(monkeypatch):
    from denguewatch.models import candidates
    seen = []
    orig_fit = candidates.RidgeLog.fit

    def spy(self, train, horizon):
        seen.append(train["week_start"].max() + pd.Timedelta(weeks=horizon))
        return orig_fit(self, train, horizon)

    monkeypatch.setattr(candidates.RidgeLog, "fit", spy)
    f = build_features(synthetic_weekly(), None)
    preds = walk_forward(f, 2, pd.Timestamp("2022-06-06"), pd.Timestamp("2022-12-26"), ["persistence", "ridge_log"], refit_every=4)
    assert not preds.empty
    first_origin = pd.Timestamp("2022-06-06")
    assert seen and seen[0] < first_origin  # newest training target is before the first forecast origin
    s = summarise(preds)
    assert set(s.model) == {"persistence", "ridge_log"}


def test_two_update_rule():
    assert apply_persistence(["Low", "High", "High", "Moderate", "High"], 2) == ["Low", "Moderate", "High", "Moderate", "Moderate"]


def test_same_input_same_level():
    t = Thresholds(moderate=100, high=200, n_weeks=20)
    assert raw_level(150, t) == raw_level(150, t) == "Moderate"
    assert raw_level(200, t) == "High" and raw_level(99.9, t) == "Low"


def test_advisory_has_no_causal_words():
    from denguewatch.risk.classify import ADVICE_EN, advisory
    for lvl in ADVICE_EN:
        en, bn = advisory("DNCC", lvl, 123)
        assert "because" not in en.lower() and "due to" not in en.lower() and "caused" not in en.lower()
        assert bn
