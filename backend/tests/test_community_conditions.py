"""Tests for community data, the mosquito-conditions indicator, data freshness, seed loading and
the static export. All numbers here are SYNTHETIC (made up for the test), never real data."""
import json
from datetime import date, timedelta

import pandas as pd
from fastapi.testclient import TestClient

from conftest import synthetic_daily, to_csv


def _synthetic_community(start=date(2022, 1, 3), weeks=3, drop=None):
    from denguewatch.regions import DIVISION_CODES
    rows = []
    for i in range(weeks * 7):
        d = start + timedelta(days=i)
        for r in DIVISION_CODES:
            if drop and (d, r) == drop:
                continue
            rows.append({"date": pd.Timestamp(d), "region": r, "admissions_24h": 10, "source": "SYNTHETIC", "verified": False})
    return pd.DataFrame(rows)


def test_community_week_incomplete_never_zero(project):
    from denguewatch.data.community import community_weeks
    from denguewatch.regions import NATIONAL
    w = community_weeks(_synthetic_community(drop=(date(2022, 1, 12), "SYLHET")))
    syl = w[(w.region == "SYLHET")].set_index("week_start")
    assert syl.loc[date(2022, 1, 10), "complete"] == False  # noqa: E712
    assert pd.isna(syl.loc[date(2022, 1, 10), "admissions"])   # a missing day is not counted as 0
    assert syl.loc[date(2022, 1, 3), "admissions"] == 70
    nat = w[w.region == NATIONAL].set_index("week_start")
    assert date(2022, 1, 10) not in nat.index                 # national needs all 8 divisions
    assert nat.loc[date(2022, 1, 3), "admissions"] == 8 * 70


def test_conditions_scores():
    from denguewatch.config import get_settings
    from denguewatch.risk.conditions import score_week
    cfg = get_settings().section("conditions")
    assert score_week(28.0, 85.0, 120.0, cfg)["level"] == "High"
    assert score_week(23.0, 65.0, 10.0, cfg)["level"] == "Medium"   # 0.5 + 0.5 + 0.5
    assert score_week(15.0, 50.0, 0.0, cfg)["level"] == "Low"
    assert score_week(28.0, 85.0, None, cfg)["level"] is None      # missing rain is not "no rain"


def test_freshness_labels_and_widening():
    from denguewatch.risk.freshness import freshness, widen
    today = date(2026, 12, 31)
    assert freshness(today - timedelta(days=1), today)["label"] == "fresh"
    assert freshness(today - timedelta(days=6), today)["label"] == "ageing"
    assert freshness(today - timedelta(days=10), today)["label"] == "stale"
    old = freshness(today - timedelta(days=20), today)
    assert old["label"] == "not reliable" and old["reliable"] is False and old["widen_factor"] > 2
    lo, hi = widen(100.0, 80.0, 120.0, 2.0)
    assert lo < 80 and hi > 120
    assert [round(x, 6) for x in widen(100.0, 80.0, 120.0, 1.0)] == [80.0, 120.0]


def test_load_seed_twice_adds_nothing(session, tmp_path):
    from denguewatch.db import CommunityWeekly, DailyAdmission, WeatherDaily
    from denguewatch.seed import load_seed
    from sqlalchemy import func, select
    base = tmp_path / "seed"
    (base / "official").mkdir(parents=True)
    (base / "weather").mkdir()
    (base / "community").mkdir()
    (base / "official" / "dghs_daily_parsed.csv").write_bytes(to_csv(synthetic_daily(date(2024, 6, 1), date(2024, 6, 30))))
    pd.DataFrame([{"date": (date(2024, 6, 1) + timedelta(days=i)).isoformat(), "region": "DNCC", "precipitation_sum": 5.0,
                   "temperature_2m_mean": 29.0, "relative_humidity_2m_mean": 80.0, "source": "SYNTHETIC open-meteo"}
                  for i in range(30)]).to_csv(base / "weather" / "weather_daily.csv", index=False)
    _synthetic_community().assign(date=lambda d: d["date"].dt.date).to_csv(base / "community" / "combined_division_daily.csv", index=False)
    load_seed(session, base)
    counts = [session.scalar(select(func.count()).select_from(t)) for t in (DailyAdmission, WeatherDaily, CommunityWeekly)]
    assert all(c > 0 for c in counts)
    again = load_seed(session, base)
    assert again["official"]["duplicate_file"] and again["weather"]["rows_added"] == 0
    assert [session.scalar(select(func.count()).select_from(t)) for t in (DailyAdmission, WeatherDaily, CommunityWeekly)] == counts


