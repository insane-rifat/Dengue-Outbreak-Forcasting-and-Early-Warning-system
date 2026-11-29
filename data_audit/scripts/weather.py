"""Step 4: daily weather for each reporting region from the Open-Meteo historical archive (ERA5 reanalysis).

One representative point per region (listed below; approximation, see report). Open-Meteo data is
CC BY 4.0 (attribution: "Weather data by Open-Meteo.com"); free tier is for non-commercial use.
NASA POWER is used automatically as a backup for a region if Open-Meteo fails.
Output: output/weather/<REGION>.csv per region (resumable) and combined output/weather_daily.csv (date, region, variables, source). Missing stays empty.
Run: python data_audit/scripts/weather.py --start 2019-01-01
"""
import argparse, csv, time, datetime as dt
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parents[1]
POINTS = {  # region code: (lat, lon, place used)
    "DNCC": (23.8103, 90.4125, "Dhaka North (Gulshan-Mohakhali)"),
    "DSCC": (23.7231, 90.4086, "Dhaka South (Motijheel-Old Dhaka)"),
    "DHAKA_DIV": (23.9999, 90.4203, "Gazipur (Dhaka Division outside the city corporations)"),
    "MYMENSINGH": (24.7471, 90.4203, "Mymensingh city"),
    "CHATTOGRAM": (22.3569, 91.7832, "Chattogram city"),
    "KHULNA": (22.8456, 89.5403, "Khulna city"),
    "RAJSHAHI": (24.3745, 88.6042, "Rajshahi city"),
    "RANGPUR": (25.7439, 89.2752, "Rangpur city"),
    "BARISHAL": (22.7010, 90.3535, "Barishal city"),
    "SYLHET": (24.8949, 91.8687, "Sylhet city"),
}
OM_VARS = ["temperature_2m_mean", "temperature_2m_max", "temperature_2m_min", "precipitation_sum",
           "relative_humidity_2m_mean", "dew_point_2m_mean"]
NASA_MAP = {"T2M": "temperature_2m_mean", "T2M_MAX": "temperature_2m_max", "T2M_MIN": "temperature_2m_min",
            "PRECTOTCORR": "precipitation_sum", "RH2M": "relative_humidity_2m_mean", "T2MDEW": "dew_point_2m_mean"}
UA = {"User-Agent": "DengueWatch-capstone-research/0.1"}

def open_meteo(lat, lon, start, end):
    for attempt in range(5):
        r = requests.get("https://archive-api.open-meteo.com/v1/archive", headers=UA, timeout=120, params={
            "latitude": lat, "longitude": lon, "start_date": start, "end_date": end,
            "daily": ",".join(OM_VARS), "timezone": "Asia/Dhaka"})
        if r.status_code == 429: print("429, waiting", 120 * (attempt + 1), flush=True); time.sleep(120 * (attempt + 1)); continue
        r.raise_for_status(); d = r.json()["daily"]
        return [{"date": t, **{v: d[v][i] for v in OM_VARS}} for i, t in enumerate(d["time"])]
    raise RuntimeError("open-meteo rate limited")

def nasa_power(lat, lon, start, end):
    r = requests.get("https://power.larc.nasa.gov/api/temporal/daily/point", headers=UA, timeout=180, params={
        "parameters": ",".join(NASA_MAP), "community": "AG", "latitude": lat, "longitude": lon,
        "start": start.replace("-", ""), "end": end.replace("-", ""), "format": "JSON"})
    r.raise_for_status(); p = r.json()["properties"]["parameter"]
    fill = -999
    days = sorted(p["T2M"])
    return [{"date": f"{k[:4]}-{k[4:6]}-{k[6:]}",
             **{NASA_MAP[n]: (None if p[n][k] == fill else p[n][k]) for n in NASA_MAP}} for k in days]

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--start", default="2019-01-01")
    ap.add_argument("--source", choices=["open-meteo", "nasa-power"], default="open-meteo",
                    help="nasa-power builds a full second set in output/weather_nasa/ for consistency checks")
    ap.add_argument("--end", default=(dt.date.today() - dt.timedelta(days=7)).isoformat()); a = ap.parse_args()
    outdir = ROOT / "output" / ("weather" if a.source == "open-meteo" else "weather_nasa"); outdir.mkdir(parents=True, exist_ok=True)
    fields = ["date", "region", *OM_VARS, "source", "lat", "lon"]
    for code, (lat, lon, _) in POINTS.items():
        dest = outdir / f"{code}.csv"
        if dest.exists() and not (a.source == "open-meteo" and "nasa-power" in dest.read_text()[:2000]):
            print(code, "already done, skipping"); continue
        if a.source == "nasa-power":
            rows, src = nasa_power(lat, lon, a.start, a.end), "nasa-power"
        else:
          try:
            rows, src = open_meteo(lat, lon, a.start, a.end), "open-meteo-era5"
          except Exception as e:
            print(code, "open-meteo failed:", e, "-> NASA POWER"); rows, src = nasa_power(lat, lon, a.start, a.end), "nasa-power"
        tmp = dest.with_suffix(".tmp")
        with tmp.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields); w.writeheader()
            for r in rows:
                w.writerow({**{k: ("" if v is None else v) for k, v in r.items()}, "region": code, "source": src, "lat": lat, "lon": lon})
        tmp.rename(dest); print(code, src, len(rows), flush=True); time.sleep(20)
    files = sorted(outdir.glob("*.csv"))
    with (ROOT / "output" / ("weather_daily.csv" if a.source == "open-meteo" else "weather_daily_nasa.csv")).open("w", newline="") as f:
        for i, fp in enumerate(files):
            lines = fp.read_text().splitlines(True)
            f.writelines(lines if i == 0 else lines[1:])
    print("combined", len(files), "regions")

if __name__ == "__main__":
    main()
