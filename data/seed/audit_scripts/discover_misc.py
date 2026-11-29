"""Discover and download DGHS dengue press releases from the newer DGHS list page
(used from about Sep 2026, PDFs stored on DGHS's government object storage).

Lists every page of the "miscellaneous infos" dengue press-release list, reads the report date from
the title ("ডেঙ্গু প্রেস রিলিজ (DD/MM/YYYY)", Bangla digits), appends rows to output/pdf_inventory_misc.csv,
then downloads each PDF politely and logs it in output/download_manifest.csv (source_type=dghs_official_misc).
Run: python data_audit/scripts/discover_misc.py
"""
import csv, hashlib, re, time, html, datetime as dt
from pathlib import Path
import requests
import download as dl

ROOT = dl.ROOT
LIST = "https://dghs.gov.bd/pages/miscellaneous-infos?filters=%7B%22miscellaneous_info_type%22%3A%226a9cf0471fa8cd87d1f50227%22%7D"
BN = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

def main():
    s = requests.Session(); s.headers["User-Agent"] = dl.UA
    items, page = [], 1
    while page < 200:
        r = s.get(LIST + f"&page={page}", timeout=60); r.raise_for_status()
        found = 0
        for m in re.finditer(r'href="(https://objectstorage[^"]+\.pdf)"', r.text):
            ctx = html.unescape(re.sub(r"<[^>]+>", " ", r.text[max(0, m.start() - 1500):m.start()]))
            t = re.findall(r"ডেঙ্গু[^()]{0,40}\(([০-৯0-9/\\.-]+)\)", ctx)
            if not t: continue
            d = t[-1].translate(BN).replace("\\", "/").replace(".", "/").replace("-", "/")
            try: date = dt.datetime.strptime(d, "%d/%m/%Y").date().isoformat()
            except ValueError: date = ""
            items.append({"report_date": date, "url": m.group(1), "series": "misc_list", "title_date_raw": t[-1]}); found += 1
        print("page", page, found, flush=True)
        if not found: break
        page += 1; time.sleep(1.5)
    seen, uniq = set(), []
    for it in items:
        if it["url"] not in seen: seen.add(it["url"]); uniq.append(it)
    uniq.sort(key=lambda x: x["report_date"])
    with (ROOT / "output" / "pdf_inventory_misc.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["report_date", "url", "series", "title_date_raw"]); w.writeheader(); w.writerows(uniq)
    print(len(uniq), "PDFs listed", flush=True)
    for it in uniq:
        p = ROOT / "raw" / "dghs_misc" / f"{it['report_date'] or 'nodate'}_{it['url'].rsplit('/', 1)[-1]}"
        if p.exists(): continue
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        try:
            resp = s.get(it["url"], timeout=90); code, body = resp.status_code, resp.content
        except requests.RequestException:
            code, body = 0, b""
        ok = code == 200 and body[:5] == b"%PDF-"
        if ok: p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(body)
        dl.log({"report_date": it["report_date"], "url": it["url"], "local_path": str(p.relative_to(ROOT)) if ok else "",
                "sha256": hashlib.sha256(body).hexdigest() if ok else "", "bytes": len(body), "http_status": code,
                "fetched_at": now, "source_type": "dghs_official_misc", "note": "" if ok else "failed"})
        time.sleep(1.5)
    print("download done", flush=True)

if __name__ == "__main__":
    main()
