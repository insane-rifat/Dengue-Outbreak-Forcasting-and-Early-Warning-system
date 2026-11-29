"""Fallback source: UNB (United News of Bangladesh) articles that report the daily DGHS dengue bulletin.

UNB's robots.txt allows all crawlers. We page through UNB's own site search for "dengue",
keep every article whose title looks like a daily bulletin (hospitalised / die / deaths / cases),
and save the raw HTML unchanged with sha256, URL and fetch time (output/news_manifest.csv).
These are DGHS figures as copied by UNB, so each extracted number keeps its article URL.
Run: python data_audit/scripts/news_unb.py [--max-pages 400]
"""
import argparse, csv, hashlib, re, time, datetime as dt
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parents[1]
UA = "DengueWatch-capstone-research/0.1 (student project; polite crawler)"
OUT = ROOT / "raw" / "news" / "unb"
MANIFEST = ROOT / "output" / "news_manifest.csv"
FIELDS = ["outlet", "url", "local_path", "sha256", "bytes", "http_status", "fetched_at", "title_slug"]
BULLETIN = re.compile(r"dengue.*(hospitali|die|death|claims|lives|cases|patients|admitted)", re.I)
DELAY = 2.0

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--max-pages", type=int, default=400); ap.add_argument("--start-page", type=int, default=1); a = ap.parse_args()
    s = requests.Session(); s.headers["User-Agent"] = UA
    OUT.mkdir(parents=True, exist_ok=True)
    seen = set()
    if MANIFEST.exists():
        seen = {r["url"] for r in csv.DictReader(MANIFEST.open()) if r["http_status"] == "200"}
    new_file = not MANIFEST.exists()
    mf = MANIFEST.open("a", newline=""); w = csv.DictWriter(mf, fieldnames=FIELDS)
    if new_file: w.writeheader()
    empty_pages = 0
    for page in range(a.start_page, a.max_pages + 1):
        try:
            r = s.get("https://unb.com.bd/search", params={"q": "dengue", "page": page}, timeout=60)
        except requests.RequestException as e:
            print("page", page, "error", e, "- waiting 60s", flush=True); time.sleep(60); continue
        links = sorted(set(re.findall(r'href="(https://unb\.com\.bd/category/[^"]+/(\d+))"', r.text)))
        cand = [u for u, _ in links if BULLETIN.search(u.rsplit("/", 2)[-2])]
        print(f"page {page}: {len(links)} links, {len(cand)} bulletin-like", flush=True)
        if not links:
            empty_pages += 1
            if empty_pages >= 2: break
        else:
            empty_pages = 0
        for u in cand:
            if u in seen: continue
            time.sleep(DELAY)
            try:
                ar = s.get(u, timeout=60); code, body = ar.status_code, ar.content
            except requests.RequestException:
                code, body = 0, b""
            aid = u.rsplit("/", 1)[-1]; p = OUT / f"{aid}.html"
            if code == 200: p.write_bytes(body)
            w.writerow({"outlet": "UNB", "url": u, "local_path": str(p.relative_to(ROOT)) if code == 200 else "",
                        "sha256": hashlib.sha256(body).hexdigest() if code == 200 else "", "bytes": len(body),
                        "http_status": code, "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                        "title_slug": u.rsplit("/", 2)[-2]})
            mf.flush(); seen.add(u)
        time.sleep(DELAY)
    print("done", flush=True)

if __name__ == "__main__":
    main()