def test_static_export_and_new_endpoints(session, tmp_path):
    from denguewatch.export_static import export_static
    from denguewatch.ingest.process import import_csv
    from denguewatch.pipeline.runner import run_daily
    import_csv(session, to_csv(synthetic_daily(date(2023, 1, 1), date(2024, 12, 29))), "s.csv", "SYNTHETIC test data")
    run_daily(skip={"collect_dghs", "collect_weather"})
    from denguewatch.api.main import app
    c = TestClient(app)
    st = c.get("/api/status").json()
    assert st["latest_report_date"] == "2024-12-29" and st["freshness"]["label"] == "not reliable"
    assert c.get("/api/conditions").status_code == 200
    out = export_static(tmp_path / "site")
    assert out["written"] > 10
    ov = json.loads((tmp_path / "site" / "overview.json").read_text())
    assert ov["regions"] and ov["freshness"]["reliable"] is False
    assert (tmp_path / "site" / "regions" / "NATIONAL" / "history.json").exists()
    assert (tmp_path / "site" / "export" / "forecasts.csv").read_text().startswith("region,")


def test_community_study_trains_on_community_tests_on_official(project):
    """SYNTHETIC: community weeks 2022-2024, official daily figures Aug-Nov 2026."""
    import numpy as np
    from denguewatch import config, db
    from denguewatch.data.community import load_community
    from denguewatch.db import ModelVersion
    from denguewatch.ingest.process import import_csv
    from denguewatch.data.aggregate import rebuild_weekly
    from denguewatch.models.community_study import results_markdown, run_study
    from denguewatch.regions import DIVISION_CODES
    from sqlalchemy import select
    cfgp = project / "config" / "settings.toml"
    cfgp.write_text(cfgp.read_text().replace(
        'models = ["persistence", "damped_trend", "trend_weather", "poisson", "ridge_log", "random_forest", "hist_gb_poisson"]',
        'models = ["persistence", "damped_trend", "ridge_log"]'))
    config.reset_settings_cache()
    db.reset_engines()
    s = db.get_session()
    rng = np.random.default_rng(1)
    rows = []
    d = date(2022, 1, 3)
    while d <= date(2024, 12, 29):
        season = np.exp(-((d.timetuple().tm_yday - 255) / 45.0) ** 2)
        for i, r in enumerate(DIVISION_CODES):
            rows.append({"date": d.isoformat(), "region": r, "admissions_24h": int(rng.poisson(2 + 30 * season * (1 + i / 4))),
                         "source": "SYNTHETIC", "verified": False})
        d += timedelta(days=1)
    path = project / "community.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    load_community(s, path)
    import_csv(s, to_csv(synthetic_daily(date(2026, 8, 1), date(2026, 11, 29))), "official.csv", "SYNTHETIC test data")
    rebuild_weekly(s)
    s.commit()
    res = run_study(s, levels=("division",))
    h1 = res["levels"]["division"]["horizons"]["1"]
    assert h1["validation"] and h1["test"] and h1["test_rows"] > 0
    assert {x["model"] for x in h1["test"]} == {"persistence", "damped_trend", "ridge_log"}
    # Every test target is an official week from September 2026 on.
    assert all(p["target_week"] >= "2026-09-01" for p in h1["test_predictions"])
    # Live rule (owner's request): the method other than persistence with the lowest official test error.
    test_mae = {x["model"]: x["mae"] for x in h1["test"]}
    best = min((m for m in test_mae if m != "persistence"), key=test_mae.get)
    assert h1["live"]["model"] == best and h1["approved"] == best
    assert abs(h1["live"]["persistence_mae"] - test_mae["persistence"]) < 1e-6
    approved = s.scalars(select(ModelVersion).where(ModelVersion.status == "approved")).all()
    assert approved and all(mv.model_type != "persistence" for mv in approved)
    assert "official 2026 test" in results_markdown(res)
    s.close()
