"""Parse the division table of DGHS daily dengue press-release PDFs (2026 'misc list' layout).

The PDF text uses a legacy Bangla font, so words come out garbled, but digits are clean Bangla
numerals and rows always appear in the same order. For each row we read 6 numbers:
admissions_24h, deaths_24h, admissions_ytd, deaths_ytd, discharged_ytd, currently_admitted.
Each division row is matched by a garbled-name keyword AND by its serial number, then the
8 rows must add up to the printed national total ("sum check"). Missing values stay empty.
Output: output/dghs_daily_parsed.csv (agreed schema) appended/replaced for these files.
Run: python data_audit/scripts/parse_pdf_misc.py
"""
import csv, re, subprocess, sys, logging
logging.getLogger("pdfminer").setLevel(logging.ERROR)
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BN = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
# serial -> (region code, keyword found in the garbled division name)
ORDER = {1: ("DHAKA_DIV_TOTAL", ("ঢোকো", "ঢাকা")), 2: ("MYMENSINGH", ("মন", "নরসিংহ", "সিংহ")),
         3: ("CHATTOGRAM", ("চট্টগ্র",)), 4: ("KHULNA", ("লনো", "খুলনা", "লনা")), 5: ("RAJSHAHI", ("জশোহী", "জশাহী")),
         6: ("RANGPUR", ("িংপয", "িংপু", "রংপু")), 7: ("BARISHAL", ("শোল", "শাল")), 8: ("SYLHET", ("সমলট", "সিলেট"))}
NUMS = r"((?:\s+[০-৯0-9]+){6})\s*$"
FIELDS = ["report_date", "region", "admissions_24h", "admissions_ytd", "deaths_24h", "deaths_ytd",
          "discharged_ytd", "currently_admitted", "source_url", "sha256", "parse_status", "parse_note"]

def parse_text(txt):
    first = txt.split("\f")[0]  # division table is on page 1
    rows, total = {}, None
    for line in first.splitlines():
        m = re.match(r"^\s*([০-৯]+)\s+(.+?)" + NUMS, line)
        if m:
            k = int(m.group(1).translate(BN))
            if k in ORDER and k not in rows:
                rows[k] = (m.group(2), [int(x) for x in m.group(3).translate(BN).split()])
            continue
        m = re.match(r"^\s*(\D+?)" + NUMS, line)
        if m and total is None and 8 in rows:  # first unnumbered 6-number row after division 8 = national total
            total = [int(x) for x in m.group(2).translate(BN).split()]
    d = re.search(r"তারিখ\s*([0-9০-৯]{1,2})[-/.]([0-9০-৯]{1,2})[-/.]([0-9০-৯]{2,4})", first)
    pdf_date = None
    if d:
        a, b, c = (x.translate(BN) for x in d.groups()); c = c if len(c) == 4 else "20" + c
        pdf_date = f"{c}-{int(b):02d}-{int(a):02d}"
    return rows, total, pdf_date

def parse_english(r):
    import parse_pdf_english as pe
    date, res, nat, notes = pe.parse_pdf(str(ROOT / r["local_path"]))
    notes = ["layout=english_charts"] + notes
    rd = r["report_date"]
    if date and date != rd:
        notes.append(f"list_title_date={rd}; report_date taken from the PDF itself"); r = {**r, "report_date": date}
    bad = any("FAIL" in n or "axis_incomplete" in n for n in notes)
    status = "partial" if bad else ("ok" if res else "failed")
    rows = []
    for code in sorted(res):
        rows.append({"report_date": r["report_date"], "region": code, **{k: res[code].get(k, "") for k in
                     ("admissions_24h", "admissions_ytd", "deaths_24h", "deaths_ytd")}, "discharged_ytd": "",
                     "currently_admitted": "", "source_url": r["url"], "sha256": r["sha256"], "parse_status": status,
                     "parse_note": "; ".join(notes)})
    rows.append({"report_date": r["report_date"], "region": "NATIONAL", **{k: nat.get(k, "") for k in
                 ("admissions_24h", "admissions_ytd", "deaths_24h", "deaths_ytd")}, "discharged_ytd": "",
                 "currently_admitted": "", "source_url": r["url"], "sha256": r["sha256"], "parse_status": status,
                 "parse_note": "; ".join(notes)})
    return rows

