"""FastAPI app. Public endpoints only read the database; admin endpoints need a login.

Run:  uvicorn denguewatch.api.main:app --reload     (from the backend/ folder)
Docs: http://localhost:8000/docs
"""
from __future__ import annotations

import csv
import io
import json
import threading
from datetime import timedelta

from fastapi import Depends, FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import func, select

from .. import __version__
from ..config import get_settings
from ..db import utcnow
from ..db import (Alert, DailyAdmission, Forecast, ForecastEvaluation, JobRun, ModelVersion, MonitorEvent, RiskAssessment,
                  SourceDocument, WeeklyAdmission, get_session)
from ..regions import DHAKA_DIV_TOTAL, NATIONAL, REGIONS, series_name
from ..risk.classify import DISCLAIMER_BN, DISCLAIMER_EN, thresholds_with_fallback
from ..risk.freshness import freshness, widen
from . import auth

app = FastAPI(title="DengueWatch Bangladesh API", version=__version__,
              description="Weekly dengue admission forecasts for decision support. Not an official warning.")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

STALE_AFTER = timedelta(days=2)


def db():
    s = get_session()
    try:
        yield s
    finally:
        s.close()


ALL_CODES = list(REGIONS) + [DHAKA_DIV_TOTAL, NATIONAL]


def newest_report_date(s):
    """Date of the newest accepted, observed DGHS daily figure (from a PDF or an imported CSV)."""
    return s.scalar(select(func.max(DailyAdmission.report_date)).where(DailyAdmission.is_current.is_(True),
                                                                      DailyAdmission.status == "observed"))


def region_name(code: str) -> dict:
    en, bn = series_name(code)
    return {"code": code, "name_en": en, "name_bn": bn}


@app.get("/api/health")
def health():
    return {"ok": True, "version": __version__}


@app.get("/api/status")
def status(s=Depends(db)):
    last_ok = s.scalar(select(JobRun).where(JobRun.job_name == "run-daily", JobRun.step.is_(None),
                                            JobRun.status == "success").order_by(JobRun.id.desc()))
    last = s.scalar(select(JobRun).where(JobRun.job_name == "run-daily", JobRun.step.is_(None)).order_by(JobRun.id.desc()))
    latest_week = s.scalar(select(func.max(WeeklyAdmission.week_start)).where(WeeklyAdmission.complete.is_(True)))
    latest_doc = newest_report_date(s)
    stale = last_ok is None or (utcnow() - (last_ok.finished_at or last_ok.started_at)) > STALE_AFTER
    review = s.scalar(select(func.count()).where(SourceDocument.parse_status.in_(["review", "failed"])))
    return {
        "last_successful_run": last_ok.finished_at if last_ok else None,
        "last_run": {"status": last.status, "started_at": last.started_at, "message": last.message} if last else None,
        "stale": stale, "latest_complete_week": latest_week, "latest_report_date": latest_doc,
        "freshness": freshness(latest_doc),
        "review_queue": review, "disclaimer_en": DISCLAIMER_EN, "disclaimer_bn": DISCLAIMER_BN,
    }


@app.get("/api/regions")
def regions():
    return [region_name(c) for c in ALL_CODES]


def _latest_assessments(s, horizon_target: int = 1):
    out = {}
    for code in ALL_CODES:
        ra = s.scalar(select(RiskAssessment).where(RiskAssessment.region == code, RiskAssessment.is_current.is_(True))
                          .order_by(RiskAssessment.issued_for_week.desc(), RiskAssessment.id.desc()))
        if ra:
            out[code] = ra
    return out


@app.get("/api/overview")
def overview(s=Depends(db)):
    rows = []
    assessments = _latest_assessments(s)
    fr = freshness(newest_report_date(s))
    _, tsrc = thresholds_with_fallback(s)
    for code in ALL_CODES:
        last_week = s.scalar(select(WeeklyAdmission).where(WeeklyAdmission.region == code, WeeklyAdmission.complete.is_(True))
                             .order_by(WeeklyAdmission.week_start.desc()))
        fcs = {}
        if last_week:
            for f in s.scalars(select(Forecast).where(Forecast.region == code, Forecast.issued_for_week == last_week.week_start,
                                                   Forecast.is_current.is_(True))):
                dlo, dhi = widen(f.original_value, f.lower_80, f.upper_80, fr["widen_factor"])
                fcs[f"h{f.horizon}"] = {"target_week": f.target_week_start, "value": f.original_value,
                                        "lower_80": f.lower_80, "upper_80": f.upper_80, "model": f.model_name,
                                        "display_lower_80": dlo, "display_upper_80": dhi,
                                        "reliable": fr["reliable"], "used_fallback": f.used_fallback}
        ra = assessments.get(code)
        rows.append({**region_name(code),
                     "last_week": {"week_start": last_week.week_start, "admissions": last_week.admissions} if last_week else None,
                     "forecasts": fcs,
                     "risk": {"level": ra.level, "raw_level": ra.raw_level, "advisory_en": ra.advisory_en,
                              "advisory_bn": ra.advisory_bn, "moderate_threshold": ra.moderate_threshold,
                              "high_threshold": ra.high_threshold, "target_week": ra.target_week_start,
                              "threshold_source": tsrc.get(code)} if ra else None})
    alerts = s.scalars(select(Alert).where(Alert.active.is_(True))).all()
    return {"regions": rows, "freshness": fr, "active_alerts": [{"region": a.region, "level": a.level, "first_raised": a.first_raised,
                                                 "last_confirmed": a.last_confirmed, "reason": a.reason} for a in alerts],
            "disclaimer_en": DISCLAIMER_EN, "disclaimer_bn": DISCLAIMER_BN}


