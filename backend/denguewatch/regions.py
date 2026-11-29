"""The ten DGHS reporting regions and the names DGHS uses for them.

"Dhaka Division (Out of CC)" excludes the two Dhaka city corporations, so the
three Dhaka regions never overlap. Weather points are approximate centres; both
Dhaka city corporations share Dhaka-city weather (documented limitation).
"""
from __future__ import annotations

import re

# code: (English name, Bangla name, latitude, longitude)
REGIONS: dict[str, tuple[str, str, float, float]] = {
    "DNCC": ("Dhaka North City Corporation", "ঢাকা উত্তর সিটি কর্পোরেশন", 23.80, 90.41),
    "DSCC": ("Dhaka South City Corporation", "ঢাকা দক্ষিণ সিটি কর্পোরেশন", 23.72, 90.41),
    "DHAKA_DIV": ("Dhaka Division (outside city corporations)", "ঢাকা বিভাগ (সিটি কর্পোরেশনের বাইরে)", 23.95, 90.10),
    "MYMENSINGH": ("Mymensingh Division", "ময়মনসিংহ বিভাগ", 24.75, 90.40),
    "CHATTOGRAM": ("Chattogram Division", "চট্টগ্রাম বিভাগ", 22.36, 91.78),
    "KHULNA": ("Khulna Division", "খুলনা বিভাগ", 22.85, 89.54),
    "RAJSHAHI": ("Rajshahi Division", "রাজশাহী বিভাগ", 24.37, 88.60),
    "RANGPUR": ("Rangpur Division", "রংপুর বিভাগ", 25.74, 89.25),
    "BARISHAL": ("Barishal Division", "বরিশাল বিভাগ", 22.70, 90.37),
    "SYLHET": ("Sylhet Division", "সিলেট বিভাগ", 24.89, 91.87),
}

REGION_CODES = list(REGIONS)
NATIONAL = "NATIONAL"
# Older reports (around 2019-2021) may split only Dhaka city vs the rest of the country.
# These are stored as their own series, used for EDA and never mixed into the ten-region model.
LEGACY_SERIES = {"DHAKA_ALL": "Dhaka (all, older reports)", "OUTSIDE_DHAKA": "Outside Dhaka (older reports)"}
ALL_SERIES = REGION_CODES + [NATIONAL] + list(LEGACY_SERIES)

# Patterns matched against a lower-cased, whitespace-normalised line start.
# Order matters: city corporations before the plain "dhaka" division.
_ALIASES: list[tuple[str, str]] = [
    ("DNCC", r"(dncc|dhaka north( city corporation)?)"),
    ("DSCC", r"(dscc|dhaka south( city corporation)?)"),
    ("DHAKA_DIV", r"dhaka( division)?\s*\(?\s*out\s*(side)?\s*(of)?\s*(the)?\s*(cc|city corporations?)\s*\)?"),
    ("MYMENSINGH", r"mymensingh"),
    ("CHATTOGRAM", r"(chattogram|chittagong|ctg)"),
    ("KHULNA", r"khulna"),
    ("RAJSHAHI", r"rajshahi"),
    ("RANGPUR", r"rangpur"),
    ("BARISHAL", r"(barishal|barisal)"),
    ("SYLHET", r"sylhet"),
    (NATIONAL, r"(total|grand total|bangladesh|all over (the )?country|country total)"),
]
_COMPILED = [(code, re.compile(r"^\s*" + pat + r"\b")) for code, pat in _ALIASES]


def match_region(text: str) -> tuple[str, int] | None:
    """Return (region code, end index of the name) if text starts with a known region name."""
    lowered = re.sub(r"\s+", " ", text.lower())
    for code, rx in _COMPILED:
        m = rx.match(lowered)
        if m:
            return code, m.end()
    return None
