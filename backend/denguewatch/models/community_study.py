"""Train on community data, test on official DGHS weeks (the study the project owner asked for).

Steps, per level (national, division) and horizon (1, 2 weeks):
1. Validation: walk-forward backtest on the community data, scored on the last community
   season (2024). The model with the lowest MAE there is "chosen". Persistence is always a
   contestant, so a model is only chosen if it beat persistence on 2024.
2. Fit every model on ALL community weeks (2019-2024).
3. Final test: forecast the official DGHS weeks from test_start (Sep 2026) using official lags
   and weather only. Every model is scored on exactly the same rows. This is done once.
4. Save each fitted model as a model version (status "candidate"), with validation and test
   scores. If the chosen model beat persistence on the test, it is approved for live use by
   this documented rule; otherwise persistence stays in use.

Honesty notes written into the results:
- Community data is unverified secondary data (Kaggle-style upload and Mendeley).
- The official test is small (about 10 weeks, one part of one season); results are indicative.
"""
from __future__ import annotations

import json
from datetime import date

import joblib
import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from ..config import get_settings
from ..data.aggregate import weekly_frame
from ..data.community import community_frame
from ..db import ModelVersion
from ..features.build import build_features, feature_columns, weekly_weather
from ..regions import NATIONAL
from .backtest import common_rows, error_band, summarise, walk_forward
from .candidates import CANDIDATES, add_seasonal_columns, make_model
from .registry import LEVEL_SERIES, approve

LEVELS = ("national", "division")


def _features(weekly: pd.DataFrame, weather: pd.DataFrame, codes, horizons) -> pd.DataFrame:
    w = weekly[weekly["region"].isin(codes)].copy()
    if w.empty:
        return pd.DataFrame()
    return add_seasonal_columns(build_features(w, weather, horizons), horizons)


def _test_predictions(models: dict, test: pd.DataFrame, h: int, start: pd.Timestamp) -> pd.DataFrame:
    rows = test[(test[f"target_{h}"].notna()) & (test["week_start"] + pd.Timedelta(weeks=h) >= start)]
    preds = []
    for name, m in models.items():
        req = [c for c in m.required() if c in rows.columns]
        ok = rows.dropna(subset=req)
        if ok.empty:
            continue
        for (_, r), v in zip(ok.iterrows(), m.predict(ok)):
            preds.append({"region": r["region"], "origin_week": r["week_start"],
                          "target_week": r["week_start"] + pd.Timedelta(weeks=h), "horizon": h, "model": name,
                          "forecast": float(v), "actual": float(r[f"target_{h}"])})
    return common_rows(pd.DataFrame(preds))


def _records(df: pd.DataFrame) -> list[dict]:
    return json.loads(df.to_json(orient="records", date_format="iso")) if not df.empty else []


