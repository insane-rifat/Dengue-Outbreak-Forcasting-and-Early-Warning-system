"""Risk levels (Low, Moderate, High), the two-update High rule, and advisory text.

Thresholds: per region, the 75th and 90th percentile of in-season weekly
admissions (June to November) in the training years. They are simple and
explainable, and listed on the Model Insights page. The held-out years are
not used to set them.

Two-update rule: a region is shown as High only if the forecast was High in
this update AND the previous update. A first High shows as Moderate with
the note "rising". This costs up to one week of lead time and avoids false alarms.

Wording rules: advisories never say why admissions change ("because of rain").
Forecasts are predictive associations, not causes. The system is decision
support, not an official warning.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..config import get_settings
from ..regions import series_name

LEVELS = ["Low", "Moderate", "High"]


@dataclass(frozen=True)
class Thresholds:
    moderate: float
    high: float
    n_weeks: int


def compute_thresholds(weekly: pd.DataFrame, exclude_years: list[int] | None = None) -> dict[str, Thresholds]:
    """weekly: region, week_start, admissions (complete weeks only)."""
    cfg = get_settings().section("risk")
    months = set(cfg.get("in_season_months", [6, 7, 8, 9, 10, 11]))
    exclude = set(exclude_years if exclude_years is not None else get_settings().section("models").get("holdout_years", []))
    out: dict[str, Thresholds] = {}
    w = weekly.dropna(subset=["admissions"]).copy()
    w["week_start"] = pd.to_datetime(w["week_start"])
    w = w[w["week_start"].dt.month.isin(months) & ~w["week_start"].dt.year.isin(exclude)]
    for region, g in w.groupby("region"):
        if len(g) < 8:
            continue
        mod = float(np.percentile(g["admissions"], cfg.get("moderate_percentile", 75)))
        high = float(np.percentile(g["admissions"], cfg.get("high_percentile", 90)))
        out[region] = Thresholds(moderate=mod, high=max(high, mod + 1), n_weeks=len(g))
    return out


def thresholds_with_fallback(session) -> tuple[dict[str, Thresholds], dict[str, str]]:
    """Official in-season history first. Where a series has too little official history (for
    example only 2026, which is the held-out test year), use the community data (2019-2024) and
    say so. Returns (thresholds, source per region)."""
    from ..data.aggregate import weekly_frame
    from ..data.community import community_frame

    weekly = weekly_frame(session, complete_only=True)
    official = compute_thresholds(weekly) if not weekly.empty else {}
    comm = community_frame(session)
    community = compute_thresholds(comm, exclude_years=[]) if not comm.empty else {}
    out, src = dict(official), {r: "official DGHS history" for r in official}
    for r, t in community.items():
        if r not in out:
            out[r], src[r] = t, "community data 2019-2024 (unverified secondary)"
    return out, src


def raw_level(value: float, t: Thresholds) -> str:
    if value >= t.high:
        return "High"
    if value >= t.moderate:
        return "Moderate"
    return "Low"


def apply_persistence(raw_levels: list[str], needed: int | None = None) -> list[str]:
    """Given raw levels in update order, return displayed levels under the N-update High rule."""
    needed = needed or int(get_settings().section("risk").get("high_persistence_updates", 2))
    shown = []
    for i, lvl in enumerate(raw_levels):
        if lvl == "High":
            window = raw_levels[max(0, i - needed + 1): i + 1]
            shown.append("High" if len(window) == needed and all(x == "High" for x in window) else "Moderate")
        else:
            shown.append(lvl)
    return shown


ADVICE_EN = {
    "Low": "Expected admissions are within the usual range for this region. Keep routine prevention: remove standing water around homes and workplaces each week.",
    "Moderate": "Expected admissions are above the usual range for this region. Hospitals may plan for more dengue patients. Communities should remove standing water and use mosquito protection.",
    "High": "Expected admissions are well above the usual range for this region for at least two updates in a row. Health facilities may prepare extra beds and staff. Follow official DGHS guidance.",
}
ADVICE_BN = {
    "Low": "এই অঞ্চলে প্রত্যাশিত ভর্তি স্বাভাবিক সীমার মধ্যে আছে। নিয়মিত প্রতিরোধ চালিয়ে যান: প্রতি সপ্তাহে বাড়ি ও কর্মস্থলের আশেপাশে জমে থাকা পানি সরিয়ে ফেলুন।",
    "Moderate": "এই অঞ্চলে প্রত্যাশিত ভর্তি স্বাভাবিকের চেয়ে বেশি। হাসপাতালগুলো বেশি ডেঙ্গু রোগীর জন্য পরিকল্পনা করতে পারে। জমে থাকা পানি সরিয়ে ফেলুন এবং মশা থেকে সুরক্ষা ব্যবহার করুন।",
    "High": "পরপর অন্তত দুটি হালনাগাদে এই অঞ্চলে প্রত্যাশিত ভর্তি স্বাভাবিকের চেয়ে অনেক বেশি। স্বাস্থ্যকেন্দ্রগুলো অতিরিক্ত শয্যা ও কর্মী প্রস্তুত রাখতে পারে। স্বাস্থ্য অধিদপ্তরের (DGHS) সরকারি নির্দেশনা অনুসরণ করুন।",
}
DISCLAIMER_EN = "This is a statistical estimate for decision support, not an official warning. Factors shown are associations, not causes."
DISCLAIMER_BN = "এটি সিদ্ধান্ত গ্রহণে সহায়তার জন্য একটি পরিসংখ্যানগত অনুমান, সরকারি সতর্কবার্তা নয়। দেখানো কারণগুলো সম্পর্ক নির্দেশ করে, কারণ নয়।"


def advisory(region: str, level: str, forecast_value: float, rising_note: bool = False) -> tuple[str, str]:
    name_en, name_bn = series_name(region)
    n = int(round(forecast_value))
    en = f"{name_en}: about {n} admissions expected. {ADVICE_EN[level]}"
    bn = f"{name_bn}: প্রায় {n} জন ভর্তির সম্ভাবনা। {ADVICE_BN[level]}"
    if rising_note:
        en += " The forecast reached the High range for the first time this update; it is shown as Moderate until confirmed next update."
        bn += " এই হালনাগাদে পূর্বাভাস প্রথমবার উচ্চ সীমায় পৌঁছেছে; পরের হালনাগাদে নিশ্চিত না হওয়া পর্যন্ত এটি মাঝারি হিসেবে দেখানো হচ্ছে।"
    return en, bn
