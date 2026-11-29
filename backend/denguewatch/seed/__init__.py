"""Load the datasets saved in data/seed/ into the database.

Used on a fresh machine (a laptop or the GitHub Actions job) so nobody needs to download the
history again. Every step is idempotent: running it twice adds nothing.

1. official/dghs_daily_parsed.csv  -> through import_csv, so the same sum and YTD checks run
2. weather/weather_daily.csv       -> weather_daily (Open-Meteo ERA5)
3. community/combined_division_daily.csv -> community_weekly (separate table, unverified)
"""
from __future__ import annotations

from pathlib import Path

from sqlalchemy.orm import Session

from ..config import get_settings


def seed_dir() -> Path:
    return get_settings().root / "data" / "seed"


def load_seed(session: Session, base: Path | None = None) -> dict:
    from ..data.aggregate import rebuild_weekly
    from ..data.community import load_community
    from ..ingest.process import import_csv
    from ..ingest.weather import import_weather_csv

    base = base or seed_dir()
    out = {}
    off = base / "official" / "dghs_daily_parsed.csv"
    if off.exists():
        out["official"] = import_csv(session, off.read_bytes(), off.name,
                                     "DGHS official daily press releases (Sep-Nov 2026), parsed by the data-audit thread; "
                                     "source_url and sha256 per row in the file")
        out["official"].pop("review_reasons", None)
    w = base / "weather" / "weather_daily.csv"
    if w.exists():
        out["weather"] = import_weather_csv(session, w)
    c = base / "community" / "combined_division_daily.csv"
    if c.exists():
        out["community"] = load_community(session, c)
    out["weekly"] = rebuild_weekly(session)
    session.commit()
    return out
