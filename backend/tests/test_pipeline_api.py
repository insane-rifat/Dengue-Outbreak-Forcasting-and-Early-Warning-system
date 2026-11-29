"""End-to-end with SYNTHETIC data: CSV import -> daily job (offline) -> forecasts -> risk -> API."""
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from conftest import synthetic_daily, to_csv


def _load(session):
    from denguewatch.ingest.process import import_csv
    content = to_csv(synthetic_daily(date(2022, 1, 1), date(2024, 12, 29)))
    out = import_csv(session, content, "synthetic.csv", "SYNTHETIC test data")
    assert out["review_dates"] == 0


def test_daily_job_offline_and_idempotent(session):
    from denguewatch.db import Forecast, JobRun, RiskAssessment
    from denguewatch.pipeline.runner import run_daily
    _load(session)
    r1 = run_daily(skip={"collect_dghs", "collect_weather"})
    assert r1["_job"]["status"] == "success", r1
    n_fc = session.scalar(select(func.count()).select_from(Forecast))
    assert n_fc == 24  # 10 regions + derived Dhaka division total + national, 2 horizons
    assert session.scalar(select(func.count()).select_from(RiskAssessment)) == 12
    fc = session.scalars(select(Forecast)).first()
    assert fc.model_name == "persistence"  # nothing approved yet, safe baseline
    r2 = run_daily(skip={"collect_dghs", "collect_weather"})
    assert r2["forecast"]["result"]["issued"] == 0
    assert session.scalar(select(func.count()).select_from(Forecast)) == n_fc


def test_lock_prevents_overlap(project):
    from denguewatch.pipeline.runner import run_daily, run_lock
    with run_lock():
        out = run_daily(skip={"collect_dghs", "collect_weather"})
    assert out["_job"]["status"] == "skipped"


def test_failed_step_skips_dependents(project):
    from denguewatch.pipeline.runner import run_daily

    def boom(s):
        raise RuntimeError("synthetic failure")

    steps = [("extract_validate", boom, 1, []), ("build_weekly", lambda s: {}, 1, ["extract_validate"])]
    out = run_daily(steps=steps)
    assert out["extract_validate"]["status"] == "failed"
    assert out["build_weekly"]["status"] == "skipped"


def test_train_and_approve_candidate(session):
    from denguewatch.data.aggregate import rebuild_weekly
    from denguewatch.models.registry import approve, train_candidates
    _load(session)
    rebuild_weekly(session)
    session.commit()
    out = train_candidates(session, "national", refit_every=8,
                           model_names=["persistence", "seasonal_naive", "poisson", "ridge_log"])
    assert out["versions_created"] > 0, out
    names = {r["model"] for r in out["summary"]}
    assert {"persistence", "seasonal_naive", "poisson", "ridge_log"} <= names
    from denguewatch.db import ModelVersion
    mv = session.scalar(select(ModelVersion).where(ModelVersion.model_type == "ridge_log", ModelVersion.horizon == 1))
    approve(session, mv.id, "tester")
    from denguewatch.models.live import issue_forecasts
    stats = issue_forecasts(session)
    from denguewatch.db import Forecast
    nat = session.scalar(select(Forecast).where(Forecast.region == "NATIONAL", Forecast.horizon == 1))
    assert nat.model_name == "ridge_log" and nat.lower_80 is not None


def test_api(session, monkeypatch):
    from denguewatch.api import auth
    from denguewatch.pipeline.runner import run_daily
    _load(session)
    run_daily(skip={"collect_dghs", "collect_weather"})
    monkeypatch.setenv("DENGUEWATCH_ADMIN_PASSWORD_HASH", auth.hash_password("secret-pass"))
    monkeypatch.setenv("DENGUEWATCH_ADMIN_USER", "admin")
    from denguewatch.api.main import app
    c = TestClient(app)
    assert c.get("/api/health").json()["ok"]
    st = c.get("/api/status").json()
    assert st["stale"] is False and st["latest_complete_week"]
    ov = c.get("/api/overview").json()
    assert len(ov["regions"]) == 12 and ov["regions"][0]["risk"]["level"] in ("Low", "Moderate", "High")
    h = c.get("/api/regions/DNCC/history").json()
    assert h["weekly"] and h["forecasts"]
    assert c.get("/api/export/forecasts.csv").text.startswith("region,")
    assert c.get("/api/admin/quality").status_code == 401
    assert c.post("/api/admin/login", json={"username": "admin", "password": "wrong"}).status_code == 401
    assert c.post("/api/admin/login", json={"username": "admin", "password": "secret-pass"}).status_code == 200
    q = c.get("/api/admin/quality")
    assert q.status_code == 200 and q.json()["documents_by_status"]
