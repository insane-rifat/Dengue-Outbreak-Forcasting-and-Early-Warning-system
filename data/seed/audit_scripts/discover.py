"""Step 1: discover DGHS dengue press-release PDF links from the official archive page.

What it does: downloads the DGHS archive page once, keeps a copy with its sha256,
and writes output/pdf_inventory.csv (one row per dengue PDF link, with the date in the file name).
Run: python data_audit/scripts/discover.py
"""
import csv, hashlib, re, sys, datetime as dt
from pathlib import Path
import requests

ARCHIVE_URL = "https://dghs.gov.bd/pages/static-pages/dengue-press-release-gxrgtg-6a9eb4cc7a024513d1b8c896"
UA = "DengueWatch-capstone-research/0.1 (student project; polite crawler)"
ROOT = Path(__file__).resolve().parents[1]

def main():
    r = requests.get(ARCHIVE_URL, headers={"User-Agent": UA}, timeout=60)
    r.raise_for_status()
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    snap = ROOT / "raw" / "archive_page" / f"archive_{now}.html"
    snap.parent.mkdir(parents=True, exist_ok=True)
    snap.write_bytes(r.content)
    sha = hashlib.sha256(r.content).hexdigest()
    links = sorted(set(re.findall(r'https?://[^"\'\s<>]+\.pdf', r.text)))
    rows = []
    for u in links:
        if "dashboard.dghs.gov.bd" not in u or "dengue" not in u.lower():
            continue
        m = re.search(r"(20[12]\d)([01]\d)([0-3]\d)", u.rsplit("/", 1)[-1])
        date = f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""
        kind = "vpr_daily" if "/docs/vpr/" in u else "notice_2019_2021"
        rows.append({"report_date": date, "url": u, "series": kind})
    rows.sort(key=lambda x: (x["report_date"], x["url"]))
    out = ROOT / "output" / "pdf_inventory.csv"
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["report_date", "url", "series"])
        w.writeheader(); w.writerows(rows)
    (ROOT / "output" / "archive_page_snapshot.txt").write_text(
        f"url={ARCHIVE_URL}\nfetched_at={now}\nsha256={sha}\nfile={snap.name}\npdf_links_total={len(links)}\ndengue_links={len(rows)}\n")
    print(f"{len(rows)} dengue PDF links -> {out}")

if __name__ == "__main__":
    sys.exit(main())
