"""Daily weather per region from Open-Meteo (ERA5 archive), with NASA POWER as backup.

One point per region (see regions.py). Values: rainfall (mm), mean temperature (C),
mean relative humidity (%). The source of every row is stored, so a switch to the
backup is visible. Open-Meteo data is CC BY 4.0: the dashboard footer credits it.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

import requests
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import WeatherDaily
from ..regions import REGIONS

log = logging.getLogger(__name__)


def fetch_open_meteo(lat: float, lon: float, start: date, end: date, session: requests.Session) -> list[dict]:
    cfg = get_settings().section("weather")
    params = {
        "latitude": lat, "longitude": lon, "start_date": start.isoformat(), "end_date": end.isoformat(),
        "daily": "precipitation_sum,temperature_2m_mean,relative_humidity_2m_mean", "timezone": "Asia/Dhaka",
    }
    resp = session.get(cfg["open_meteo_archive_url"], params=params, timeout=60)
    resp.raise_for_status()
    d = resp.json()["daily"]
    return [
        {"day": date.fromisoformat(t), "precipitation_mm": p, "temp_mean_c": tm, "humidity_mean_pct": h}
        for t, p, tm, h in zip(d["time"], d["precipitation_sum"], d["temperature_2m_mean"], d["relative_humidity_2m_mean"])
    ]


def fetch_nasa_power(lat: float, lon: float, start: date, end: date, session: requests.Session) -> list[dict]:
    cfg = get_settings().section("weather")
    params = {"parameters": "PRECTOTCORR,T2M,RH2M", "community": "AG", "latitude": lat, "longitude": lon,
              "start": start.strftime("%Y%m%d"), "end": end.strftime("%Y%m%d"), "format": "JSON"}
    resp = session.get(cfg["nasa_power_url"], params=params, timeout=90)
    resp.raise_for_status()
    p = resp.json()["properties"]["parameter"]
    fill = -999.0  # NASA POWER marks missing values as -999

    def clean(v):
        return None if v is None or v == fill else v

    out = []
    for key, rain in p["PRECTOTCORR"].items():
        out.append({"day": date(int(key[:4]), int(key[4:6]), int(key[6:])), "precipitation_mm": clean(rain),
                    "temp_mean_c": clean(p["T2M"].get(key)), "humidity_mean_pct": clean(p["RH2M"].get(key))})
    return out


def collect_weather(session: Session, end: date | None = None, http: requests.Session | None = None) -> dict:
    """Fetch every missing day per region, from the configured start date up to `end`."""
    cfg = get_settings().section("weather")
    http = http or requests.Session()
    http.headers.setdefault("User-Agent", get_settings().section("dghs").get("user_agent", "DengueWatch"))
    end = end or (date.today() - timedelta(days=6))  # ERA5 arrives about 5 days late
    stats = {"rows": 0, "backup_used": [], "failed": []}
    for code, (_name, _bn, lat, lon) in REGIONS.items():
        last = session.scalar(select(func.max(WeatherDaily.day)).where(WeatherDaily.region == code))
        start = (last + timedelta(days=1)) if last else date.fromisoformat(cfg.get("start_date", "2019-01-01"))
        if start > end:
            continue
        rows, source = None, None
        for attempt in range(2):
            try:
                rows, source = fetch_open_meteo(lat, lon, start, end, http), "open-meteo"
                break
            except (requests.RequestException, KeyError, ValueError) as exc:
                log.warning("Open-Meteo failed for %s (attempt %d): %s", code, attempt + 1, exc)
        if rows is None:
            try:
                rows, source = fetch_nasa_power(lat, lon, start, end, http), "nasa-power"
                stats["backup_used"].append(code)
            except (requests.RequestException, KeyError, ValueError) as exc:
                stats["failed"].append(f"{code}: {exc}")
                continue
        for r in rows:
            exists = session.scalar(select(WeatherDaily).where(WeatherDaily.region == code, WeatherDaily.day == r["day"]))
            if exists is None:
                session.add(WeatherDaily(region=code, source=source, **r))
                stats["rows"] += 1
        session.commit()
    return stats


def import_weather_csv(session: Session, path) -> dict:
    """Load a weather CSV saved by the data-audit thread (Open-Meteo ERA5) into weather_daily.

    Columns used: date, region, precipitation_sum, temperature_2m_mean, relative_humidity_2m_mean, source.
    Existing (region, day) rows are kept as they are (idempotent)."""
    import pandas as pd

    df = pd.read_csv(path)
    have = {(r, d) for r, d in session.execute(select(WeatherDaily.region, WeatherDaily.day)).all()}
    added = 0
    for r in df.itertuples(index=False):
        day = date.fromisoformat(str(r.date))
        if (r.region, day) in have:
            continue

        def val(x):
            return None if pd.isna(x) else float(x)

        session.add(WeatherDaily(region=r.region, day=day, precipitation_mm=val(r.precipitation_sum),
                                 temp_mean_c=val(r.temperature_2m_mean), humidity_mean_pct=val(r.relative_humidity_2m_mean),
                                 source="open-meteo" if "open-meteo" in str(r.source) else str(r.source)))
        added += 1
    session.commit()
    return {"rows_added": added}
