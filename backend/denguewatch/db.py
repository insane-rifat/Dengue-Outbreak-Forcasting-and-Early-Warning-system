"""Database tables (SQLAlchemy 2, SQLite with WAL mode).

Key rules, enforced by how the code writes, and checked by tests:
- source_documents: a file whose hash was already seen is skipped (idempotent).
- extracted_records: never edited. A correction is a new row.
- daily_admissions: "missing" is a status, never a zero.
- weekly_admissions: incomplete weeks are never used for training or evaluation.
- forecasts: the original value is never overwritten.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .config import get_settings


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class SourceDocument(Base):
    __tablename__ = "source_documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String(500))
    source_kind: Mapped[str] = mapped_column(String(40), default="dghs_archive")  # dghs_archive, news_copy, manual_upload, csv_import
    provenance: Mapped[str | None] = mapped_column(Text, nullable=True)  # where it came from, who added it
    report_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    saved_path: Mapped[str] = mapped_column(String(500))
    size_bytes: Mapped[int] = mapped_column(Integer)
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    parse_status: Mapped[str] = mapped_column(String(20), default="pending")  # pending, accepted, review, failed
    parse_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    parser_version: Mapped[str | None] = mapped_column(String(20), nullable=True)


class ExtractedRecord(Base):
    """Every number read from a document. Never edited."""

    __tablename__ = "extracted_records"
    __table_args__ = (Index("ix_extracted_doc_date", "document_id", "report_date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("source_documents.id"))
    report_date: Mapped[date] = mapped_column(Date)
    region: Mapped[str] = mapped_column(String(20))
    metric: Mapped[str] = mapped_column(String(30))  # admissions_24h, admissions_ytd, deaths_24h, deaths_ytd
    value: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="extracted")  # extracted, accepted, rejected
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class DailyAdmission(Base):
    """One accepted value per region per report date (latest version wins; older versions are kept)."""

    __tablename__ = "daily_admissions"
    __table_args__ = (Index("ix_daily_date_region", "report_date", "region", "is_current"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    report_date: Mapped[date] = mapped_column(Date)
    region: Mapped[str] = mapped_column(String(20))
    admissions_24h: Mapped[int | None] = mapped_column(Integer, nullable=True)
    admissions_ytd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deaths_24h: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deaths_ytd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(20))  # observed, missing, conflicting
    document_id: Mapped[int | None] = mapped_column(ForeignKey("source_documents.id"), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class WeeklyAdmission(Base):
    __tablename__ = "weekly_admissions"
    __table_args__ = (UniqueConstraint("region", "week_start"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    region: Mapped[str] = mapped_column(String(20))
    week_start: Mapped[date] = mapped_column(Date)
    iso_year: Mapped[int] = mapped_column(Integer)
    iso_week: Mapped[int] = mapped_column(Integer)
    admissions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    days_observed: Mapped[int] = mapped_column(Integer)
    method: Mapped[str] = mapped_column(String(20))  # daily_sum, ytd_diff, incomplete
    complete: Mapped[bool] = mapped_column(Boolean)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class CommunityWeekly(Base):
    """Weekly admissions built from COMMUNITY (unverified, secondary) data. Used only to train
    models and set risk thresholds. Never mixed into weekly_admissions, which is official only."""

    __tablename__ = "community_weekly"
    __table_args__ = (UniqueConstraint("region", "week_start"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    region: Mapped[str] = mapped_column(String(20))
    week_start: Mapped[date] = mapped_column(Date)
    admissions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    days_observed: Mapped[int] = mapped_column(Integer)
    complete: Mapped[bool] = mapped_column(Boolean)
    sources: Mapped[str] = mapped_column(String(120))


class WeatherDaily(Base):
    __tablename__ = "weather_daily"
    __table_args__ = (UniqueConstraint("region", "day"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    region: Mapped[str] = mapped_column(String(20))
    day: Mapped[date] = mapped_column(Date)
    precipitation_mm: Mapped[float | None] = mapped_column(Float, nullable=True)
    temp_mean_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    humidity_mean_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(20))
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ModelVersion(Base):
    __tablename__ = "model_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    model_type: Mapped[str] = mapped_column(String(40))
    level: Mapped[str] = mapped_column(String(20))  # national, regional
    horizon: Mapped[int] = mapped_column(Integer)
    features: Mapped[str] = mapped_column(Text)  # JSON list
    train_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    train_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    backtest_scores: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON
    file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="candidate")  # candidate, approved, retired
    approved_by: Mapped[str | None] = mapped_column(String(60), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Forecast(Base):
    __tablename__ = "forecasts"
    # One forecast per region, week, horizon AND model. If the live model changes, a new row is
    # added and the old one is kept (is_current = False); original values are never changed.
    __table_args__ = (UniqueConstraint("region", "target_week_start", "horizon", "issued_for_week", "model_name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    region: Mapped[str] = mapped_column(String(20))
    issued_for_week: Mapped[date] = mapped_column(Date)  # last complete week the forecast was made from
    target_week_start: Mapped[date] = mapped_column(Date)
    horizon: Mapped[int] = mapped_column(Integer)
    model_name: Mapped[str] = mapped_column(String(60))
    model_version_id: Mapped[int | None] = mapped_column(ForeignKey("model_versions.id"), nullable=True)
    original_value: Mapped[float] = mapped_column(Float)
    corrected_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    lower_80: Mapped[float | None] = mapped_column(Float, nullable=True)
    upper_80: Mapped[float | None] = mapped_column(Float, nullable=True)
    used_fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    issued_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ForecastEvaluation(Base):
    __tablename__ = "forecast_evaluations"
    id: Mapped[int] = mapped_column(primary_key=True)
    forecast_id: Mapped[int] = mapped_column(ForeignKey("forecasts.id"), unique=True)
    actual: Mapped[int] = mapped_column(Integer)
    error: Mapped[float] = mapped_column(Float)  # forecast - actual
    abs_error: Mapped[float] = mapped_column(Float)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class MonitorEvent(Base):
    __tablename__ = "monitor_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    region: Mapped[str] = mapped_column(String(20))
    horizon: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kind: Mapped[str] = mapped_column(String(30))  # drift_warning, fallback_on, fallback_off
    reason: Mapped[str] = mapped_column(Text)
    week_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RiskAssessment(Base):
    __tablename__ = "risk_assessments"
    # One assessment per forecast version (forecast_id). Rows from before v0.3 have no forecast_id.
    __table_args__ = (UniqueConstraint("region", "target_week_start", "issued_for_week", "forecast_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    forecast_id: Mapped[int | None] = mapped_column(ForeignKey("forecasts.id"), nullable=True)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    region: Mapped[str] = mapped_column(String(20))
    issued_for_week: Mapped[date] = mapped_column(Date)
    target_week_start: Mapped[date] = mapped_column(Date)
    forecast_value: Mapped[float] = mapped_column(Float)
    raw_level: Mapped[str] = mapped_column(String(10))  # level from thresholds alone
    level: Mapped[str] = mapped_column(String(10))  # after the persistence rule
    moderate_threshold: Mapped[float] = mapped_column(Float)
    high_threshold: Mapped[float] = mapped_column(Float)
    advisory_en: Mapped[str] = mapped_column(Text)
    advisory_bn: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(primary_key=True)
    region: Mapped[str] = mapped_column(String(20))
    level: Mapped[str] = mapped_column(String(10))
    first_raised: Mapped[date] = mapped_column(Date)
    last_confirmed: Mapped[date] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)


class JobRun(Base):
    __tablename__ = "job_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_name: Mapped[str] = mapped_column(String(60))
    step: Mapped[str | None] = mapped_column(String(60), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="running")  # running, success, failed, skipped
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)


_engines: dict[str, Engine] = {}


def get_engine(db_path: Path | str | None = None) -> Engine:
    path = str(db_path or get_settings().database_path)
    if path not in _engines:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(f"sqlite:///{path}", future=True)

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _record):  # noqa: ANN001
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")  # website can read while the pipeline writes
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

        Base.metadata.create_all(engine)
        _migrate(engine)
        _engines[path] = engine
    return _engines[path]


def _migrate(engine: Engine) -> None:
    """Upgrade a database made by an older version, keeping every row unchanged.

    v0.3: forecasts and risk_assessments gained is_current (and risk_assessments forecast_id), and
    their unique keys now allow a second version. SQLite cannot change a unique key in place, so
    each table is copied into the new layout."""
    from sqlalchemy import text

    for table in (Forecast.__table__, RiskAssessment.__table__):
        with engine.connect() as con:
            cols = [r[1] for r in con.execute(text(f"PRAGMA table_info({table.name})"))]
        if "is_current" in cols:
            continue
        raw = engine.raw_connection()
        try:
            cur = raw.cursor()
            cur.execute("PRAGMA foreign_keys=OFF")
            cur.execute("PRAGMA legacy_alter_table=ON")  # other tables keep pointing at the original name
            cur.execute(f"ALTER TABLE {table.name} RENAME TO {table.name}_v02")
            raw.commit()
            table.create(bind=engine)
            names = ", ".join(cols)
            cur.execute(f"INSERT INTO {table.name} ({names}, is_current) SELECT {names}, 1 FROM {table.name}_v02")
            cur.execute(f"DROP TABLE {table.name}_v02")
            cur.execute("PRAGMA legacy_alter_table=OFF")
            cur.execute("PRAGMA foreign_keys=ON")
            raw.commit()
        finally:
            raw.close()


def get_session(db_path: Path | str | None = None) -> Session:
    return sessionmaker(bind=get_engine(db_path), expire_on_commit=False)()


def reset_engines() -> None:
    for engine in _engines.values():
        engine.dispose()
    _engines.clear()