def resolve_date_collisions(out):
    """If the PDF's printed date clashes with another report, decide by the year-to-date sequence:
    a later report has a larger national admissions_ytd. The report that does not fit goes back
    to the date given in the DGHS list title, and the note says why."""
    from collections import defaultdict
    nat = {x["source_url"]: x for x in out if x["region"] == "NATIONAL"}
    by_date = defaultdict(list)
    for u, x in nat.items(): by_date[x["report_date"]].append(u)
    for d, urls in by_date.items():
        if len(urls) < 2: continue
        for u in urls:
            m = re.search(r"list_title_date=(\d{4}-\d{2}-\d{2})", nat[u]["parse_note"])
            if not m: continue
            list_date = m.group(1)
            others = [nat[o] for o in urls if o != u]
            ytd = nat[u]["admissions_ytd"]
            fits_list = all(ytd != "" and o["admissions_ytd"] != "" and
                            ((list_date > d and ytd > o["admissions_ytd"]) or (list_date < d and ytd < o["admissions_ytd"])) for o in others)
            if fits_list:
                for x in out:
                    if x["source_url"] == u:
                        x["report_date"] = list_date
                        x["parse_note"] = x["parse_note"].replace("report_date taken from the PDF itself",
                            f"PDF prints {d} but year-to-date sequence shows it is the {list_date} report (DGHS date typo); list date used")

def main():
    man = [r for r in csv.DictReader((ROOT / "output" / "download_manifest.csv").open())
           if r["source_type"] == "dghs_official_misc" and r["local_path"]]
    out = []
    for r in man:
        txt = subprocess.run(["pdftotext", "-layout", str(ROOT / r["local_path"]), "-"], capture_output=True, text=True).stdout
        if "Daily Dengue Press Release" in txt:
            out.extend(parse_english(r)); continue
        rows, total, pdf_date = parse_text(txt)
        date = r["report_date"]; notes = []
        if pdf_date and pdf_date != date:
            notes.append(f"list_title_date={date}; report_date taken from the PDF itself"); date = pdf_date
        names_ok = all(k in rows and any(kw in rows[k][0] for kw in ORDER[k][1]) for k in ORDER)
        if not names_ok: notes.append("name_check=FAIL:" + ",".join(str(k) for k in ORDER if not (k in rows and any(kw in rows[k][0] for kw in ORDER[k][1]))))
        sums = None
        if total and len(rows) == 8:
            sums = [sum(rows[k][1][i] for k in ORDER) for i in range(6)]
            notes.append("sum_check=" + ("pass" if sums == total else f"FAIL({sums}!={total})"))
        else:
            notes.append("sum_check=not_possible")
        status = "ok" if (names_ok and total is not None and sums == total) else ("partial" if rows else "failed")
        def emit(region, v, extra=""):
            out.append({"report_date": date, "region": region, "admissions_24h": v[0], "deaths_24h": v[1],
                        "admissions_ytd": v[2], "deaths_ytd": v[3], "discharged_ytd": v[4], "currently_admitted": v[5],
                        "source_url": r["url"], "sha256": r["sha256"], "parse_status": status,
                        "parse_note": "; ".join(notes + ([extra] if extra else []))})
        for k in ORDER:
            if k in rows: emit(ORDER[k][0], rows[k][1])
        if total: emit("NATIONAL", total)
        if not rows and not total:
            out.append({**{f: "" for f in FIELDS}, "report_date": date, "source_url": r["url"], "sha256": r["sha256"],
                        "parse_status": "failed", "parse_note": "no table found"})
    resolve_date_collisions(out)
    out.sort(key=lambda x: (x["report_date"], x["region"]))
    with (ROOT / "output" / "dghs_daily_parsed.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS); w.writeheader(); w.writerows(out)
    from collections import Counter
    print(len(man), "files;", Counter((x["parse_status"], "english" if "english" in x["parse_note"] else "bangla")
                                      for x in out if x["region"] in ("NATIONAL", "")))

if __name__ == "__main__":
    main()
