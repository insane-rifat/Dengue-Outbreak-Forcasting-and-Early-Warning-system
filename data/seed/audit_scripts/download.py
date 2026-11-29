"""Step 2: download every PDF in output/pdf_inventory.csv, politely, keeping originals.

- One request at a time, a pause between requests (DELAY seconds).
- Files already downloaded are skipped, so the script can be re-run safely (resume).
- Every attempt is logged in output/download_manifest.csv: url, local file, sha256, bytes,
  http status, fetched_at, source_type. Originals are never edited.
- If the server keeps failing (e.g. 502), the script waits and tries again later instead of hammering it.
Run: python data_audit/scripts/download.py [--max-hours 6]
"""
import argparse, csv, hashlib, time, datetime as dt
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parents[1]
UA = "DengueWatch-capstone-research/0.1 (student project; polite crawler)"
DELAY = 1.5
MANIFEST = ROOT / "output" / "download_manifest.csv"
FIELDS = ["report_date", "url", "local_path", "sha256", "bytes", "http_status", "fetched_at", "source_type", "note"]

def local_path(url):
    tail = url.split("dashboard.dghs.gov.bd/", 1)[-1]
    return ROOT / "raw" / "dghs" / tail

def log(row):
    new = not MANIFEST.exists()
    with MANIFEST.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new: w.writeheader()
        w.writerow(row)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--max-hours", type=float, default=6); a = ap.parse_args()
    deadline = time.time() + a.max_hours * 3600
    inv = list(csv.DictReader((ROOT / "output" / "pdf_inventory.csv").open()))
    s = requests.Session(); s.headers["User-Agent"] = UA
    pending = [r for r in inv if not local_path(r["url"]).exists()]
    fails_in_row, wait = 0, 300
    while pending and time.time() < deadline:
        r = pending[0]; p = local_path(r["url"])
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        try:
            resp = s.get(r["url"], timeout=60); code = resp.status_code; body = resp.content
        except requests.RequestException as e:
            code, body = 0, b""; err = str(e)[:200]
        else:
            err = ""
        ok = code == 200 and body[:5] == b"%PDF-"
        if ok:
            p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(body)
            log({"report_date": r["report_date"], "url": r["url"], "local_path": str(p.relative_to(ROOT)),
                 "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body), "http_status": code,
                 "fetched_at": now, "source_type": "dghs_official", "note": ""})
            pending.pop(0); fails_in_row, wait = 0, 300
        elif code == 404 or (code == 200 and not ok):
            log({"report_date": r["report_date"], "url": r["url"], "local_path": "", "sha256": "", "bytes": len(body),
                 "http_status": code, "fetched_at": now, "source_type": "dghs_official",
                 "note": "not_found" if code == 404 else "not_a_pdf"})
            pending.pop(0)
        else:
            fails_in_row += 1
            if fails_in_row >= 3:
                print(f"{now} server error {code} {err}; waiting {wait}s", flush=True)
                time.sleep(wait); wait = min(wait * 2, 1800); fails_in_row = 0
        time.sleep(DELAY)
    print(f"done; {len(pending)} still pending", flush=True)

if __name__ == "__main__":
    main()
