"""Check extracted numbers and move the ones that pass into daily_admissions.

A report is accepted only if:
- all ten regions are present (or, for an older report, the legacy split is present),
- the regions add up to the report's own national total (24-hour and year-to-date, when given),
- year-to-date totals did not go down compared with the previous accepted report of the same year.

Anything else goes to the review queue (source_documents.parse_status = "review")
with the reason. Nothing is guessed and nothing missing becomes zero.

Revisions: if a date already has accepted values and a new document gives
different values, the old row is kept (is_current = False) and the new one is
stored as the next version.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import DailyAdmission, ExtractedRecord, SourceDocument
from ..regions import DIVISION_CODES, LEGACY_SERIES, NATIONAL, REGION_CODES

METRICS = ("admissions_24h", "admissions_ytd", "deaths_24h", "deaths_ytd")


@dataclass
class ValidationResult:
    ok: bool
    reasons: list[str]


def check_report(values: dict[str, dict[str, int | None]], previous_ytd: dict[str, int] | None = None) -> ValidationResult:
    reasons: list[str] = []
    if all(c in values for c in REGION_CODES):
        parts = REGION_CODES                      # ten-region layout
    elif all(c in values for c in DIVISION_CODES) and not any(c in values for c in ("DNCC", "DSCC", "DHAKA_DIV")):
        parts = DIVISION_CODES                    # eight-division layout (from 26 Oct 2026)
    elif all(c in values for c in LEGACY_SERIES) and not any(c in values for c in REGION_CODES):
        parts = list(LEGACY_SERIES)               # old Dhaka / outside Dhaka split
    else:
        missing = [c for c in REGION_CODES if c not in values]
        return ValidationResult(False, [f"incomplete region set, missing: {', '.join(missing)}"])

    national = values.get(NATIONAL)
    if national is None:
        reasons.append("no national total to check against")
    else:
        checked = 0
        for metric in ("admissions_24h", "admissions_ytd"):
            total = national.get(metric)
            region_vals = [values[c].get(metric) for c in parts]
            if total is None:
                continue
            present = [v for v in region_vals if v is not None]
            if not present:
                continue
            checked += 1
            # A region the report leaves out stays missing. The check still needs the
            # reported regions to add up exactly to the report's own total.
            s = sum(present)
            if s != total:
                reasons.append(f"{metric}: regions sum to {s} but report total is {total}")
        if checked == 0:
            reasons.append("national total has no admissions figure to check against")

    for code, metrics in values.items():
        for metric, v in metrics.items():
            if v is not None and v < 0:
                reasons.append(f"{code} {metric} is negative")
        if previous_ytd and metrics.get("admissions_ytd") is not None and code in previous_ytd:
            if metrics["admissions_ytd"] < previous_ytd[code]:
                reasons.append(f"{code}: year-to-date fell from {previous_ytd[code]} to {metrics['admissions_ytd']}")
    return ValidationResult(not reasons, reasons)


def _previous_ytd(session: Session, report_date: date) -> dict[str, int]:
    """Year-to-date values from the most recent earlier accepted report in the same year."""
    prev = session.scalar(
        select(DailyAdmission.report_date)
        .where(DailyAdmission.is_current.is_(True), DailyAdmission.status == "observed",
               DailyAdmission.report_date < report_date,
               DailyAdmission.report_date >= date(report_date.year, 1, 1))
        .order_by(DailyAdmission.report_date.desc()).limit(1)
    )
    if prev is None:
        return {}
    rows = session.scalars(select(DailyAdmission).where(DailyAdmission.is_current.is_(True),
                                                        DailyAdmission.report_date == prev)).all()
    return {r.region: r.admissions_ytd for r in rows if r.admissions_ytd is not None}


def record_extraction(session: Session, doc: SourceDocument, report_date: date,
                      values: dict[str, dict[str, int | None]], raw_lines: dict[str, str] | None = None) -> None:
    """Store every number read, before any decision (audit trail, never edited)."""
    raw_lines = raw_lines or {}
    for region, metrics in values.items():
        for metric, v in metrics.items():
            session.add(ExtractedRecord(document_id=doc.id, report_date=report_date, region=region,
                                        metric=metric, value=v, raw_text=raw_lines.get(region)))
    session.flush()


def accept_values(session: Session, doc: SourceDocument | None, report_date: date,
                  values: dict[str, dict[str, int | None]]) -> dict:
    """Write validated values into daily_admissions, keeping old versions on revision."""
    stats = {"inserted": 0, "unchanged": 0, "revised": 0}
    for region, metrics in values.items():
        current = session.scalar(
            select(DailyAdmission).where(DailyAdmission.report_date == report_date,
                                         DailyAdmission.region == region,
                                         DailyAdmission.is_current.is_(True))
        )
        new = {m: metrics.get(m) for m in METRICS}
        if current is not None and current.status == "observed":
            old = {m: getattr(current, m) for m in METRICS}
            if old == new:
                stats["unchanged"] += 1
                continue
            current.is_current = False
            version = current.version + 1
            stats["revised"] += 1
        else:
            if current is not None:  # a "missing" placeholder gets replaced by a real value
                current.is_current = False
            version = (current.version + 1) if current is not None else 1
            stats["inserted"] += 1
        session.add(DailyAdmission(report_date=report_date, region=region, status="observed",
                                   document_id=doc.id if doc else None, version=version, is_current=True, **new))
    session.flush()
    return stats


def validate_and_accept(session: Session, doc: SourceDocument, report_date: date,
                        values: dict[str, dict[str, int | None]], raw_lines: dict[str, str] | None = None,
                        parser_version: str | None = None) -> ValidationResult:
    record_extraction(session, doc, report_date, values, raw_lines)
    result = check_report(values, _previous_ytd(session, report_date))
    doc.parser_version = parser_version
    if result.ok:
        accept_values(session, doc, report_date, values)
        doc.parse_status = "accepted"
        doc.parse_message = None
        for rec in session.scalars(select(ExtractedRecord).where(ExtractedRecord.document_id == doc.id,
                                                                 ExtractedRecord.report_date == report_date)):
            rec.status = "accepted"
    else:
        doc.parse_status = "review"
        doc.parse_message = "; ".join(result.reasons)
    session.flush()
    return result


def conflicting_document(session: Session, doc: SourceDocument, report_date: date,
                         values: dict[str, dict[str, int | None]]) -> int | None:
    """Id of another document already accepted for this date with different numbers, else None."""
    rows = session.scalars(select(DailyAdmission).where(DailyAdmission.report_date == report_date,
                                                        DailyAdmission.is_current.is_(True),
                                                        DailyAdmission.status == "observed")).all()
    for r in rows:
        if r.document_id is None or r.document_id == doc.id or r.region not in values:
            continue
        if any(values[r.region].get(m) != getattr(r, m) for m in ("admissions_24h", "admissions_ytd")):
            return r.document_id
    return None


def mark_missing_days(session: Session, start: date, end: date) -> int:
    """Add explicit 'missing' rows (value NULL) for dates with no accepted report. Never zero."""
    from datetime import timedelta

    have = set(session.scalars(
        select(DailyAdmission.report_date).where(DailyAdmission.is_current.is_(True),
                                                 DailyAdmission.region == NATIONAL)
    ).all())
    added = 0
    d = start
    while d <= end:
        if d not in have:
            for region in REGION_CODES + [NATIONAL]:
                exists = session.scalar(select(DailyAdmission.id).where(
                    DailyAdmission.report_date == d, DailyAdmission.region == region,
                    DailyAdmission.is_current.is_(True)))
                if exists is None:
                    session.add(DailyAdmission(report_date=d, region=region, status="missing", version=1, is_current=True))
                    added += 1
        d += timedelta(days=1)
    session.flush()
    return added
