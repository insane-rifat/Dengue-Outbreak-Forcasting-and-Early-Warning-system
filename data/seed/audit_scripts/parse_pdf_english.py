"""Parse the English 'Daily Dengue Press Release' PDF layout (DGHS MIS, seen Sep-Oct 2026).

Regional numbers are printed as value labels above bars in charts. For each chart whose x-axis
shows the 10 region names (Barishal ... Sylhet), we take the numeric labels between the chart
title and the axis, and give each to the nearest region name by x-position.
Charts read: 'cases of last 24 hours' (admissions_24h), 'reported cases from 1 January'
(admissions_ytd), 'deaths from 1 January' (deaths_ytd). National values come from the headline
'Grand Total' rows of the age tables (the regional sum must equal one of them). A region with no label stays empty, except when the found labels already add up to the
national value; then the note says so, but the cell is still left empty (missing is never 0).
Library function parse_pdf(path) -> (date, {region: {field: value}}, national, notes).
"""
import re
import pdfplumber

REGIONS = [("Barishal", "BARISHAL"), ("Chattogram", "CHATTOGRAM"), ("Dhaka", "DHAKA_DIV"), ("DNCC", "DNCC"),
           ("DSCC", "DSCC"), ("Khulna", "KHULNA"), ("Mymensingh", "MYMENSINGH"), ("Rajshahi", "RAJSHAHI"),
           ("Rangpur", "RANGPUR"), ("Sylhet", "SYLHET")]
NUMRE = re.compile(r"^\d{1,3}(,\d{3})*$|^\d+$")

def lines_of(words, tol=3):
    rows = []
    for w in sorted(words, key=lambda w: w["top"]):
        if rows and abs(rows[-1][0]["top"] - w["top"]) <= tol: rows[-1].append(w)
        else: rows.append([w])
    return rows

def chart_values(words, axis_row, title_top):
    labels = {}
    for name, code in REGIONS:
        c = [w for w in axis_row if w["text"].startswith(name)]
        if c: labels[code] = (c[0]["x0"] + c[0]["x1"]) / 2
    if len(labels) < 5: return None
    xmin = min(labels.values()) - 45; xmax = max(labels.values()) + 45
    ax_top = min(w["top"] for w in axis_row)
    vals = [w for w in words if title_top < w["top"] < ax_top - 2 and NUMRE.match(w["text"])
            and xmin < (w["x0"] + w["x1"]) / 2 < xmax]
    # drop y-axis tick labels: they share one x column at the far left
    left = min(labels.values())
    vals = [w for w in vals if (w["x0"] + w["x1"]) / 2 > left - 35]
    out = {}
    for w in vals:
        xc = (w["x0"] + w["x1"]) / 2
        code = min(labels, key=lambda k: abs(labels[k] - xc))
        if abs(labels[code] - xc) < 32 and code not in out:
            out[code] = int(w["text"].replace(",", ""))
    return out

def num_after(words, title_words, below=60):
    """first big number printed just below a headline title"""
    for i in range(len(words)):
        seq = " ".join(w["text"] for w in words[i:i + len(title_words)])
        if seq == " ".join(title_words):
            t = words[i]
            cand = [w for w in words if t["top"] < w["top"] < t["top"] + below and NUMRE.match(w["text"])
                    and t["x0"] - 120 < w["x0"] < t["x0"] + 260]
            if cand: return int(sorted(cand, key=lambda w: w["top"])[0]["text"].replace(",", ""))
    return None

def parse_pdf(path):
    res, nat, notes, date = {}, {}, [], None
    with pdfplumber.open(path) as pdf:
        allw = [(i, p.dedupe_chars().extract_words(keep_blank_chars=False)) for i, p in enumerate(pdf.pages[:4])]
        gt = set()
        for p in pdf.pages:
            for line in (p.dedupe_chars().extract_text() or "").splitlines():
                for seg in line.split("Grand Total")[1:]:
                    nums = re.findall(r"\d[\d,]*", seg)
                    if len(nums) >= 3: gt.add(int(nums[2].replace(",", "")))  # Male, Female, Total
    for i, ws in allw:
        txt = " ".join(w["text"] for w in ws)
        if date is None:
            m = re.search(r"(\d{1,2})-([A-Za-z]{3})-(\d{4})", txt)
            if m:
                import datetime as dt
                date = dt.datetime.strptime(m.group(0), "%d-%b-%Y").date().isoformat()
        rows = lines_of(ws)
        for ri, row in enumerate(rows):
            if not any(w["text"] == "Barishal" for w in row): continue
            # nearest title line above that mentions corporation
            title = None
            for prev in reversed(rows[:ri]):
                s = " ".join(w["text"] for w in prev)
                if "corporation" in s and ("cases" in s or "deaths" in s): title = (s, prev[0]["top"]); break
            if not title: continue
            s = title[0]
            field = ("admissions_24h" if "cases of last 24" in s else "deaths_24h" if "deaths of last 24" in s
                     else "admissions_ytd" if "cases from 1 January" in s else "deaths_ytd" if "deaths from 1 January" in s else None)
            if not field: continue
            v = chart_values(ws, row, title[1])
            if v is None: notes.append(f"{field}:axis_incomplete"); continue
            absent = [c for _, c in REGIONS if not any(w["text"].startswith(n) for w in row for n2, c2 in REGIONS if c2 == c for n in [n2])]
            if absent: notes.append(f"{field}:not_on_axis={','.join(absent)}")
            for code, x in v.items(): res.setdefault(code, {})[field] = x
    codes = [c for _, c in REGIONS]
    for field in ("admissions_24h", "admissions_ytd", "deaths_ytd"):
        found = [res.get(c, {}).get(field) for c in codes]
        if all(x is None for x in found): continue
        s = sum(x for x in found if x is not None)
        if s in gt:
            nat[field] = s
            if True:
                miss = [c for c, x in zip(codes, found) if x is None]
                # regions missing from the chart are left EMPTY (never 0); the note says the
                # national total equals the sum of the others, i.e. DGHS counted nothing for them
                notes.append(f"{field}:sum_check=pass" + (f"(absent_left_empty:{','.join(miss)})" if miss else ""))
            else:
                pass
        else:
            notes.append(f"{field}:sum_check=FAIL(sum {s} not among printed Grand Totals {sorted(gt)})")
    return date, res, nat, notes
