"""Find and download DGHS daily dengue press-release PDFs.

Rules:
- Save the original file first, named by its SHA-256 hash.
- A file whose hash is already stored is skipped (running twice adds nothing).
- A URL that was already downloaded successfully is not requested again.
- Polite: one request at a time, a pause between requests, a clear user agent.
"""
from __future__ import annotations

import hashlib
import logging
import re
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import urljoin

import requests
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import SourceDocument

log = logging.getLogger(__name__)

BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_YMD_IN_URL = re.compile(r"(20\d{2})(\d{2})(\d{2})")
_DMY_TEXT = re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](20\d{2})")


@dataclass(frozen=True)
class ReportLink:
    url: str
    report_date: date | None
    link_text: str


def parse_report_date(url: str, link_text: str = "") -> date | None:
    """Date from the URL (YYYYMMDD) or, failing that, from link text (DD/MM/YYYY, Bangla or Latin digits)."""
    m = _YMD_IN_URL.search(url.rsplit("/", 1)[-1])
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    m = _DMY_TEXT.search(link_text.translate(BANGLA_DIGITS))
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
    return None


def discover_links(html: str, base_url: str) -> list[ReportLink]:
    """List PDF links on an archive page. Pure function, so it is easy to test."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    seen: set[str] = set()
    links: list[ReportLink] = []
    for a in soup.find_all("a", href=True):
        href = urljoin(base_url, a["href"].strip())
        if not href.lower().split("?")[0].endswith(".pdf"):
            continue
        text = a.get_text(" ", strip=True)
        if "dengue" not in href.lower() and "ডেঙ্গু" not in text and "ডেংগু" not in text:
            continue
        if href in seen:
            continue
        seen.add(href)
        links.append(ReportLink(url=href, report_date=parse_report_date(href, text), link_text=text))
    return links


_MISC_TITLE = re.compile(r"ডেঙ্গু[^()]{0,40}\(([০-৯0-9/\\.-]+)\)")
_OBJ_LINK = re.compile(r'href="(https://objectstorage[^"]+\.pdf)"')


def discover_links_paged_list(html_text: str) -> list[ReportLink]:
    """Links on the newer DGHS list page (from Sep 2026): PDFs on DGHS object storage,
    each preceded by a title like "ডেঙ্গু প্রেস রিলিজ (০৪/০৯/২০২৬)". Adapted from the audit's discover_misc.py."""
    import html as htmllib

    out: list[ReportLink] = []
    seen: set[str] = set()
    for m in _OBJ_LINK.finditer(html_text):
        context = htmllib.unescape(re.sub(r"<[^>]+>", " ", html_text[max(0, m.start() - 1500):m.start()]))
        titles = _MISC_TITLE.findall(context)
        if not titles or m.group(1) in seen:
            continue
        seen.add(m.group(1))
        raw = titles[-1].translate(BANGLA_DIGITS).replace("\\", "/").replace(".", "/").replace("-", "/")
        d = None
        try:
            dd, mm, yy = raw.split("/")
            d = date(int(yy), int(mm), int(dd))
        except ValueError:
            pass
        out.append(ReportLink(url=m.group(1), report_date=d, link_text=f"ডেঙ্গু প্রেস রিলিজ ({titles[-1]})"))
    return out


class Fetcher:
    """Small wrapper around requests with retries, a delay and a user agent."""

    def __init__(self) -> None:
        cfg = get_settings().section("dghs")
        self.session = requests.Session()
        self.session.headers["User-Agent"] = cfg.get("user_agent", "DengueWatch-Bangladesh/0.1")
        self.delay = float(cfg.get("request_delay_seconds", 1.0))
        self.timeout = float(cfg.get("timeout_seconds", 60))
        self.retries = int(cfg.get("max_retries", 3))

    def get(self, url: str) -> requests.Response:
        last_exc: Exception | None = None
        for attempt in range(1, self.retries + 1):
            try:
                time.sleep(self.delay)
                resp = self.session.get(url, timeout=self.timeout)
                if resp.status_code in (429, 500, 502, 503, 504):
                    raise requests.HTTPError(f"HTTP {resp.status_code}", response=resp)
                resp.raise_for_status()
                return resp
            except requests.RequestException as exc:  # network error or bad status
                last_exc = exc
                log.warning("GET %s failed (attempt %d/%d): %s", url, attempt, self.retries, exc)
                time.sleep(self.delay * 2 ** attempt)
        assert last_exc is not None
        raise last_exc


