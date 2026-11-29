"""The daily job: one command runs every step in order, safely re-runnable.

    python -m denguewatch run-daily

Steps (each recorded in job_runs):
  1 collect_dghs      download new press-release PDFs (skips files already stored)
  2 extract_validate  parse PDFs, check sums, accept or send to review
  3 collect_weather   fetch missing weather days (Open-Meteo, NASA POWER backup)
  4 build_weekly      recompute weekly totals
  5 evaluate          score past forecasts whose target week is now complete
  6 monitor           fallback rule and drift rule
  7 forecast          issue 1 and 2 week forecasts from the newest complete week
  8 risk              risk levels, two-update rule, alert history

A lock file stops two runs overlapping. If a step fails, steps that depend on
it are skipped, so a bad day never overwrites good results. Steps 1 and 3 need
the internet; if they fail, the rest still runs on the data already stored.
"""
from __future__ import annotations

import logging
import os
import time
import traceback
from contextlib import contextmanager
from datetime import datetime, timedelta

from ..config import get_settings
from ..db import JobRun, get_session, utcnow

log = logging.getLogger(__name__)

STALE_LOCK = timedelta(hours=6)


class LockBusy(RuntimeError):
    pass


@contextmanager
def run_lock():
    path = get_settings().path("lock_file")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        age = datetime.now() - datetime.fromtimestamp(path.stat().st_mtime)
        if age > STALE_LOCK:
            path.unlink()  # a crashed run left it behind
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise LockBusy("another run is active") from exc
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        yield
    finally:
        path.unlink(missing_ok=True)


def _steps():
    from ..data.aggregate import rebuild_weekly
    from ..ingest.dghs_collect import collect_new_reports
    from ..ingest.process import process_pending_documents
    from ..ingest.weather import collect_weather
    from ..models.live import issue_forecasts
    from ..monitoring.rules import evaluate_forecasts, run_rules
    from ..risk.assess import assess_risk

    def weekly(s):
        r = rebuild_weekly(s)
        s.commit()
        return r

    # name, function, retries, depends_on
    return [
        ("collect_dghs", collect_new_reports, 3, []),
        ("extract_validate", process_pending_documents, 1, []),
        ("collect_weather", collect_weather, 2, []),
        ("build_weekly", weekly, 1, ["extract_validate"]),
        ("evaluate", evaluate_forecasts, 1, ["build_weekly"]),
        ("monitor", run_rules, 1, ["evaluate"]),
        ("forecast", issue_forecasts, 1, ["build_weekly", "monitor"]),
        ("risk", assess_risk, 1, ["forecast"]),
    ]


def run_daily(skip: set[str] | None = None, steps=None) -> dict:
    skip = skip or set()
    session = get_session()
    results: dict[str, dict] = {}
    try:
        with run_lock():
            job = JobRun(job_name="run-daily", status="running")
            session.add(job)
            session.commit()
            failed: set[str] = set()
            for name, fn, retries, deps in (steps or _steps()):
                if name in skip:
                    results[name] = {"status": "skipped", "message": "skipped by option"}
                    continue
                if any(d in failed for d in deps):
                    results[name] = {"status": "skipped", "message": "a step it depends on failed"}
                    failed.add(name)
                    session.add(JobRun(job_name="run-daily", step=name, status="skipped", finished_at=utcnow(),
                                       message="dependency failed"))
                    session.commit()
                    continue
                step = JobRun(job_name="run-daily", step=name, status="running")
                session.add(step)
                session.commit()
                for attempt in range(1, retries + 1):
                    try:
                        out = fn(session)
                        session.commit()
                        step.status, step.message = "success", str(out)[:2000]
                        results[name] = {"status": "success", "result": out}
                        break
                    except Exception as exc:  # recorded, never silently ignored
                        session.rollback()
                        step.retry_count = attempt
                        step.status, step.message = "failed", f"{exc}\n{traceback.format_exc()[-1500:]}"
                        results[name] = {"status": "failed", "message": str(exc)}
                        if attempt < retries:
                            time.sleep(min(30, 5 * attempt))
                step.finished_at = utcnow()
                session.add(step)
                session.commit()
                if step.status == "failed":
                    failed.add(name)
            job.finished_at = utcnow()
            job.status = "success" if not failed else "failed"
            job.message = "failed steps: " + ", ".join(sorted(failed)) if failed else "all steps succeeded"
            session.add(job)
            session.commit()
            results["_job"] = {"status": job.status, "message": job.message}
    except LockBusy:
        session.add(JobRun(job_name="run-daily", status="skipped", finished_at=utcnow(), message="skipped, already running"))
        session.commit()
        results["_job"] = {"status": "skipped", "message": "another run is active"}
    finally:
        session.close()
    return results