def run_study(session: Session, levels=LEVELS, save: bool = True) -> dict:
    cfg = get_settings().section("community_study")
    horizons = get_settings().section("models").get("horizons", [1, 2])
    names = cfg.get("models", ["persistence", *CANDIDATES])
    season = int(cfg.get("validation_season", 2024))
    test_start = pd.Timestamp(cfg.get("test_start", "2026-09-01"))
    weather = weekly_weather(session)
    comm = community_frame(session)
    off = weekly_frame(session)
    if not off.empty:
        off.loc[~off["complete"], "admissions"] = None
    results = {"created": date.today().isoformat(), "levels": {}, "notes": [
        "Training data is COMMUNITY data (unverified secondary sources: a Kaggle-style upload for 2019-2021 and "
        "Mendeley dataset z5mvwrfgsz for 2022-2024). Test data is OFFICIAL DGHS press releases.",
        f"Model chosen on the {season} community season; the official test from {test_start.date()} is used once.",
        "Live method: " + ("the method other than persistence with the lowest error on the official test (owner's "
                           "request that the site must not just repeat last week). Because it was picked on the test "
                           "weeks, its test error is optimistic." if cfg.get("live_choice") == "best_non_persistence_test"
                           else "the chosen model only if it beat persistence on the official test."),
        "damped_trend continues the recent weekly growth, slowing it each week; trend_weather predicts the weekly "
        "change from recent growth, time of year and lagged weather. Both work on change, not on season size.",
        "Seasonal naive is left out: it needs last year's value and there is no 2025 data.",
        "The official test covers about ten weeks of one season, so results are indicative, not conclusive.",
    ]}
    model_dir = get_settings().path("model_dir")
    model_dir.mkdir(parents=True, exist_ok=True)
    for level in levels:
        codes = LEVEL_SERIES[level]
        fc = _features(comm, weather, codes, horizons)
        fo = _features(off, weather, codes, horizons) if not off.empty else pd.DataFrame()
        lvl = {"series": codes, "horizons": {}}
        if fc.empty:
            lvl["error"] = "no community data for this level"
            results["levels"][level] = lvl
            continue
        lvl["community_weeks"] = [str(fc["week_start"].min().date()), str(fc["week_start"].max().date())]
        for h in horizons:
            val = walk_forward(fc, h, pd.Timestamp(f"{season}-01-01") - pd.Timedelta(weeks=h),
                               pd.Timestamp(f"{season}-12-31") - pd.Timedelta(weeks=h), names,
                               refit_every=int(cfg.get("refit_every", 4)))
            val = common_rows(val)
            vsum = summarise(val)
            chosen = vsum.sort_values("mae").iloc[0]["model"] if not vsum.empty else "persistence"
            fitted = {}
            for n in names:
                m = make_model(n)
                tr = fc[fc[f"target_{h}"].notna()]
                if not m.is_baseline:
                    tr = tr.dropna(subset=feature_columns(fc, getattr(m, "use_weather", True)) + [f"target_{h}"])
                fitted[n] = m.fit(tr, h)
            test = _test_predictions(fitted, fo, h, test_start) if not fo.empty else pd.DataFrame()
            tsum = summarise(test)
            tmae = dict(zip(tsum["model"], tsum["mae"])) if not tsum.empty else {}
            beats = bool(chosen != "persistence" and chosen in tmae and tmae[chosen] < tmae.get("persistence", np.inf))
            live_choice = cfg.get("live_choice", "beats_persistence")
            others = {m: v for m, v in tmae.items() if m != "persistence"}
            if live_choice == "best_non_persistence_test" and others:
                live = min(others, key=others.get)
                live_rule = "the method other than persistence with the lowest error on the official 2026 test"
            else:
                live = chosen if beats else None
                live_rule = "the model chosen on the 2024 community season, only if it beat persistence on the test"
            pers = tmae.get("persistence")
            live_info = None
            if live and pers:
                live_info = {"model": live, "mae": tmae[live], "persistence_mae": pers,
                             "change_vs_persistence_pct": 100.0 * (tmae[live] - pers) / pers, "rule": live_rule}
            hres = {"validation": _records(vsum), "test": _records(tsum), "chosen_on_validation": chosen,
                    "chosen_beats_persistence_on_test": beats, "live": live_info,
                    "test_rows": int(len(test) / max(1, test["model"].nunique())) if not test.empty else 0,
                    "test_predictions": _records(test)}
            if save:
                versions = {}
                for n, m in fitted.items():
                    path = None
                    if n in CANDIDATES:
                        path = model_dir / f"community_{level}_{n}_h{h}_{date.today().isoformat()}.joblib"
                        joblib.dump(m, path)
                    scores = {"source": "community-trained, official-tested",
                              "overall": _records(vsum[vsum["model"] == n]),
                              "official_test": _records(tsum[tsum["model"] == n]),
                              "band": error_band(val, n, h),
                              "eval_window": [f"{season}-01-01", f"{season}-12-31"]}
                    mv = ModelVersion(name=f"community-{level}-{n}-h{h}", model_type=n, level=level, horizon=h,
                                      features=json.dumps(m.required()), train_start=fc["week_start"].min().date(),
                                      train_end=fc["week_start"].max().date(), backtest_scores=json.dumps(scores),
                                      file_path=str(path) if path else None, status="candidate")
                    session.add(mv)
                    session.flush()
                    versions[n] = mv.id
                hres["version_ids"] = versions
                if live:
                    approve(session, versions[live], f"rule: {live_rule}")
                    hres["approved"] = live
                else:
                    hres["approved"] = None
            lvl["horizons"][str(h)] = hres
        results["levels"][level] = lvl
    session.commit()
    return results


def results_markdown(res: dict) -> str:
    out = ["# Community-trained models, tested on official DGHS 2026 weeks", "",
           f"Run on {res['created']}. Error is MAE in weekly admissions (lower is better).", ""]
    out += [f"- {n}" for n in res["notes"]] + [""]
    for level, lvl in res["levels"].items():
        out.append(f"## {level.capitalize()} level")
        if "error" in lvl:
            out += [lvl["error"], ""]
            continue
        out.append(f"Community weeks used: {lvl['community_weeks'][0]} to {lvl['community_weeks'][1]}.")
        out.append("")
        for h, r in lvl["horizons"].items():
            v = {x["model"]: x["mae"] for x in r["validation"]}
            t = {x["model"]: x["mae"] for x in r["test"]}
            out += [f"### {h} week ahead", "", "| Model | MAE on 2024 community season | MAE on official 2026 test |",
                    "|---|---|---|"]
            for m in sorted(set(v) | set(t), key=lambda m: v.get(m, 1e18)):
                fmt = lambda x: "" if x is None else f"{x:,.1f}"
                out.append(f"| {m}{' (chosen)' if m == r['chosen_on_validation'] else ''} | {fmt(v.get(m))} | {fmt(t.get(m))} |")
            lv = r.get("live")
            if lv:
                pct = lv["change_vs_persistence_pct"]
                verdict = (f"{abs(pct):.0f}% lower than persistence" if pct < 0 else f"{pct:.0f}% higher than persistence")
                live_txt = (f"Shown live: **{lv['model']}** ({lv['rule']}). Its test error is {lv['mae']:,.1f} against "
                            f"{lv['persistence_mae']:,.1f} for persistence, {verdict}.")
            else:
                live_txt = "Live forecasts use persistence."
            out += ["", f"Test rows per model: {r['test_rows']}. {live_txt}", ""]
    return "\n".join(out)
