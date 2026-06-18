"""
scrapers/direct/allegan_county.py
-----------------------------------
Direct scraper for Allegan County Board of Commissioners, Michigan.

Allegan County uses the CivicPlus Community Portal (NOT CivicEngage —
/AgendaCenter returns 403). Meeting documents are linked from events on:
  https://www.allegancounty.org/connect/calendar/board-calendar

Strategy:
  1. Fetch the board calendar page.
  2. Collect all direct .pdf links on the calendar listing.
  3. Find event detail links (href patterns with /connect/events/ or
     /calendar/ segments) and follow each event page.
  4. On event detail pages, collect PDF attachments.
  5. Also check the /Home/Components/Calendar/Event/NNN/ pattern used
     by some CivicPlus deployments.

CivicPlus community calendar event URLs typically look like:
  /Home/Components/Calendar/Event/42/
  /connect/events/42
  /calendar.aspx?EID=42

Documents are typically listed under a "Downloads" or "Attachments"
heading on the event detail page, or directly linked from the calendar.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

BASE_URL     = "https://www.allegancounty.org"
CALENDAR_URL = f"{BASE_URL}/connect/calendar/board-calendar"
ORG_SLUG     = "allegan-county-mi"
BODY_NAME    = "Allegan County Board of Commissioners"
PLACE        = "Allegan County"
STATE        = "mi"
HEADERS      = {"User-Agent": "opencommunity/0.1 (civic data project)"}

# Patterns for CivicPlus event detail pages
_EVENT_PATH_RE = re.compile(
    r"(/Home/Components/Calendar/Event/\d+|"
    r"/connect/events?/\d+|"
    r"/calendar\.aspx\?EID=\d+|"
    r"/connect/calendar/[^/]+/details/\d+)",
    re.IGNORECASE,
)

# List view URL variants to try
_LIST_VIEWS = [
    CALENDAR_URL,
    CALENDAR_URL + "?view=list",
    CALENDAR_URL + "&d=list",
    f"{BASE_URL}/connect/calendar/board-calendar?d=list&view=list",
]

_MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2,
    "march": 3, "mar": 3, "april": 4, "apr": 4,
    "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}


class AlleganCountyScraper:
    """Scrapes Allegan County Board meeting documents from the CivicPlus portal."""

    def __init__(self, timeout: int = 30):
        self._client = httpx.Client(
            timeout=timeout, follow_redirects=True, headers=HEADERS
        )

    def scrape(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[MeetingAsset]:
        pdf_links: dict[str, str] = {}   # url → context text
        event_urls: set[str] = set()

        # Try each list view variant to get event listings
        for url in _LIST_VIEWS:
            soup = self._fetch(url)
            if not soup:
                continue
            self._collect_pdfs(soup, url, pdf_links)
            self._collect_events(soup, url, event_urls)
            if pdf_links or event_urls:
                break  # found content, no need to try more variants

        # Follow each event detail page
        for ev_url in list(event_urls)[:40]:  # cap at 40 events
            soup = self._fetch(ev_url)
            if not soup:
                continue
            self._collect_pdfs(soup, ev_url, pdf_links)

        assets = self._build_assets(pdf_links)

        start = _parse_date(start_date) if start_date else None
        end   = _parse_date(end_date)   if end_date   else None
        if start or end:
            assets = [
                a for a in assets
                if a.meeting_date is None
                or (not start or a.meeting_date >= start)
                and (not end   or a.meeting_date <= end)
            ]

        log.info("AlleganCounty: %d assets, %d events followed", len(assets), len(event_urls))
        return assets

    def _collect_pdfs(
        self, soup: BeautifulSoup, page_url: str, dest: dict[str, str]
    ) -> None:
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            abs_url = urljoin(page_url, href)
            if abs_url.lower().endswith(".pdf") and abs_url not in dest:
                dest[abs_url] = a.get_text(strip=True)

    def _collect_events(
        self, soup: BeautifulSoup, page_url: str, dest: set[str]
    ) -> None:
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if _EVENT_PATH_RE.search(href):
                abs_url = urljoin(page_url, href)
                dest.add(abs_url)

    def _build_assets(self, pdf_links: dict[str, str]) -> list[MeetingAsset]:
        assets = []
        for url, link_text in pdf_links.items():
            fname        = url.rsplit("/", 1)[-1]
            asset_type   = _classify(fname, link_text)
            meeting_date = _extract_date(link_text) or _extract_date(fname)
            date_str     = meeting_date.isoformat() if meeting_date else ""
            title        = link_text.strip() or f"{BODY_NAME} {asset_type.title()}"
            if date_str and date_str not in title:
                title += f" — {date_str}"
            assets.append(MeetingAsset(
                org_slug=ORG_SLUG, body_name=BODY_NAME, place=PLACE, state=STATE,
                asset_type=asset_type, meeting_date=meeting_date,
                title=title[:120], url=url, source_url=CALENDAR_URL,
            ))
        return assets

    def _fetch(self, url: str) -> Optional[BeautifulSoup]:
        try:
            resp = self._client.get(url)
            resp.raise_for_status()
            return BeautifulSoup(resp.text, "html.parser")
        except Exception as exc:
            log.error("AlleganCounty: %s — %s", url, exc)
            return None

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


def _classify(fname: str, context: str = "") -> str:
    text = (fname + " " + context).lower()
    if "packet" in text: return "packet"
    if "minute" in text: return "minutes"
    if "notice" in text: return "notice"
    if "agenda" in text: return "agenda"
    return "document"


def _extract_date(text: str) -> Optional[date]:
    if not text:
        return None
    text = text.replace("_", " ").replace("%20", " ").replace(".", "-")

    m = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", text)
    if m:
        return _make_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))

    m = re.search(r"\b(\d{1,2})-(\d{1,2})-(20\d{2})\b", text)
    if m:
        return _make_date(int(m.group(3)), int(m.group(1)), int(m.group(2)))

    months_pat = "|".join(_MONTHS.keys())
    m = re.search(
        rf"\b({months_pat})[.\-\s]+(\d{{1,2}})[,.\-\s]+(20\d{{2}})\b",
        text, re.IGNORECASE,
    )
    if m:
        month = _MONTHS.get(m.group(1).lower())
        if month:
            return _make_date(int(m.group(3)), month, int(m.group(2)))

    m = re.search(rf"\b({months_pat})[.\-\s]+(20\d{{2}})\b", text, re.IGNORECASE)
    if m:
        month = _MONTHS.get(m.group(1).lower())
        if month:
            return _make_date(int(m.group(2)), month, 1)

    return None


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
    with AlleganCountyScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        for a in sorted(assets, key=lambda x: x.meeting_date or date.min, reverse=True)[:10]:
            print(f"  {a.meeting_date}  {a.asset_type:8s}  {a.title[:80]}")
