"""Export every public API answer as a JSON file, for the static website on GitHub Pages.

    python -m denguewatch export-static ../frontend/public/data

The React site built with VITE_STATIC=1 reads these files instead of calling the API
(/api/overview -> data/overview.json). The files are made by calling the real API in-process,
so the static site shows exactly what the API would show. Admin endpoints are not exported.
"""
from __future__ import annotations

import json
from pathlib import Path


def export_static(out_dir: Path) -> dict:
    from fastapi.testclient import TestClient

    from .api.main import ALL_CODES, app
    from .regions import DIVISION_CODES, NATIONAL

    out_dir = Path(out_dir)
    client = TestClient(app)
    paths = ["status", "regions", "overview", "forecasts/latest", "models", "monitoring", "alerts", "conditions", "study"]
    paths += [f"regions/{c}/history" for c in ALL_CODES]
    paths += [f"conditions/{c}" for c in [*DIVISION_CODES, NATIONAL]]
    written, skipped = 0, []
    for p in paths:
        r = client.get(f"/api/{p}", params={"weeks": 156} if p.endswith("history") else None)
        if r.status_code != 200:
            skipped.append(f"{p}: HTTP {r.status_code}")
            continue
        f = out_dir / f"{p}.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(r.json(), ensure_ascii=False))
        written += 1
    for name in ("forecasts.csv", "weekly.csv"):
        r = client.get(f"/api/export/{name}")
        if r.status_code == 200:
            (out_dir / "export").mkdir(parents=True, exist_ok=True)
            (out_dir / "export" / name).write_bytes(r.content)
            written += 1
    return {"written": written, "skipped": skipped, "out_dir": str(out_dir)}
