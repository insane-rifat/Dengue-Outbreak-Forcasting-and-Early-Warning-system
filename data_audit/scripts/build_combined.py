"""Combine all division-level daily admissions into one tidy file for modelling.

Output: output/combined_division_daily.csv with columns
  date, region, admissions_24h, source, verified, note
Regions are the 8 divisions (Dhaka = whole division incl. city corporations, code DHAKA_DIV_TOTAL).
Sources, in priority order when the same date appears twice:
  1. dghs_official_2026  - DGHS press-release PDFs (verified, sum checks pass). DNCC+DSCC+DHAKA_DIV summed to DHAKA_DIV_TOTAL.
  2. mendeley_z5mvwrfgsz - community daily 2022-2024 (CC BY 4.0, hash verified, not checked against DGHS PDFs)
  3. user_upload_kaggle  - community daily 2019-2023 (uploaded by user); all-zero days dropped as suspected missing
Missing stays missing: no gap filling here. verified = True only for official DGHS rows.
Run: python data_audit/scripts/build_combined.py
"""
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SEC = ROOT / "raw" / "secondary"
NAME = {"barisal": "BARISHAL", "barishal": "BARISHAL", "chittagong": "CHATTOGRAM", "chattogram": "CHATTOGRAM",
        "chottogram": "CHATTOGRAM", "dhaka": "DHAKA_DIV_TOTAL", "khulna": "KHULNA", "mymensingh": "MYMENSINGH",
        "rajshahi": "RAJSHAHI", "rangpur": "RANGPUR", "sylhet": "SYLHET", "sylet": "SYLHET"}

def official():
    p = pd.read_csv(ROOT / "output" / "dghs_daily_parsed.csv")
    p = p[p.region != "NATIONAL"].copy()
    p["admissions_24h"] = pd.to_numeric(p.admissions_24h, errors="coerce")
    dh = p[p.region.isin(["DNCC", "DSCC", "DHAKA_DIV"])].groupby("report_date").admissions_24h.agg(
        lambda s: s.sum() if s.notna().sum() == 3 else float("nan")).reset_index()
    dh["region"] = "DHAKA_DIV_TOTAL"
    rest = p[~p.region.isin(["DNCC", "DSCC", "DHAKA_DIV"])][["report_date", "region", "admissions_24h"]]
    o = pd.concat([rest, dh]).rename(columns={"report_date": "date"})
    o["source"] = "dghs_official_2026"; o["verified"] = True; o["note"] = ""
    return o.dropna(subset=["admissions_24h"])

def mendeley():
    out = []
    for f in sorted((SEC / "mendeley_z5mvwrfgsz").glob("*.csv")):
        if f.name == "PROVENANCE.csv": continue
        d = pd.read_csv(f); c = [x for x in d.columns if "effected" in x][0]
        out.append(pd.DataFrame({"date": pd.to_datetime(d.Date, format="%d-%m-%y").dt.strftime("%Y-%m-%d"),
                                 "region": NAME[f.stem.lower()], "admissions_24h": pd.to_numeric(d[c], errors="coerce")}))
    m = pd.concat(out); m["source"] = "mendeley_z5mvwrfgsz"; m["verified"] = False; m["note"] = ""
    return m.dropna(subset=["admissions_24h"])

def upload():
    d = pd.read_csv(SEC / "user_upload_kaggle_like" / "dengu_dataset.csv", dtype=str)
    d.columns = [c.strip() for c in d.columns]
    d["date"] = pd.to_datetime(d.Month.str.strip(), format="mixed", dayfirst=True).dt.strftime("%Y-%m-%d")
    d["region"] = d.District.str.strip().str.lower().map(NAME)
    d["admissions_24h"] = pd.to_numeric(d.Patients.str.strip(), errors="coerce")
    zero_days = d.groupby("date").admissions_24h.sum().loc[lambda s: s == 0].index
    d = d[~d.date.isin(zero_days)]
    d = d[["date", "region", "admissions_24h"]].copy(); d["source"] = "user_upload_kaggle"; d["verified"] = False
    d["note"] = ""
    return d.dropna(subset=["admissions_24h"])

def main():
    allr = pd.concat([official(), mendeley(), upload()])
    pri = {"dghs_official_2026": 0, "mendeley_z5mvwrfgsz": 1, "user_upload_kaggle": 2}
    allr["p"] = allr.source.map(pri)
    allr = allr.sort_values(["date", "region", "p"])
    # note disagreements between community sources on the same day
    g = allr.groupby(["date", "region"]).admissions_24h.agg(["nunique", "count"])
    disagree = g[(g["count"] > 1) & (g["nunique"] > 1)].index
    best = allr.drop_duplicates(["date", "region"]).set_index(["date", "region"])
    best.loc[best.index.isin(disagree), "note"] = "sources disagree on this day"
    best = best.drop(columns="p").reset_index()
    best["admissions_24h"] = best.admissions_24h.astype(int)
    best.to_csv(ROOT / "output" / "combined_division_daily.csv", index=False)
    print(best.groupby("source").agg(rows=("date", "size"), first=("date", "min"), last=("date", "max")))
    print("days with disagreement:", len(disagree))

if __name__ == "__main__":
    main()
