"""Command line: python -m denguewatch <command>

Commands
  init-db                  create the database tables
  run-daily [--offline]    the scheduled job (all steps); --offline skips internet steps
  collect [--limit N]      download new DGHS reports only
  process                  parse and validate downloaded reports
  import-csv FILE --provenance TEXT   import a CSV through the same validation
  add-file FILE --date YYYY-MM-DD --url URL --provenance TEXT   add a hand-downloaded PDF (e.g. news-site copy)
  weather                  fetch missing weather days
  weekly                   rebuild weekly totals
  quality-report           print data coverage and problems
  train-candidate --level national|regional|division  backtest and save candidate models (never deploys)
  approve-model ID --by NAME                  approve a model version for live use (Gate 2)
  list-models
  hash-password            make a password hash for .env
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="denguewatch")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db")
    rd = sub.add_parser("run-daily")
    rd.add_argument("--offline", action="store_true", help="skip steps that need the internet")
    c = sub.add_parser("collect")
    c.add_argument("--limit", type=int)
    c.add_argument("--since", type=date.fromisoformat)
    sub.add_parser("process")
    ic = sub.add_parser("import-csv")
    ic.add_argument("file")
    ic.add_argument("--provenance", required=True)
    af = sub.add_parser("add-file")
    af.add_argument("file")
    af.add_argument("--date", type=date.fromisoformat, required=True)
    af.add_argument("--url", required=True)
    af.add_argument("--provenance", required=True)
    af.add_argument("--kind", default="news_copy")
    sub.add_parser("weather")
    sub.add_parser("weekly")
    sub.add_parser("quality-report")
    tc = sub.add_parser("train-candidate")
    tc.add_argument("--level", choices=["national", "regional", "division"], required=True)
    am = sub.add_parser("approve-model")
    am.add_argument("id", type=int)
    am.add_argument("--by", required=True)
    sub.add_parser("list-models")
    sub.add_parser("hash-password")
    a = p.parse_args(argv)

    from .db import get_session

    if a.cmd == "hash-password":
        import getpass

        from .api.auth import hash_password
        print(hash_password(getpass.getpass("New admin password: ")))
        return 0
    if a.cmd == "run-daily":
        from .pipeline.runner import run_daily
        res = run_daily(skip={"collect_dghs", "collect_weather"} if a.offline else None)
        for k, v in res.items():
            print(f"{k:18s} {v.get('status')}  {str(v.get('result', v.get('message', '')))[:200]}")
        return 0 if res.get("_job", {}).get("status") in ("success", "skipped") else 1

    s = get_session()
    if a.cmd == "init-db":
        print("database ready")
    elif a.cmd == "collect":
        from .ingest.dghs_collect import collect_new_reports
        print(json.dumps(collect_new_reports(s, limit=a.limit, since=a.since), indent=2, default=str))
    elif a.cmd == "process":
        from .ingest.process import process_pending_documents
        print(process_pending_documents(s))
    elif a.cmd == "import-csv":
        from .ingest.process import import_csv
        print(json.dumps(import_csv(s, Path(a.file).read_bytes(), Path(a.file).name, a.provenance), indent=2, default=str))
    elif a.cmd == "add-file":
        from .ingest.dghs_collect import register_local_file
        doc, created = register_local_file(s, Path(a.file), a.url, a.date, a.kind, a.provenance)
        s.commit()
        print(("added" if created else "already stored"), doc.id)
    elif a.cmd == "weather":
        from .ingest.weather import collect_weather
        print(collect_weather(s))
    elif a.cmd == "weekly":
        from .data.aggregate import rebuild_weekly
        print(rebuild_weekly(s))
        s.commit()
    elif a.cmd == "quality-report":
        from .data.quality import quality_report
        print(json.dumps(quality_report(s), indent=2, default=str))
    elif a.cmd == "train-candidate":
        from .models.registry import train_candidates
        out = train_candidates(s, a.level)
        out.pop("predictions", None)
        print(json.dumps(out, indent=2, default=str))
    elif a.cmd == "approve-model":
        from .models.registry import approve
        mv = approve(s, a.id, a.by)
        print(f"approved {mv.name} (id {mv.id})")
    elif a.cmd == "list-models":
        from sqlalchemy import select

        from .db import ModelVersion
        for mv in s.scalars(select(ModelVersion).order_by(ModelVersion.id)):
            print(mv.id, mv.name, mv.status, mv.train_end)
    s.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
