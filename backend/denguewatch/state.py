"""Save the database (and the files of approved models) so the next GitHub run can continue.

    python -m denguewatch save-state DIR

Writes DIR/denguewatch.db and DIR/artifacts/<approved model files>. The GitHub job publishes
DIR on the gh-pages branch and restores it at the start of the next run. All data in it is
public (DGHS reports, weather, community datasets, forecasts); it holds no passwords.
"""
from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

from sqlalchemy import select


def save_state(out_dir: Path) -> dict:
    from .config import get_settings
    from .db import ModelVersion, get_session, reset_engines

    out_dir = Path(out_dir)
    (out_dir / "artifacts").mkdir(parents=True, exist_ok=True)
    s = get_session()
    files = [Path(p).name for p in s.scalars(select(ModelVersion.file_path).where(
        ModelVersion.status == "approved", ModelVersion.file_path.is_not(None)))]
    db_path = Path(s.get_bind().url.database)
    s.close()
    reset_engines()
    con = sqlite3.connect(db_path)
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    backup = sqlite3.connect(out_dir / "denguewatch.db")
    con.backup(backup)  # a consistent copy even while WAL files exist
    backup.close()
    con.close()
    copied = []
    for name in files:
        src = get_settings().path("model_dir") / name
        if src.exists():
            shutil.copy2(src, out_dir / "artifacts" / name)
            copied.append(name)
    return {"database": str(out_dir / "denguewatch.db"), "model_files": copied}
