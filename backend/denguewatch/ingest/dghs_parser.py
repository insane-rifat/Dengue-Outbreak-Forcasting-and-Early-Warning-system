"""Read region numbers out of a DGHS dengue press-release PDF.

Three layouts are known (see parse_pdf, which picks one automatically):
- "bangla_table_2026"  (26 Oct 2026 onward): a table of 8 divisions with 6 numbers per row,
  Dhaka division INCLUDES the two city corporations (code DHAKA_DIV_TOTAL). Tested on real PDFs.
- "english_charts_2026" (4 Sep to 25 Oct 2026): a dashboard export where region numbers are
  bar-chart labels for all 10 regions. Tested on real PDFs. See layouts_2026.py.
- "generic_text": the older guess for text tables (2019-2025 reports), not yet tested on real files.

Nothing the parser reads is trusted directly: every report goes through validation
(regions must add up to the report's own national total). A report that fails goes
to the review queue, never into the forecasting data.

Generic layout, how it works:
1. pdfplumber pulls the text layer out of every page (the English labels and
   numbers are clean; the Bangla layer is garbled, so we ignore it).
2. Each line that starts with a known region name (see regions.py) is split
   into its numbers.
3. The numbers are mapped to metrics by a column layout. The default layout
   guesses "24-hour admissions, then year-to-date admissions". Other layouts
   can be added once real files show different column orders.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from ..regions import NATIONAL, REGION_CODES, match_region

PARSER_VERSION = "0.2"

# Column layouts to try, in order. Each maps the n-th number on a region line to a metric.
LAYOUTS: dict[str, list[str]] = {
    "adm24_admytd_death24_deathytd": ["admissions_24h", "admissions_ytd", "deaths_24h", "deaths_ytd"],
    "adm24_admytd": ["admissions_24h", "admissions_ytd"],
}

_NUMBER = re.compile(r"(?<![\d.])\d{1,3}(?:,\d{3})+(?![\d])|(?<![\d.,])\d+(?![\d.])")
_DASH_AS_ZERO = re.compile(r"^\s*[-–—]\s*$")


@dataclass
class ParsedReport:
    report_date: date | None
    layout: str | None
    values: dict[str, dict[str, int | None]] = field(default_factory=dict)  # region -> metric -> value
    raw_lines: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def _numbers(text: str) -> list[int]:
    return [int(n.replace(",", "")) for n in _NUMBER.findall(text)]


def parse_text(text: str, report_date: date | None = None) -> ParsedReport:
    """Parse the plain text of a report. Pure function, used directly by tests."""
    lines: dict[str, list[int]] = {}
    raw: dict[str, str] = {}
    for line in text.splitlines():
        hit = match_region(line)
        if not hit:
            continue
        code, end = hit
        normalised = re.sub(r"\s+", " ", line.lower())
        nums = _numbers(normalised[end:])
        if not nums:
            continue
        # Keep the first line seen for each region (the summary table comes first in the report).
        if code not in lines:
            lines[code] = nums
            raw[code] = line.strip()

    report = ParsedReport(report_date=report_date, layout=None, raw_lines=raw)
    if not lines:
        report.warnings.append("no region lines found")
        return report

    # Choose the longest layout every region line can fill.
    widths = [len(v) for v in lines.values()]
    chosen = None
    for name, cols in LAYOUTS.items():
        if min(widths) >= len(cols):
            chosen = name
            break
    if chosen is None:
        report.warnings.append(f"region lines too short for any known layout (widths {sorted(set(widths))})")
        chosen = "adm24_admytd" if min(widths) >= 2 else None
        if chosen is None:
            return report
    report.layout = chosen
    cols = LAYOUTS[chosen]
    for code, nums in lines.items():
        report.values[code] = {metric: (nums[i] if i < len(nums) else None) for i, metric in enumerate(cols)}
        if len(nums) > len(cols) + 2:
            report.warnings.append(f"{code}: {len(nums)} numbers on line, layout uses {len(cols)}")

    missing = [c for c in REGION_CODES if c not in report.values]
    if missing:
        report.warnings.append("regions not found: " + ", ".join(missing))
    if NATIONAL not in report.values:
        report.warnings.append("national total line not found")
    return report


def extract_text(pdf_path: Path | str) -> str:
    import pdfplumber

    parts = []
    with pdfplumber.open(str(pdf_path)) as pdf:
        for page in pdf.pages:
            parts.append(page.extract_text() or "")
    return "\n".join(parts)


def parse_pdf(pdf_path: Path | str, report_date: date | None = None) -> ParsedReport:
    """Detect the layout and parse. The date printed in the PDF wins over the list/URL date."""
    from . import layouts_2026

    text = extract_text(pdf_path)
    if not text.strip():
        rep = ParsedReport(report_date=report_date, layout=None)
        rep.warnings.append("PDF has no text layer (scanned image?); needs manual entry or OCR")
        return rep
    if "Daily Dengue Press Release" in text:
        return layouts_2026.parse_english_charts(pdf_path, report_date)
    if "তারিখ" in text and layouts_2026.looks_like_bangla_table(text):
        return layouts_2026.parse_bangla_table(text, report_date)
    return parse_text(text, report_date)