@app.get("/api/regions/{code}/history")
def region_history(code: str, weeks: int = 156, s=Depends(db)):
    code = code.upper()
    if code not in ALL_CODES:
        raise HTTPException(404, "unknown region")
    w = s.scalars(select(WeeklyAdmission).where(WeeklyAdmission.region == code)
                  .order_by(WeeklyAdmission.week_start.desc()).limit(weeks)).all()[::-1]
    start = w[0].week_start if w else None
    fq = select(Forecast).where(Forecast.region == code, Forecast.is_current.is_(True))
    if start:
        fq = fq.where(Forecast.target_week_start >= start)
    fcs = s.scalars(fq.order_by(Forecast.target_week_start)).all()
    evals = {e.forecast_id: e for e in s.scalars(select(ForecastEvaluation).where(
        ForecastEvaluation.forecast_id.in_([f.id for f in fcs])))} if fcs else {}
    return {
        "region": region_name(code),
        "weekly": [{"week_start": x.week_start, "admissions": x.admissions, "complete": x.complete, "method": x.method,
                    "days_observed": x.days_observed} for x in w],
        "forecasts": [{"target_week": f.target_week_start, "issued_for_week": f.issued_for_week, "horizon": f.horizon,
                       "value": f.original_value, "corrected_value": f.corrected_value, "lower_80": f.lower_80,
                       "upper_80": f.upper_80, "model": f.model_name, "used_fallback": f.used_fallback,
                       "explanation": json.loads(f.explanation) if f.explanation else None,
                       "actual": evals[f.id].actual if f.id in evals else None} for f in fcs],
    }


@app.get("/api/forecasts/latest")
def latest_forecasts(s=Depends(db)):
    latest = s.scalar(select(func.max(Forecast.issued_for_week)))
    if latest is None:
        return {"issued_for_week": None, "forecasts": []}
    fcs = s.scalars(select(Forecast).where(Forecast.issued_for_week == latest, Forecast.is_current.is_(True)).order_by(Forecast.region, Forecast.horizon)).all()
    return {"issued_for_week": latest, "forecasts": [
        {**region_name(f.region), "horizon": f.horizon, "target_week": f.target_week_start, "value": f.original_value,
         "lower_80": f.lower_80, "upper_80": f.upper_80, "model": f.model_name, "used_fallback": f.used_fallback,
         "explanation": json.loads(f.explanation) if f.explanation else None} for f in fcs]}


@app.get("/api/conditions")
def conditions(s=Depends(db)):
    """Weather-based mosquito breeding conditions (Low/Medium/High). Weather only, not a case count."""
    from ..risk.conditions import latest_conditions
    return latest_conditions(s)


@app.get("/api/conditions/{code}")
def conditions_history(code: str, weeks: int = 104, s=Depends(db)):
    from ..risk.conditions import conditions_table
    code = code.upper()
    t = conditions_table(s, [code])
    if t.empty:
        raise HTTPException(404, "no weather for this region")
    return {"region": region_name(code), "weeks": json.loads(t.tail(weeks).to_json(orient="records"))}


@app.get("/api/study")
def study():
    """Results of training on community data and testing on official 2026 weeks."""
    p = get_settings().root / "docs" / "community_study.json"
    if not p.exists():
        raise HTTPException(404, "study not run yet: python -m denguewatch community-study")
    return json.loads(p.read_text())


@app.get("/api/models")
def models(s=Depends(db)):
    return [{"id": m.id, "name": m.name, "model_type": m.model_type, "level": m.level, "horizon": m.horizon,
             "status": m.status, "train_start": m.train_start, "train_end": m.train_end, "approved_by": m.approved_by,
             "scores": json.loads(m.backtest_scores) if m.backtest_scores else None, "created_at": m.created_at}
            for m in s.scalars(select(ModelVersion).order_by(ModelVersion.id.desc()))]


@app.get("/api/monitoring")
def monitoring(s=Depends(db)):
    events = s.scalars(select(MonitorEvent).order_by(MonitorEvent.id.desc()).limit(200)).all()
    rows = s.execute(select(Forecast.region, Forecast.horizon, func.avg(ForecastEvaluation.abs_error), func.count())
                     .join(ForecastEvaluation, ForecastEvaluation.forecast_id == Forecast.id)
                     .group_by(Forecast.region, Forecast.horizon)).all()
    return {"events": [{"region": e.region, "horizon": e.horizon, "kind": e.kind, "reason": e.reason,
                        "week_start": e.week_start, "created_at": e.created_at} for e in events],
            "live_mae": [{"region": r, "horizon": h, "mae": m, "n": n} for r, h, m, n in rows]}


