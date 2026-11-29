"""Data quality report: what we have, what is missing, what needs review."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import DailyAdmission, SourceDocument, WeatherDaily, WeeklyAdmission


def quality_report(session: Session) -> dict:
    docs = dict(session.execute(select(SourceDocument.parse_status, func.count()).group_by(SourceDocument.parse_status)).all())
    daily = session.execute(
        select(DailyAdmission.region, func.min(DailyAdmission.report_date), func.max(DailyAdmission.report_date),
               func.count()).where(DailyAdmission.is_current.is_(True), DailyAdmission.status == "observed")
        .group_by(DailyAdmission.region)).all()
    missing = session.scalar(select(func.count()).where(DailyAdmission.is_current.is_(True), DailyAdmission.status == "missing"))
    revised = session.scalar(select(func.count()).where(DailyAdmission.is_current.is_(False), DailyAdmission.status == "observed"))
    weeks = session.execute(select(WeeklyAdmission.region, func.count()).group_by(WeeklyAdmission.region)).all()
    weekly = {}
    for region, total in weeks:
        complete = session.scalar(select(func.count()).where(WeeklyAdmission.region == region, WeeklyAdmission.complete.is_(True)))
        weekly[region] = {"weeks": total, "complete": complete, "incomplete": total - complete}
    review = session.execute(select(SourceDocument.id, SourceDocument.report_date, SourceDocument.parse_status,
                                    SourceDocument.parse_message).where(SourceDocument.parse_status.in_(["review", "failed"]))
                             .order_by(SourceDocument.report_date).limit(200)).all()
    weather = session.execute(select(WeatherDaily.region, func.min(WeatherDaily.day), func.max(WeatherDaily.day), func.count())
                              .group_by(WeatherDaily.region)).all()
    return {
        "documents_by_status": docs,
        "daily_observed": [{"region": r, "first": a, "last": b, "days": n} for r, a, b, n in daily],
        "daily_missing_rows": missing,
        "revised_values_kept": revised,
        "weekly": weekly,
        "review_queue": [{"document_id": i, "report_date": d, "status": s, "reason": m} for i, d, s, m in review],
        "weather": [{"region": r, "first": a, "last": b, "days": n} for r, a, b, n in weather],
    }
