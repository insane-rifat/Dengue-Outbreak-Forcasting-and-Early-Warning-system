"""Golden-file tests on REAL DGHS PDFs (see tests/fixtures/dghs/README.md)."""
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from denguewatch.data.validate import check_report
from denguewatch.ingest.dghs_parser import parse_pdf

FIX = Path(__file__).parent / "fixtures" / "dghs"
EXPECTED = pd.read_csv(FIX / "expected_from_audit.csv", dtype=str)
CASES = [("2026-09-04", "english_charts_2026"), ("2026-10-20", "english_charts_2026"),
         ("2026-10-26", "bangla_table_2026"), ("2026-11-27", "bangla_table_2026")]


def _int(x):
    return None if pd.isna(x) or x == "" else int(float(x))


@pytest.mark.parametrize("day,layout", CASES)
def test_real_pdf_matches_audit_values_and_passes_checks(day, layout):
    rep = parse_pdf(FIX / f"{day}.pdf", date.fromisoformat(day))
    assert rep.layout == layout
    assert rep.report_date == date.fromisoformat(day)
    exp = EXPECTED[EXPECTED.report_date == day]
    assert len(exp) > 0
    for _, row in exp.iterrows():
        got = rep.values.get(row.region, {})
        for metric in ("admissions_24h", "admissions_ytd", "deaths_ytd"):
            assert got.get(metric) == _int(row[metric]), (day, row.region, metric)
    assert check_report(rep.values).ok, check_report(rep.values).reasons


def test_bangla_layout_has_eight_divisions_and_no_city_corporations():
    rep = parse_pdf(FIX / "2026-11-27.pdf")
    assert "DHAKA_DIV_TOTAL" in rep.values and "DNCC" not in rep.values
    nat = rep.values["NATIONAL"]
    assert nat["admissions_ytd"] == sum(v["admissions_ytd"] for k, v in rep.values.items() if k != "NATIONAL")


def test_english_layout_missing_bar_stays_empty():
    rep = parse_pdf(FIX / "2026-09-04.pdf")
    # Rajshahi and Sylhet had no 24-hour bar on 4 Sep 2026: missing, never 0.
    assert rep.values["RAJSHAHI"]["admissions_24h"] is None
    assert rep.values["SYLHET"]["admissions_24h"] is None
    assert rep.values["RAJSHAHI"]["admissions_ytd"] == 2181
