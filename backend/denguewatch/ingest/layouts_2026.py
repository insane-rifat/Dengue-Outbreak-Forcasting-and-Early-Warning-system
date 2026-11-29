"""Parsers for the two DGHS press-release layouts seen in 2026.

Adapted from the data-audit scripts (data_audit/scripts/parse_pdf_misc.py and
parse_pdf_english.py on the audit branch), rewritten to use only pdfplumber so
they run on Windows without extra tools. Tested on real sample PDFs in
backend/tests/fixtures/dghs/.

Bangla table (26 Oct 2026 onward)
  The text uses a legacy Bangla font, so names come out garbled, but the digits are
  clean Bangla numerals and the 8 rows always come in the same order with serials ১ to ৮.
  Each row has 6 numbers: admissions_24h, deaths_24h, admissions_ytd, deaths_ytd,
  discharged_ytd, currently_admitted. The row after serial ৮ is the national total.
  Dhaka division here INCLUDES the city corporations -> region DHAKA_DIV_TOTAL.

English charts (4 Sep to 25 Oct 2026)
  A dashboard export. Region numbers are value labels above bars. The font prints
  every character three times, so we call page.dedupe_chars() first. Labels are
  matched to the nearest region name on the x-axis. A region with no bar is not on
  the axis: its value stays EMPTY (never 0). National values come from the
  "Grand Total" rows of the age tables.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

from .dghs_parser import ParsedReport

BN = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

# ---------------- Bangla table ----------------
# serial -> (region code, keywords that appear in the garbled or correct division name)
BANGLA_ORDER = {
    1: ("DHAKA_DIV_TOTAL", ("ঢোকো", "ঢাকা")),
    2: ("MYMENSINGH", ("মন", "নরসিংহ", "সিংহ")),
    3: ("CHATTOGRAM", ("চট্টগ্র",)),
    4: ("KHULNA", ("লনো", "খুলনা", "লনা")),
    5: ("RAJSHAHI", ("জশোহী", "জশাহী")),
    6: ("RANGPUR", ("িংপয", "িংপু", "রংপু")),
    7: ("BARISHAL", ("শোল", "শাল")),
    8: ("SYLHET", ("সমলট", "সিলেট")),
}
BANGLA_COLS = ["admissions_24h", "deaths_24h", "admissions_ytd", "deaths_ytd", "discharged_ytd", "currently_admitted"]
_SIX_NUMS = r"((?:\s+[০-৯0-9]+){6})\s*$"
_ROW = re.compile(r"^\s*([০-৯]+)\s+(.+?)" + _SIX_NUMS)
_TOTAL = re.compile(r"^\s*(\D+?)" + _SIX_NUMS)
_BN_DATE = re.compile(r"তারিখ\s*([0-9০-৯]{1,2})[-/.]([0-9০-৯]{1,2})[-/.]([0-9০-৯]{2,4})")


def looks_like_bangla_table(text: str) -> bool:
    return sum(1 for line in text.splitlines() if _ROW.match(line)) >= 6


def _bangla_date(text: str) -> date | None:
    m = _BN_DATE.search(text)
    if not m:
        return None
    d, mth, y = (x.translate(BN) for x in m.groups())
    y = y if len(y) == 4 else "20" + y
    try:
        return date(int(y), int(mth), int(d))
    except ValueError:
        return None


def parse_bangla_table(text: str, report_date: date | None = None) -> ParsedReport:
    first_page = text.split("\f")[0]
    rows: dict[int, tuple[str, list[int]]] = {}
    total = None
    for line in first_page.splitlines():
        m = _ROW.match(line)
        if m:
            k = int(m.group(1).translate(BN))
            if k in BANGLA_ORDER and k not in rows:
                rows[k] = (m.group(2), [int(x) for x in m.group(3).translate(BN).split()])
            continue
        m = _TOTAL.match(line)
        if m and total is None and 8 in rows:
            total = [int(x) for x in m.group(2).translate(BN).split()]
    pdf_date = _bangla_date(first_page)
    rep = ParsedReport(report_date=pdf_date or report_date, layout="bangla_table_2026")
    if pdf_date and report_date and pdf_date != report_date:
        rep.warnings.append(f"date in PDF {pdf_date} differs from listed date {report_date}; using the PDF date")
    for k, (code, keywords) in BANGLA_ORDER.items():
        if k not in rows:
            rep.warnings.append(f"row {k} ({code}) not found")
            continue
        name, nums = rows[k]
        if not any(kw in name for kw in keywords):
            rep.warnings.append(f"row {k}: name does not look like {code}; check the PDF")
        rep.values[code] = dict(zip(BANGLA_COLS, nums))
        rep.raw_lines[code] = f"{k} {name} {' '.join(map(str, nums))}"
    if total:
        rep.values["NATIONAL"] = dict(zip(BANGLA_COLS, total))
    else:
        rep.warnings.append("national total row not found")
    return rep


# ---------------- English charts ----------------
EN_REGIONS = [("Barishal", "BARISHAL"), ("Chattogram", "CHATTOGRAM"), ("Dhaka", "DHAKA_DIV"), ("DNCC", "DNCC"),
              ("DSCC", "DSCC"), ("Khulna", "KHULNA"), ("Mymensingh", "MYMENSINGH"), ("Rajshahi", "RAJSHAHI"),
              ("Rangpur", "RANGPUR"), ("Sylhet", "SYLHET")]
_NUM = re.compile(r"^\d{1,3}(,\d{3})*$|^\d+$")
_EN_DATE = re.compile(r"(\d{1,2})-([A-Za-z]{3})-(\d{4})")


def _lines(words, tol=3):
    rows = []
    for w in sorted(words, key=lambda w: w["top"]):
        if rows and abs(rows[-1][0]["top"] - w["top"]) <= tol:
            rows[-1].append(w)
        else:
            rows.append([w])
    return rows


def _chart_values(words, axis_row, title_top):
    centres = {}
    for name, code in EN_REGIONS:
        hit = [w for w in axis_row if w["text"].startswith(name)]
        if hit:
            centres[code] = (hit[0]["x0"] + hit[0]["x1"]) / 2
    if len(centres) < 5:
        return None
    xmin, xmax = min(centres.values()) - 45, max(centres.values()) + 45
    axis_top = min(w["top"] for w in axis_row)
    left = min(centres.values())
    labels = [w for w in words
              if title_top < w["top"] < axis_top - 2 and _NUM.match(w["text"])
              and xmin < (w["x0"] + w["x1"]) / 2 < xmax and (w["x0"] + w["x1"]) / 2 > left - 35]
    out = {}
    for w in labels:
        xc = (w["x0"] + w["x1"]) / 2
        code = min(centres, key=lambda k: abs(centres[k] - xc))
        if abs(centres[code] - xc) < 32 and code not in out:
            out[code] = int(w["text"].replace(",", ""))
    return out


FIELD_BY_TITLE = [("cases of last 24", "admissions_24h"), ("deaths of last 24", "deaths_24h"),
                  ("cases from 1 January", "admissions_ytd"), ("deaths from 1 January", "deaths_ytd")]


def parse_english_charts(pdf_path: Path | str, report_date: date | None = None) -> ParsedReport:
    import pdfplumber

    values: dict[str, dict[str, int | None]] = {}
    warnings: list[str] = []
    grand_totals: set[int] = set()
    pdf_date = None
    with pdfplumber.open(str(pdf_path)) as pdf:
        pages = [p.dedupe_chars() for p in pdf.pages]
        for p in pages:
            for line in (p.extract_text() or "").splitlines():
                for seg in line.split("Grand Total")[1:]:
                    nums = re.findall(r"\d[\d,]*", seg)
                    if len(nums) >= 3:  # Male, Female, Total
                        grand_totals.add(int(nums[2].replace(",", "")))
        for p in pages[:4]:
            words = p.extract_words(keep_blank_chars=False)
            text = " ".join(w["text"] for w in words)
            if pdf_date is None:
                m = _EN_DATE.search(text)
                if m:
                    pdf_date = datetime.strptime(m.group(0), "%d-%b-%Y").date()
            rows = _lines(words)
            for i, row in enumerate(rows):
                if not any(w["text"] == "Barishal" for w in row):
                    continue
                title = None
                for prev in reversed(rows[:i]):
                    s = " ".join(w["text"] for w in prev)
                    if "corporation" in s and ("cases" in s or "deaths" in s):
                        title = (s, prev[0]["top"])
                        break
                if not title:
                    continue
                field = next((f for key, f in FIELD_BY_TITLE if key in title[0]), None)
                if field is None or field == "deaths_24h":  # the 24h deaths chart has no usable axis labels
                    continue
                found = _chart_values(words, row, title[1])
                if found is None:
                    warnings.append(f"{field}: chart axis incomplete")
                    continue
                for code, v in found.items():
                    values.setdefault(code, {})[field] = v

    rep = ParsedReport(report_date=pdf_date or report_date, layout="english_charts_2026")
    if pdf_date and report_date and pdf_date != report_date:
        warnings.append(f"date in PDF {pdf_date} differs from listed date {report_date}; using the PDF date")
    codes = [c for _, c in EN_REGIONS]
    national: dict[str, int | None] = {}
    for field in ("admissions_24h", "admissions_ytd", "deaths_ytd"):
        present = [values.get(c, {}).get(field) for c in codes]
        if all(v is None for v in present):
            continue
        s = sum(v for v in present if v is not None)
        missing = [c for c, v in zip(codes, present) if v is None]
        if s in grand_totals:
            # The national total is a printed "Grand Total", confirmed by the region sum.
            national[field] = s
            if missing:
                warnings.append(f"{field}: no bar for {', '.join(missing)} (left empty, not zero)")
        else:
            warnings.append(f"{field}: regions sum to {s}, not one of the printed totals {sorted(grand_totals)}")
    for code in codes:
        if code in values:
            rep.values[code] = {f: values[code].get(f) for f in ("admissions_24h", "admissions_ytd", "deaths_ytd")}
        else:
            rep.values[code] = {"admissions_24h": None, "admissions_ytd": None, "deaths_ytd": None}
    if national:
        rep.values["NATIONAL"] = {f: national.get(f) for f in ("admissions_24h", "admissions_ytd", "deaths_ytd")}
    else:
        warnings.append("no national total confirmed")
    rep.warnings = warnings
    return rep
