from datetime import date

from denguewatch.ingest.dghs_collect import discover_links, parse_report_date, store_document
from denguewatch.ingest.dghs_parser import parse_text
from denguewatch.regions import match_region

# A SYNTHETIC text block shaped like the description of a 2025 report. Not real data.
SAMPLE = """Dengue Press Release
Division 24 hours admission Total admission 24 hours death Total death
DNCC 120 5,210 1 20
DSCC 95 4,800 0 31
Dhaka Division (Out of CC) 210 9,100 1 12
Mymensingh Division 30 1,200 0 2
Chattogram Division 80 3,300 0 9
Khulna Division 40 1,500 0 4
Rajshahi Division 25 1,100 0 3
Rangpur Division 0 400 0 1
Barishal Division 60 2,900 1 8
Sylhet Division 5 300 0 0
Total 665 29,810 3 90
"""


def test_region_aliases():
    assert match_region("Dhaka Division (Out of CC) 210")[0] == "DHAKA_DIV"
    assert match_region("DNCC 12")[0] == "DNCC"
    assert match_region("Chittagong 5")[0] == "CHATTOGRAM"
    assert match_region("Barisal Division 5")[0] == "BARISHAL"
    assert match_region("Hospital X 5") is None


def test_parse_text_reads_all_regions():
    rep = parse_text(SAMPLE, date(2025, 11, 19))
    assert rep.layout == "adm24_admytd_death24_deathytd"
    assert rep.values["DNCC"]["admissions_ytd"] == 5210
    assert rep.values["RANGPUR"]["admissions_24h"] == 0  # a printed zero stays a zero
    assert rep.values["NATIONAL"]["admissions_24h"] == 665
    assert not [w for w in rep.warnings if "not found" in w]


def test_parse_text_missing_region_is_reported_not_zero():
    text = "\n".join(l for l in SAMPLE.splitlines() if not l.startswith("Rangpur"))
    rep = parse_text(text)
    assert "RANGPUR" not in rep.values
    assert any("RANGPUR" in w for w in rep.warnings)


def test_report_dates():
    assert parse_report_date("https://x/vpr/20251119_dengue_all.pdf") == date(2025, 11, 19)
    assert parse_report_date("https://x/notice/abc.pdf", "ডেঙ্গু প্রেস রিলিজ ০৩/০৯/২০২৬") == date(2026, 9, 3)


def test_discover_links():
    html = """<a href="https://dashboard.dghs.gov.bd/osource/images/docs/vpr/20260903_dengue_all.pdf">ডেঙ্গু প্রেস রিলিজ ০৩/০৯/২০২৬</a>
    <a href="/files/other.pdf">Annual report</a>
    <a href="https://dashboard.dghs.gov.bd/osource/images/docs/vpr/20260903_dengue_all.pdf">dup</a>"""
    links = discover_links(html, "https://dghs.gov.bd/page")
    assert len(links) == 1 and links[0].report_date == date(2026, 9, 3)


def test_store_document_is_idempotent(session):
    d1, c1 = store_document(session, b"%PDF-1.4 same bytes", "u1", date(2025, 1, 1))
    d2, c2 = store_document(session, b"%PDF-1.4 same bytes", "u2", date(2025, 1, 1))
    assert c1 and not c2 and d1.id == d2.id


def test_discover_paged_list_links():
    from denguewatch.ingest.dghs_collect import discover_links_paged_list
    html = ('<div><h4>ডেঙ্গু প্রেস রিলিজ (২৭/১১/২০২৬)</h4>'
            '<a href="https://objectstorage.example/o/office-dghs/2026/8/abc.pdf">ডাউনলোড</a></div>'
            '<div><h4>অন্য নোটিশ</h4><a href="https://objectstorage.example/o/x.pdf">x</a></div>')
    links = discover_links_paged_list(html)
    assert links[0].report_date == date(2026, 11, 27)
