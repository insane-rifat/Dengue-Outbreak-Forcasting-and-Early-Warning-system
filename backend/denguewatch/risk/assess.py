"""Daily job step: classify each region's newest forecast, apply the two-update rule, keep alert history."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..data.aggregate import weekly_frame
from ..db import Alert, Forecast, RiskAssessment
from .classify import advisory, apply_persistence, compute_thresholds, raw_level


def assess_risk(session: Session, horizon: int = 1) -> dict:
    """Risk is based on the 1-week-ahead forecast (the most reliable horizon)."""
    weekly = weekly_frame(session, complete_only=True)
    thresholds = compute_thresholds(weekly) if not weekly.empty else {}
    stats = {"assessed": 0, "no_threshold": [], "alerts_raised": 0, "alerts_closed": 0}
    needed = int(get_settings().section("risk").get("high_persistence_updates", 2))
    regions = session.scalars(select(Forecast.region).distinct()).all()
    for region in regions:
        t = thresholds.get(region)
        if t is None:
            stats["no_threshold"].append(region)
            continue
        fcs = session.scalars(select(Forecast).where(Forecast.region == region, Forecast.horizon == horizon)
                              .order_by(Forecast.issued_for_week)).all()
        raws = [raw_level(f.corrected_value if f.corrected_value is not None else f.original_value, t) for f in fcs]
        shown = apply_persistence(raws, needed)
        for f, r, s in zip(fcs, raws, shown):
            exists = session.scalar(select(RiskAssessment.id).where(RiskAssessment.region == region,
                                                                    RiskAssessment.issued_for_week == f.issued_for_week,
                                                                    RiskAssessment.target_week_start == f.target_week_start))
            if exists:
                continue
            value = f.corrected_value if f.corrected_value is not None else f.original_value
            en, bn = advisory(region, s, value, rising_note=(r == "High" and s != "High"))
            session.add(RiskAssessment(region=region, issued_for_week=f.issued_for_week, target_week_start=f.target_week_start,
                                       forecast_value=value, raw_level=r, level=s, moderate_threshold=t.moderate,
                                       high_threshold=t.high, advisory_en=en, advisory_bn=bn))
            stats["assessed"] += 1
        if fcs:
            latest, level = fcs[-1], shown[-1]
            active = session.scalar(select(Alert).where(Alert.region == region, Alert.active.is_(True)))
            if level == "High":
                if active is None:
                    session.add(Alert(region=region, level="High", first_raised=latest.issued_for_week,
                                      last_confirmed=latest.issued_for_week,
                                      reason=f"Forecast {latest.original_value:.0f} >= High threshold {t.high:.0f} for {needed} updates"))
                    stats["alerts_raised"] += 1
                else:
                    active.last_confirmed = latest.issued_for_week
            elif active is not None:
                active.active = False
                stats["alerts_closed"] += 1
    session.commit()
    return stats
