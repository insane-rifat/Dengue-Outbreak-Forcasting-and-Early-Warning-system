"""Extract national daily DGHS figures from saved news articles (currently UNB).

Output: output/news_national_daily.csv in the agreed schema (region = NATIONAL):
report_date, region, admissions_24h, admissions_ytd, deaths_24h, deaths_ytd, source_url, sha256,
parse_status, parse_note. A value not found in the text stays empty (never 0).
report_date = the article's publish date in Bangladesh time; DGHS bulletins cover the 24 hours to
8 AM that day. Number words (one..twenty) are converted. Checks: ytd difference vs 24h count.
Run: python data_audit/scripts/parse_news.py
"""
import csv, html, re, datetime as dt
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
         "fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
for tw, tv in TENS.items():
    WORDS[tw] = tv
    for uw, uv in list(WORDS.items()):
        if 1 <= uv <= 9 and uw not in ("a", "an"): WORDS[f"{tw}-{uw}"] = tv + uv
WORDS.update({"no": 0, "a": 1, "an": 1})
NUM = r"\b(\d[\d,]*|" + "|".join(sorted(WORDS, key=len, reverse=True)) + r")\b"

def num(s):
    s = s.lower().replace(",", "")
    return int(s) if s.isdigit() else WORDS.get(s)

def text_of(path):
    t = Path(path).read_text(errors="replace")
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", t, flags=re.S)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t)); t = re.sub(r"\s+", " ", t)
    return re.sub(r"(\d),\s+(\d{3})\b", r"\1,\2", t)  # "1, 246" -> "1,246"

def parse(t):
    out, notes = {}, []
    m = re.search(r"Publish- (\w+ \d{1,2}, \d{4})", t)
    if m: out["report_date"] = dt.datetime.strptime(m.group(1), "%B %d, %Y").date().isoformat()
    i, j = t.find("Publish-"), t.find("Subscribe UNB")
    body = t[i:j if j > i else i + 4000]
    pats = {
        "admissions_24h": [NUM + r" (?:new |more )?(?:dengue )?(?:patients|people|cases|persons)? ?(?:were |have been )?(?:hospitali[sz]ed|admitted)",
                           r"recorded " + NUM + r" (?:new )?dengue (?:cases|patients)",
                           NUM + r" new (?:dengue )?(?:cases|patients|infections)",
                           r"(?:hospitali[sz]ed|admitted)[^.]{0,40}? " + NUM + r" (?:new )?(?:dengue )?(?:patients|cases)"],
        "deaths_24h": [NUM + r" (?:more )?(?:people|persons|patients|person)? ?(?:have )?died", r"claims? " + NUM + r" (?:more )?li",
                       NUM + r" (?:more )?(?:dengue )?deaths? (?:were |was )?(?:reported|recorded)",
                       r"(?:no|zero) (?:new )?(?:dengue )?deaths?"],
        "deaths_ytd": [r"death toll[^.]{0,40}?(?:to|at|reached|stands at|crossed) " + NUM,
                       r"fatalities[^.]{0,70}? to " + NUM + r" this year"],
        "admissions_ytd": [r"total of " + NUM + r" (?:dengue )?(?:patients|cases|people)[^.]{0,40}?(?:admitted|hospitali)",
                           r"total (?:number of )?(?:infections|cases|hospitali[sz]ations|patients)[^.]{0,30}? to " + NUM,
                           r"So far,? (?:the )?DGHS has recorded " + NUM + r" dengue cases"],
    }
    cut = min([x for x in (body.find("Since January"), body.find("total of"), body.find("total number")) if x > 0] or [len(body)])
    head = body[:cut]  # 24-hour figures are stated before the year-to-date sentence
    for k, ps in pats.items():
        hits = []
        for p in ps:
            src = head if k.endswith("_24h") else body
            src = re.sub(r"Of the new patients,[^.]*\.", " ", src) if k == "admissions_24h" else src
            m = re.search(p, src, re.I)
            if m:
                v = 0 if m.lastindex is None else num(m.group(1))
                if v is not None: hits.append((m.start(), v))
        if hits: out[k] = min(hits)[1]  # the earliest statement in the article wins
    m = re.search(r"Of the new patients,? " + NUM + r" (?:were |was )?admitted to hospitals in Dhaka", body, re.I)
    if m: out["dhaka_24h"] = num(m.group(1))
    if out.get("admissions_24h", 0) > 10000:
        notes.append("admissions_24h_implausible"); out.pop("admissions_24h")
    out["notes"] = notes
    return out

def main():
    rows = []
    for r in csv.DictReader((ROOT / "output" / "news_manifest.csv").open()):
        if r["http_status"] != "200": continue
        d = parse(text_of(ROOT / r["local_path"]))
        miss = [k for k in ("admissions_24h", "deaths_24h", "admissions_ytd", "deaths_ytd") if k not in d]
        rows.append({"report_date": d.get("report_date", ""), "region": "NATIONAL",
                     **{k: d.get(k, "") for k in ("admissions_24h", "admissions_ytd", "deaths_24h", "deaths_ytd")},
                     "source_url": r["url"], "sha256": r["sha256"],
                     "parse_status": "ok" if not miss else ("partial" if len(miss) < 4 else "no_figures"),
                     "parse_note": f"outlet={r['outlet']}" + "".join("; " + n for n in d["notes"]) + (f"; missing={','.join(miss)}" if miss else "")})
        if "dhaka_24h" in d:  # older bulletins split new admissions into Dhaka city hospitals vs outside
            rows.append({"report_date": d.get("report_date", ""), "region": "DHAKA_ALL", "admissions_24h": d["dhaka_24h"],
                         "admissions_ytd": "", "deaths_24h": "", "deaths_ytd": "", "source_url": r["url"], "sha256": r["sha256"],
                         "parse_status": "ok", "parse_note": f"outlet={r['outlet']}; 'admitted to hospitals in Dhaka'"})
            if d.get("admissions_24h") not in (None, ""):
                rows.append({**rows[-1], "region": "OUTSIDE_DHAKA", "admissions_24h": d["admissions_24h"] - d["dhaka_24h"],
                             "parse_note": f"outlet={r['outlet']}; derived = national minus Dhaka"})
    rows.sort(key=lambda x: (x["report_date"], x["source_url"]))
    # consistency: admissions_ytd(t) - admissions_ytd(prev day) should equal admissions_24h(t)
    byd = {}
    for x in rows:
        if x["region"] == "NATIONAL" and x["parse_status"] != "no_figures": byd.setdefault(x["report_date"], x)
    days = sorted(byd)
    for a, b in zip(days, days[1:]):
        x, y = byd[a], byd[b]
        if (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days == 1 and a[:4] == b[:4] \
           and x["admissions_ytd"] != "" and y["admissions_ytd"] != "" and y["admissions_24h"] != "":
            diff = y["admissions_ytd"] - x["admissions_ytd"]
            y["parse_note"] += "; ytd_check=" + ("pass" if diff == y["admissions_24h"] else f"FAIL(diff={diff})")
    with (ROOT / "output" / "news_national_daily.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["report_date", "region", "admissions_24h", "admissions_ytd", "deaths_24h",
                                          "deaths_ytd", "source_url", "sha256", "parse_status", "parse_note"])
        w.writeheader(); w.writerows(rows)
    from collections import Counter
    print(len(rows), "rows;", Counter((x["region"], x["parse_status"]) for x in rows))

if __name__ == "__main__":
    main()
