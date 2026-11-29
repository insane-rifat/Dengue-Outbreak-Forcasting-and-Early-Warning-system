"""Fallback source: exact copies of DGHS PDFs saved by the Internet Archive (web.archive.org).

Used only for files we could not get from DGHS itself. Each copy is the archived original bytes
(the "id_" raw form, no Wayback toolbar), saved under raw/wayback/ and logged in
output/download_manifest.csv with source_type=wayback and the capture time, so it can be checked
against or replaced by the DGHS original later.
Run: python data_audit/scripts/wayback.py
"""
import csv, hashlib, time, datetime as dt
from pathlib import Path
import requests
import download as dl  # same folder

ROOT = dl.ROOT
CDX = "https://web.archive.org/cdx/search/cdx"

def captures(prefix):
    params = {"url": prefix, "matchType": "prefix", "output": "json", "filter": "statuscode:200",
              "collapse": "urlkey", "fl": "timestamp,original,mimetype,length"}
    r = requests.get(CDX, params=params, headers={"User-Agent": dl.UA}, timeout=180); r.raise_for_status()
    rows = r.json()
    return {row[1].replace("http://", "https://").replace(":80/", "/"): row for row in rows[1:]}

def main():
    inv = list(csv.DictReader((ROOT / "output" / "pdf_inventory.csv").open()))
    caps = {}
    for pre in ["dashboard.dghs.gov.bd/osource/images/docs/vpr/", "dashboard.dghs.gov.bd/osource/images/docs/Notice/"]:
        caps.update(captures(pre)); time.sleep(5)
    print("captures found:", len(caps), flush=True)
    s = requests.Session(); s.headers["User-Agent"] = dl.UA
    for r in inv:
        if dl.local_path(r["url"]).exists(): continue
        cap = caps.get(r["url"])
        if not cap: continue
        p = ROOT / "raw" / "wayback" / r["url"].split("dashboard.dghs.gov.bd/", 1)[-1]
        if p.exists(): continue
        url = f"https://web.archive.org/web/{cap[0]}id_/{cap[1]}"
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        for attempt in range(4):
            try:
                resp = s.get(url, timeout=120); code, body = resp.status_code, resp.content
            except requests.RequestException:
                code, body = 0, b""
            if code in (429, 0) or code >= 500: time.sleep(30 * (attempt + 1)); continue
            break
        ok = code == 200 and body[:5] == b"%PDF-"
        if ok:
            p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(body)
        dl.log({"report_date": r["report_date"], "url": r["url"], "local_path": str(p.relative_to(ROOT)) if ok else "",
                "sha256": hashlib.sha256(body).hexdigest() if ok else "", "bytes": len(body), "http_status": code,
                "fetched_at": now, "source_type": "wayback",
                "note": f"capture={cap[0]} archived_url={url}" + ("" if ok else " failed")})
        time.sleep(2)
    print("done", flush=True)

if __name__ == "__main__":
    main()