def store_document(
    session: Session,
    content: bytes,
    url: str,
    report_date: date | None,
    source_kind: str = "dghs_archive",
    provenance: str | None = None,
    suffix: str = ".pdf",
) -> tuple[SourceDocument, bool]:
    """Save bytes to data/raw/<sha256><suffix> and record them. Returns (document, created)."""
    sha = hashlib.sha256(content).hexdigest()
    existing = session.scalar(select(SourceDocument).where(SourceDocument.sha256 == sha))
    if existing is not None:
        return existing, False
    raw_dir = get_settings().path("raw_dir")
    raw_dir.mkdir(parents=True, exist_ok=True)
    path = raw_dir / f"{sha}{suffix}"
    if not path.exists():
        path.write_bytes(content)
    doc = SourceDocument(
        url=url,
        source_kind=source_kind,
        provenance=provenance,
        report_date=report_date,
        sha256=sha,
        saved_path=str(path.relative_to(get_settings().root)) if path.is_relative_to(get_settings().root) else str(path),
        size_bytes=len(content),
    )
    session.add(doc)
    session.flush()
    return doc, True


def collect_new_reports(session: Session, fetcher: Fetcher | None = None, limit: int | None = None,
                        since: date | None = None) -> dict:
    """Read the archive pages and download every report not yet stored."""
    import os

    fetcher = fetcher or Fetcher()
    cfg = get_settings().section("dghs")
    if since is None and os.environ.get("DENGUEWATCH_COLLECT_SINCE"):
        # Used by the GitHub job: the seed already holds everything before this date.
        since = date.fromisoformat(os.environ["DENGUEWATCH_COLLECT_SINCE"])
    known_urls = set(session.scalars(select(SourceDocument.url)).all())
    found: dict[str, ReportLink] = {}
    page_errors: list[str] = []
    for page in cfg.get("archive_pages", []):
        try:
            resp = fetcher.get(page)
        except requests.RequestException as exc:
            # One archive being down (the old DGHS dashboard often returns 502) must not stop
            # collection from the other list.
            page_errors.append(f"{page}: {exc}")
            continue
        for link in discover_links(resp.text, page):
            found.setdefault(link.url, link)
    for base in cfg.get("paged_list_pages", []):
        for n in range(1, int(cfg.get("max_list_pages", 50)) + 1):
            try:
                page_html = fetcher.get(f"{base}&page={n}").text
            except requests.RequestException as exc:
                page_errors.append(f"{base} page {n}: {exc}")
                break
            links = discover_links_paged_list(page_html)
            if not links:
                break
            new = [l for l in links if l.url not in found]
            for link in links:
                found.setdefault(link.url, link)
            if not new or all(l.url in known_urls for l in links):
                break  # the list is newest first: once a page holds nothing new, stop
            if since and all(l.report_date and l.report_date < since for l in links):
                break
    todo = [l for l in found.values() if l.url not in known_urls]
    if since:
        todo = [l for l in todo if l.report_date is None or l.report_date >= since]
    todo.sort(key=lambda l: (l.report_date or date.min))
    if limit:
        todo = todo[:limit]
    if not found and page_errors:
        raise requests.ConnectionError("no DGHS list page could be read: " + "; ".join(page_errors))
    stats = {"links_found": len(found), "to_download": len(todo), "downloaded": 0, "duplicates": 0, "failed": 0,
             "errors": list(page_errors)}
    for link in todo:
        try:
            resp = fetcher.get(link.url)
        except requests.RequestException as exc:
            stats["failed"] += 1
            stats["errors"].append(f"{link.url}: {exc}")
            continue
        if not resp.content.startswith(b"%PDF"):
            stats["failed"] += 1
            stats["errors"].append(f"{link.url}: not a PDF")
            continue
        _, created = store_document(session, resp.content, link.url, link.report_date,
                                    provenance=f"DGHS official archive; link text: {link.link_text}")
        stats["downloaded" if created else "duplicates"] += 1
        session.commit()
    return stats


def register_local_file(session: Session, path: Path, url: str, report_date: date | None,
                        source_kind: str, provenance: str) -> tuple[SourceDocument, bool]:
    """Add a file downloaded by hand (for example a news-site copy) with its provenance."""
    return store_document(session, Path(path).read_bytes(), url, report_date, source_kind, provenance,
                          suffix=Path(path).suffix or ".pdf")
