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
  community-study          train on community data, test on official 2026 weeks; writes docs/community_study.*
  export-static DIR        write every public API answer as JSON (for the GitHub Pages site)
  save-state DIR           copy the database and approved model files to DIR (GitHub job)
  load-seed                load data/seed/ (official CSV, weather, community data) into the database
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
    sub.add_parser("load-seed")
    cs = sub.add_parser("community-study")
    cs.add_argument("--if-missing", action="store_true", help="only run if no community-trained model is stored yet")
    ss = sub.add_parser("save-state")
    ss.add_argument("out_dir")
    es = sub.add_parser("export-static")
    es.add_argument("out_dir")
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
    elif a.cmd == "load-seed":
        from .seed import load_seed
        print(json.dumps(load_seed(s), indent=2, default=str))
    elif a.cmd == "community-study":
        from .config import get_settings
        from .models.community_study import results_markdown, run_study
        from sqlalchemy import select

        from .db import ModelVersion
        wanted = get_settings().section("community_study").get("models", [])
        have = set(s.scalars(select(ModelVersion.model_type).where(ModelVersion.name.like("community-%"))).all())
        if a.if_missing and have and set(wanted) <= have:
            print("community study already stored for every configured model; skipping (run without --if-missing to repeat it)")
            return 0
        res = run_study(s)
        docs = get_settings().root / "docs"
        docs.mkdir(exist_ok=True)
        (docs / "community_study.json").write_text(json.dumps(res, indent=1, default=str))
        (docs / "community_study.md").write_text(results_markdown(res))
        print(results_markdown(res))
    elif a.cmd == "save-state":
        from .state import save_state
        s.close()
        print(json.dumps(save_state(Path(a.out_dir)), indent=2))
        return 0
    elif a.cmd == "export-static":
        from .export_static import export_static
        print(json.dumps(export_static(Path(a.out_dir)), indent=2))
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
