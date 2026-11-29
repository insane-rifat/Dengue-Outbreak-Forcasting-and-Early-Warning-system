"""Trend methods and forecast versions. Numbers are SYNTHETIC (made up for the tests)."""
import json
import sqlite3
from datetime import date

import pandas as pd
from sqlalchemy import func, select

from conftest import synthetic_daily, to_csv


def _rows(l1, l2, l3, l4=None):
    import numpy as np
    l4 = l4 if l4 is not None else l3
    return pd.DataFrame({"lag_1": [l1], "lag_2": [l2], "lag_3": [l3], "lag_4": [l4],
                         **{f"log_lag_{i}": [np.log1p(v)] for i, v in enumerate([l1, l2, l3, l4], start=1)}})


def test_damped_trend_follows_and_caps_growth(project):
    from denguewatch.models.candidates import DampedTrend
    h1 = DampedTrend().fit(pd.DataFrame(), 1)
    h2 = DampedTrend().fit(pd.DataFrame(), 2)
    falling = _rows(800, 900, 1000)
    assert h1.predict(falling)[0] < 800              # a falling series is forecast to keep falling
    assert h2.predict(falling)[0] < h1.predict(falling)[0]
    rising = _rows(1000, 900, 800)
    assert h1.predict(rising)[0] > 1000
    assert h1.predict(_rows(1000, 100, 10))[0] <= 1000 * 1.5 ** 0.8 + 1  # growth capped at x1.5 per week, then damped
    assert round(h1.predict(_rows(500, 500, 500))[0], 6) == 500  # flat stays flat


def test_old_database_is_upgraded_without_losing_rows(project):
    from denguewatch import db
    path = project / "old.db"
    con = sqlite3.connect(path)
    con.executescript("""
    CREATE TABLE forecasts (id INTEGER NOT NULL, region VARCHAR(20) NOT NULL, issued_for_week DATE NOT NULL,
      target_week_start DATE NOT NULL, horizon INTEGER NOT NULL, model_name VARCHAR(60) NOT NULL,
      model_version_id INTEGER, original_value FLOAT NOT NULL, corrected_value FLOAT, lower_80 FLOAT, upper_80 FLOAT,
      used_fallback BOOLEAN NOT NULL, explanation TEXT, issued_at DATETIME NOT NULL, PRIMARY KEY (id),
      UNIQUE (region, target_week_start, horizon, issued_for_week));
    INSERT INTO forecasts VALUES (7, 'NATIONAL', '2026-11-23', '2026-11-30', 1, 'persistence', NULL, 123.0, NULL,
      NULL, NULL, 0, NULL, '2026-11-29 00:00:00');
    """)
    con.commit()
    con.close()
    s = db.get_session(path)
    f = s.get(db.Forecast, 7)
    assert f.original_value == 123.0 and f.is_current is True
    s.close()


def test_new_live_model_adds_a_version_and_keeps_the_original(session):
    from denguewatch.db import Forecast, ModelVersion, RiskAssessment
    from denguewatch.ingest.process import import_csv
    from denguewatch.models.registry import approve
    from denguewatch.pipeline.runner import run_daily
    import_csv(session, to_csv(synthetic_daily(date(2022, 1, 1), date(2024, 12, 29))), "s.csv", "SYNTHETIC test data")
    run_daily(skip={"collect_dghs", "collect_weather"})
    first = session.scalars(select(Forecast).where(Forecast.region == "NATIONAL", Forecast.horizon == 1)).one()
    assert first.model_name == "persistence"
    original = first.original_value
    mv = ModelVersion(name="national-damped_trend-h1", model_type="damped_trend", level="national", horizon=1,
                      features=json.dumps(["lag_1", "lag_3"]), status="candidate")
    session.add(mv)
    session.commit()
    approve(session, mv.id, "SYNTHETIC test")
    run_daily(skip={"collect_dghs", "collect_weather"})
    session.expire_all()
    rows = session.scalars(select(Forecast).where(Forecast.region == "NATIONAL", Forecast.horizon == 1)
                           .order_by(Forecast.id)).all()
    assert [r.model_name for r in rows] == ["persistence", "damped_trend"]
    assert rows[0].original_value == original and rows[0].is_current is False and rows[1].is_current is True
    ras = session.scalars(select(RiskAssessment).where(RiskAssessment.region == "NATIONAL")).all()
    assert sum(r.is_current for r in ras) == 1 and len(ras) == 2
    # Running again adds nothing.
    n = session.scalar(select(func.count()).select_from(Forecast))
    run_daily(skip={"collect_dghs", "collect_weather"})
    assert session.scalar(select(func.count()).select_from(Forecast)) == n
