"""
scrapers/direct/kenowa_hills_public_schools.py
------------------------------------------------
Direct scraper for Kenowa Hills Public Schools Board of Education.

Website: https://www.khps.org/board-of-education
PDFs stored at: https://www.khps.org/storage/docs/{filename}.pdf

Filename patterns (highly variable, no reliable date encoding):
  "August-11-2025-COTW-AGENDA.pdf"
  "BOE-Regular-Meeting-Agenda-9.22.25.pdf"
  "9.08.25-Committee-of-the-Whole-Workshop-Agenda-1.pdf"
  "1.-8.11.25-CoW-Workshop-Preliminary-Minutes-Sheet1.pdf"
  "1.-October-13-2025-CoW-Workshop-Preliminary-Minutes-Sheet1.pdf"

Date is best extracted from link text / surrounding page context.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

BASE_URL   = "https://www.khps.org"
BOARD_URL  = f"{BASE_URL}/board-of-education"
ARCHIVE_URL = "https://www.conferences.khps.org/board-archive"

ORG_SLUG   = "kenowa-hills-public-schools-mi"
PLACE      = "Kenowa Hills"
BODY_NAME  = "Kenowa Hills Public Schools Board of Education"
STATE      = "mi"

HEADERS = {"User-Agent": "opencommunity/0.1 (civic data project)"}

_MONTH_MAP = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sept": 9, "sep": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}


class KenowaHillsPublicSchoolsScraper:
    def __init__(self, timeout: int = 30):
        self._client = httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers=HEADERS,
        )

    def scrape(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[MeetingAsset]:
        start = _parse_date(start_date) if start_date else None
        end   = _parse_date(end_date)   if end_date   else None

        pdf_links: dict[str, str] = {}  # url -> context_text

        for page_url in [BOARD_URL, ARCHIVE_URL]:
            html = self._fetch(page_url)
            if not html:
                continue
            soup = BeautifulSoup(html, "html.parser")
            for a in soup.find_all("a", href=True):
                href: str = a["href"]
                if "/storage/docs/" not in href and "khps.org/storage/docs/" not in href:
                    continue
                if not href.lower().endswith(".pdf"):
                    continue
                abs_url = urljoin(BASE_URL, href)
                if abs_url not in pdf_links:
                    pdf_links[abs_url] = _link_context(a)

        assets: list[MeetingAsset] = []
        seen: set[str] = set()

        for pdf_url, context in pdf_links.items():
            if pdf_url in seen:
                continue
            seen.add(pdf_url)

            fname = pdf_url.split("/")[-1].split("?")[0]
            meeting_date = _extract_date(context, fname)
            asset_type   = _classify(fname, context)

            if meeting_date:
                if start and meeting_date < start:
                    continue
                if end and meeting_date > end:
                    continue

            title = (context.strip() or f"{BODY_NAME} {asset_type.title()}")
            if meeting_date and meeting_date.isoformat() not in title:
                title += f" — {meeting_date.isoformat()}"

            assets.append(MeetingAsset(
                org_slug=ORG_SLUG,
                body_name=BODY_NAME,
                place=PLACE,
                state=STATE,
                asset_type=asset_type,
                meeting_date=meeting_date,
                title=title[:120],
                url=pdf_url,
                source_url=BOARD_URL,
            ))

        log.info("Kenowa Hills: %d documents", len(assets))
        return assets

    def _fetch(self, url: str) -> Optional[str]:
        try:
            resp = self._client.get(url)
            resp.raise_for_status()
            return resp.text
        except Exception as exc:
            log.error("Kenowa Hills fetch %s: %s", url, exc)
            return None

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _link_context(a: Tag) -> str:
    text = a.get_text(separator=" ", strip=True)
    if len(text) > 4:
        return text
    for parent in a.parents:
        if parent.name in ("li", "td", "th", "p", "div", "span"):
            t = parent.get_text(separator=" ", strip=True)
            if len(t) > 4:
                return t[:200]
        if parent.name in ("table", "ul", "ol", "section", "article"):
            break
    return ""


def _classify(fname: str, context: str = "") -> str:
    text = (fname + " " + context).lower()
    if "packet" in text:
        return "packet"
    if "minute" in text or "mins" in text or "brief" in text:
        return "minutes"
    if "notice" in text:
        return "notice"
    if "agenda" in text:
        return "agenda"
    return "document"


def _extract_date(context: str, fname: str) -> Optional[date]:
    d = _date_from_text(context)
    if d:
        return d
    return _date_from_filename(fname)


def _date_from_text(text: str) -> Optional[date]:
    if not text:
        return None
    # ISO
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if m:
        return _make_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    # "March 9, 2026"
    m = re.search(
        r"\b(January|February|March|April|May|June|July|August|September|October|November|December)"
        r"\s+(\d{1,2}),?\s+(\d{4})\b",
        text,
        re.IGNORECASE,
    )
    if m:
        month = _MONTH_MAP.get(m.group(1).lower())
        if month:
            return _make_date(int(m.group(3)), month, int(m.group(2)))
    return None


def _date_from_filename(fname: str) -> Optional[date]:
    """
    Handles KHPS filename patterns:
      "August-11-2025-COTW-AGENDA.pdf"   → month-day-year
      "BOE-Regular-Meeting-Agenda-9.22.25.pdf" → has MM.DD.YY embedded
      "9.08.25-Committee..."              → MM.DD.YY at start
      "1.-8.11.25-..."                    → N.-MM.DD.YY
      "01_12_26-BOE-Agenda.pdf"           → MM_DD_YY
      "2_9_26-Committee..."               → MM_DD_YY
    """
    name = fname.lower().replace(".pdf", "")

    # Month-day-year: "august-11-2025" or "october-13-2025"
    months_pattern = "|".join(_MONTH_MAP.keys())
    m = re.search(
        rf"({months_pattern})-(\d{{1,2}})-(\d{{4}})",
        name,
    )
    if m:
        month = _MONTH_MAP[m.group(1)]
        return _make_date(int(m.group(3)), month, int(m.group(2)))

    # MM.DD.YY (anywhere, e.g. after "1.-")
    m = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{2,4})", name)
    if m:
        mo, day, yr = int(m.group(1)), int(m.group(2)), int(m.group(3))
        yr = _expand_year(yr)
        return _make_date(yr, mo, day)

    # MM_DD_YY or MM_DD_YYYY
    m = re.search(r"(\d{1,2})_(\d{1,2})_(\d{2,4})", name)
    if m:
        mo, day, yr = int(m.group(1)), int(m.group(2)), int(m.group(3))
        yr = _expand_year(yr)
        return _make_date(yr, mo, day)

    return None


def _expand_year(y: int) -> int:
    if y < 100:
        return 2000 + y if y < 50 else 1900 + y
    return y


def _make_date(year: int, month: int, day: int) -> Optional[date]:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _parse_date(raw: str) -> Optional[date]:
    for fmt in ("%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except (ValueError, TypeError):
            continue
    return None


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with KenowaHillsPublicSchoolsScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        for a in sorted(assets, key=lambda x: x.meeting_date or date.min, reverse=True)[:15]:
            print(f"  {a.meeting_date}  {a.asset_type:8s}  {a.title[:80]}")