@app.get("/api/alerts")
def alerts(s=Depends(db)):
    return [{"id": a.id, "region": a.region, "level": a.level, "first_raised": a.first_raised,
             "last_confirmed": a.last_confirmed, "reason": a.reason, "active": a.active, "acknowledged": a.acknowledged}
            for a in s.scalars(select(Alert).order_by(Alert.id.desc()))]


def _csv(rows: list[dict], filename: str) -> StreamingResponse:
    buf = io.StringIO()
    if rows:
        wr = csv.DictWriter(buf, fieldnames=list(rows[0]))
        wr.writeheader()
        wr.writerows(rows)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f"attachment; filename={filename}"})


@app.get("/api/export/forecasts.csv")
def export_forecasts(s=Depends(db)):
    rows = [{"region": f.region, "issued_for_week": f.issued_for_week, "target_week_start": f.target_week_start,
             "horizon": f.horizon, "model": f.model_name, "original_value": round(f.original_value, 1),
             "lower_80": f.lower_80, "upper_80": f.upper_80, "used_fallback": f.used_fallback,
             "is_current": f.is_current}
            for f in s.scalars(select(Forecast).order_by(Forecast.issued_for_week, Forecast.region, Forecast.horizon))]
    return _csv(rows, "denguewatch_forecasts.csv")


@app.get("/api/export/weekly.csv")
def export_weekly(s=Depends(db)):
    rows = [{"region": w.region, "week_start": w.week_start, "admissions": w.admissions, "complete": w.complete,
             "method": w.method, "days_observed": w.days_observed}
            for w in s.scalars(select(WeeklyAdmission).order_by(WeeklyAdmission.region, WeeklyAdmission.week_start))]
    return _csv(rows, "denguewatch_weekly_admissions.csv")


# ---------------- admin ----------------
class LoginBody(BaseModel):
    username: str
    password: str


@app.post("/api/admin/login")
def admin_login(body: LoginBody, response: Response):
    token = auth.login(body.username, body.password)
    if token is None:
        raise HTTPException(401, "wrong username or password")
    response.set_cookie(auth.COOKIE, token, httponly=True, samesite="lax", max_age=auth.MAX_AGE)
    return {"ok": True, "user": body.username}


@app.post("/api/admin/logout")
def admin_logout(response: Response):
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


@app.get("/api/admin/me")
def admin_me(user: str = Depends(auth.require_admin)):
    return {"user": user}


@app.get("/api/admin/quality")
def admin_quality(user: str = Depends(auth.require_admin), s=Depends(db)):
    from ..data.quality import quality_report
    return quality_report(s)


@app.get("/api/admin/jobs")
def admin_jobs(limit: int = 50, user: str = Depends(auth.require_admin), s=Depends(db)):
    return [{"id": j.id, "job": j.job_name, "step": j.step, "status": j.status, "started_at": j.started_at,
             "finished_at": j.finished_at, "message": (j.message or "")[:500], "retries": j.retry_count}
            for j in s.scalars(select(JobRun).order_by(JobRun.id.desc()).limit(limit))]


_run_thread: threading.Thread | None = None


@app.post("/api/admin/run")
def admin_run(offline: bool = False, user: str = Depends(auth.require_admin)):
    """Start the daily job now, in the background. The lock prevents overlap with the scheduled run."""
    global _run_thread
    from ..pipeline.runner import run_daily
    if _run_thread and _run_thread.is_alive():
        return {"started": False, "message": "a run started from this page is still going"}
    skip = {"collect_dghs", "collect_weather"} if offline else None
    _run_thread = threading.Thread(target=run_daily, kwargs={"skip": skip}, daemon=True)
    _run_thread.start()
    return {"started": True}


@app.post("/api/admin/upload-csv")
async def admin_upload(file: UploadFile = File(...), provenance: str = Form(...),
                       user: str = Depends(auth.require_admin), s=Depends(db)):
    from ..data.aggregate import rebuild_weekly
    from ..ingest.process import import_csv
    content = await file.read()
    result = import_csv(s, content, file.filename or "upload.csv", f"{provenance} (uploaded by {user})")
    rebuild_weekly(s)
    s.commit()
    return result


@app.post("/api/admin/models/{version_id}/approve")
def admin_approve(version_id: int, user: str = Depends(auth.require_admin), s=Depends(db)):
    from ..models.registry import approve
    try:
        mv = approve(s, version_id, user)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"approved": mv.name}


# Serve the built website (frontend/dist) if it exists, so one command runs everything for a demo.
_dist = get_settings().root / "frontend" / "dist"
if _dist.exists():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        target = _dist / path
        if path and target.is_file():
            return FileResponse(target)
        return FileResponse(_dist / "index.html")
