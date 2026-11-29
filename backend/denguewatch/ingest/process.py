"""Turn stored documents into validated daily rows.

- process_pending_documents: parse every PDF not yet processed.
- import_csv: the fallback path. A CSV (for example the data-audit output, or a
  hand-typed file) goes through exactly the same validation as a parsed PDF.

CSV columns (one row per report_date and region):
    report_date, region, admissions_24h, admissions_ytd, deaths_24h, deaths_ytd
optional: source_url, sha256, parse_status, parse_note
Empty cells mean "not reported". They are stored as missing, never as zero.
"""
from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..data.validate import METRICS, conflicting_document, validate_and_accept
from ..db import SourceDocument
from ..regions import ALL_SERIES
from . import dghs_parser
from .dghs_collect import store_document


def process_pending_documents(session: Session) -> dict:
    stats = {"processed": 0, "accepted": 0, "review": 0, "failed": 0}
    docs = session.scalars(
        select(SourceDocument).where(SourceDocument.parse_status == "pending",
                                     SourceDocument.source_kind != "csv_import")
        .order_by(SourceDocument.report_date)
    ).all()
    for doc in docs:
        stats["processed"] += 1
        path = Path(doc.saved_path)
        if not path.is_absolute():
            path = get_settings().root / path
        if doc.report_date is None:
            doc.parse_status, doc.parse_message = "review", "report date unknown"
            stats["review"] += 1
            continue
        try:
            parsed = dghs_parser.parse_pdf(path, doc.report_date)
        except Exception as exc:  # broken PDF must not stop the run
            doc.parse_status, doc.parse_message = "failed", f"could not read PDF: {exc}"
            stats["failed"] += 1
            session.commit()
            continue
        if not parsed.values:
            doc.parse_status = "review"
            doc.parse_message = "; ".join(parsed.warnings) or "nothing extracted"
            doc.parser_version = dghs_parser.PARSER_VERSION
            stats["review"] += 1
            session.commit()
            continue
        if parsed.report_date and parsed.report_date != doc.report_date:
            doc.report_date = parsed.report_date  # the date printed inside the PDF wins...
        other = conflicting_document(session, doc, doc.report_date, parsed.values)
        if other is not None:
            # ...unless another report already gives different numbers for that date. That
            # usually means a typo in one PDF's date, so a person must decide.
            doc.parse_status = "review"
            doc.parse_message = (f"report for {doc.report_date} differs from document {other} already accepted for "
                                 "that date; check the printed date and the year-to-date totals")
            doc.parser_version = dghs_parser.PARSER_VERSION
            stats["review"] += 1
            session.commit()
            continue
        result = validate_and_accept(session, doc, doc.report_date, parsed.values, parsed.raw_lines,
                                     f"{dghs_parser.PARSER_VERSION}/{parsed.layout}")
        if parsed.warnings:
            doc.parse_message = ((doc.parse_message + " | ") if doc.parse_message else "") + "parser: " + "; ".join(parsed.warnings)
        stats["accepted" if result.ok else "review"] += 1
        session.commit()
    return stats


def _int_or_none(text: str | None) -> int | None:
    if text is None:
        return None
    t = text.strip().replace(",", "")
    if t == "" or t.lower() in {"na", "n/a", "none", "null", "missing"}:
        return None
    value = float(t)
    if value != int(value):
        raise ValueError(f"not a whole number: {text!r}")
    return int(value)


def import_csv(session: Session, content: bytes, filename: str, provenance: str) -> dict:
    """Validate and import a CSV. Rejected dates are reported, accepted ones stored."""
    doc, created = store_document(session, content, url=f"file:{filename}", report_date=None,
                                  source_kind="csv_import", provenance=provenance, suffix=".csv")
    if not created and doc.parse_status != "pending":
        return {"duplicate_file": True, "accepted_dates": 0, "review_dates": 0, "errors": []}
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    required = {"report_date", "region"}
    if not reader.fieldnames or not required.issubset(reader.fieldnames):
        doc.parse_status, doc.parse_message = "failed", f"CSV needs columns {sorted(required)}"
        session.commit()
        return {"duplicate_file": False, "accepted_dates": 0, "review_dates": 0, "errors": [doc.parse_message]}
    by_date: dict[date, dict[str, dict[str, int | None]]] = defaultdict(dict)
    errors: list[str] = []
    conflicts: set[date] = set()
    for lineno, row in enumerate(reader, start=2):
        try:
            d = date.fromisoformat(row["report_date"].strip())
            region = row["region"].strip().upper()
            if region not in ALL_SERIES:
                raise ValueError(f"unknown region {region!r}")
            vals = {m: _int_or_none(row.get(m)) for m in METRICS}
            if region in by_date[d] and by_date[d][region] != vals:
                conflicts.add(d)
            by_date[d][region] = vals
        except (ValueError, KeyError) as exc:
            errors.append(f"line {lineno}: {exc}")
    accepted = review = 0
    review_reasons: dict[str, str] = {}
    for d in sorted(by_date):
        if d in conflicts:
            # Two different reports in the file claim the same date (for example a typo in a
            # PDF's printed date). Neither is used until a person decides which date is right.
            review += 1
            review_reasons[d.isoformat()] = "two different reports in this file claim this date; check which date is right"
            continue
        result = validate_and_accept(session, doc, d, by_date[d], parser_version="csv")
        if result.ok:
            accepted += 1
        else:
            review += 1
            review_reasons[d.isoformat()] = "; ".join(result.reasons)
    doc.parse_status = "accepted" if review == 0 and not errors else "review"
    doc.parse_message = None if doc.parse_status == "accepted" else (
        f"{review} dates failed checks, {len(errors)} bad lines")
    session.commit()
    return {"duplicate_file": False, "accepted_dates": accepted, "review_dates": review,
            "review_reasons": review_reasons, "errors": errors}
