"""Weekly feature table, built only from information available at the end of week t.

For each region and week t we build:
- lag_1..lag_4: admissions in weeks t, t-1, t-2, t-3   (lag_1 = the current, just-completed week)
- roll_mean_4: mean of lag_1..lag_4
- log versions of the above (log1p)
- growth: log1p(lag_1) - log1p(lag_2)
- week-of-year as sine and cosine (seasonality)
- rain_sum, temp_mean, humidity_mean of weeks t-1, t-3, t-5, t-7 (weather lagged 2 to 8 weeks
  relative to the target, because breeding to admission takes weeks)
- target_h: admissions in week t + h  (h = forecast horizon)

Missing weeks are never filled. A row whose lags or target fall on an
incomplete week has NaN there and is dropped for training. Rows use only
past values: a test proves that changing a future value does not change them.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import WeatherDaily
from ..regions import NATIONAL, REGION_CODES

LAG_COLS = ["lag_1", "lag_2", "lag_3", "lag_4"]
WEATHER_LAGS = [1, 3, 5, 7]
WEATHER_VARS = ["rain_sum", "temp_mean", "humidity_mean"]


def weekly_weather(session: Session) -> pd.DataFrame:
    rows = session.execute(select(WeatherDaily.region, WeatherDaily.day, WeatherDaily.precipitation_mm,
                                  WeatherDaily.temp_mean_c, WeatherDaily.humidity_mean_pct)).all()
    df = pd.DataFrame(rows, columns=["region", "day", "rain", "temp", "hum"])
    if df.empty:
        return pd.DataFrame(columns=["region", "week_start"] + WEATHER_VARS)
    df["day"] = pd.to_datetime(df["day"])
    df["week_start"] = df["day"] - pd.to_timedelta(df["day"].dt.weekday, unit="D")
    g = df.groupby(["region", "week_start"])
    out = pd.DataFrame({
        "rain_sum": g["rain"].sum(min_count=7),   # a week with a missing day stays NaN
        "temp_mean": g["temp"].mean(),
        "humidity_mean": g["hum"].mean(),
        "n": g["rain"].count(),
    }).reset_index()
    out.loc[out["n"] < 7, ["temp_mean", "humidity_mean"]] = np.nan
    out = out.drop(columns="n")
    # Dhaka division including the city corporations = average of its three points.
    from ..regions import DHAKA_DIV_TOTAL, DHAKA_PARTS
    dt = out[out["region"].isin(DHAKA_PARTS)].groupby("week_start")[WEATHER_VARS].mean().reset_index()
    dt["region"] = DHAKA_DIV_TOTAL
    out = pd.concat([out, dt], ignore_index=True)
    # National weather = average of the ten region points.
    nat = out[out["region"].isin(REGION_CODES)].groupby("week_start")[WEATHER_VARS].mean().reset_index()
    nat["region"] = NATIONAL
    return pd.concat([out, nat], ignore_index=True)


def build_features(weekly: pd.DataFrame, weather: pd.DataFrame | None, horizons=(1, 2)) -> pd.DataFrame:
    """weekly: columns region, week_start, admissions (NaN if incomplete). Returns one row per region-week."""
    frames = []
    for region, g in weekly.groupby("region"):
        g = g.sort_values("week_start").set_index("week_start")
        # Re-index to a continuous weekly calendar so a missing week is a gap, not skipped.
        full = pd.date_range(g.index.min(), g.index.max(), freq="7D")
        y = g["admissions"].reindex(full).astype(float)
        f = pd.DataFrame(index=full)
        f.index.name = "week_start"
        f["region"] = region
        f["y"] = y
        for k in range(1, 5):
            f[f"lag_{k}"] = y.shift(k - 1)
        f["roll_mean_4"] = f[LAG_COLS].mean(axis=1, skipna=False)
        for c in LAG_COLS + ["roll_mean_4"]:
            f[f"log_{c}"] = np.log1p(f[c])
        f["growth"] = f["log_lag_1"] - f["log_lag_2"]
        woy = f.index.isocalendar().week.astype(float).to_numpy()
        f["woy_sin"] = np.sin(2 * np.pi * woy / 52.18)
        f["woy_cos"] = np.cos(2 * np.pi * woy / 52.18)
        f["seasonal_last_year"] = y.shift(52)
        if weather is not None and not weather.empty:
            w = weather[weather["region"] == region].set_index("week_start")[WEATHER_VARS].reindex(full)
            for lag in WEATHER_LAGS:
                for v in WEATHER_VARS:
                    f[f"{v}_lag{lag}"] = w[v].shift(lag)
        for h in horizons:
            f[f"target_{h}"] = y.shift(-h)
        frames.append(f.reset_index())
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def feature_columns(df: pd.DataFrame, use_weather: bool = True) -> list[str]:
    base = ["log_lag_1", "log_lag_2", "log_lag_3", "log_lag_4", "log_roll_mean_4", "growth", "woy_sin", "woy_cos"]
    if use_weather:
        base += [c for c in df.columns if any(c.startswith(v + "_lag") for v in WEATHER_VARS)]
    return base
