"""
scrapers/direct/barry_county.py
--------------------------------
Direct scraper for Barry County, Michigan.
Barry County uses a custom PHP site.  Meeting agendas, minutes, and packets
are posted as PDF links on:
    https://www.barrycounty.org/public_information/meeting_materials_and_records.php

Advisory boards / commissions index:
    https://www.barrycounty.org/departments_and_officials/advisory_boards_and_commissions/boards.php

Public notices (upcoming meetings):
    https://www.barrycounty.org/public_information/public_notices.php

Strategy: httpx + BeautifulSoup.  Scrape the main meeting materials page for
all document links, then also walk advisory board pages to catch their
individual minutes pages.

Usage:
    from scrapers.direct.barry_county import BarryCountyScraper
    assets = BarryCountyScraper().scrape()
"""
from __future__ import annotations
import logging
import re
from datetime import date, datetime
from typing import Optional
import httpx
from bs4 import BeautifulSoup
from normalize.schema import MeetingAsset

log = logging.getLogger(__name__)

BASE_URL = "https://www.barrycounty.org"
MEETING_MATERIALS_URL = f"{BASE_URL}/public_information/meeting_materials_and_records.php"
BOARDS_URL = f"{BASE_URL}/departments_and_officials/advisory_boards_and_commissions/boards.php"
PUBLIC_NOTICES_URL = f"{BASE_URL}/public_information/public_notices.php"

ORG_SLUG = "barry-county-mi"
PLACE = "Barry County"
STATE = "mi"

HEADERS = {"User-Agent": "debatable-data/0.1 (civic data project)"}


class BarryCountyScraper:
    """
    Scrapes Barry County for meeting documents.
    Covers:
      - Board of Commissioners agendas & minutes
      - Advisory boards and commissions
      - Public meeting notices
    """

    def __init__(self, timeout: int = 30):
        self._client = httpx.Client(timeout=timeout, follow_redirects=True, headers=HEADERS)

    def scrape(self, start_date: Optional[str] = None, end_date: Optional[str] = None) -> list:
        assets = []
        assets.extend(self._scrape_meeting_materials())
        assets.extend(self._scrape_public_notices())
        assets.extend(self._scrape_advisory_boards())

        # Deduplicate by URL
        seen = set()
        unique = []
        for a in assets:
            if a.url not in seen:
                seen.add(a.url)
                unique.append(a)

        # Date filter
        start = _parse_date(start_date) if start_date else None
        end = _parse_date(end_date) if end_date else None
        if start or end:
            unique = [
                a for a in unique
                if a.meeting_date is None
                or (not start or a.meeting_date >= start)
                and (not end or a.meeting_date <= end)
            ]

        log.info("Barry County found %d unique assets", len(unique))
        return unique

    # ------------------------------------------------------------------
    # Page-specific scrapers
    # ------------------------------------------------------------------

    def _scrape_meeting_materials(self) -> list:
        """Main agendas/minutes/packets page for the Board of Commissioners."""
        soup = self._get(MEETING_MATERIALS_URL)
        if soup is None:
            return []
        assets = []
        for link in soup.find_all("a", href=True):
            href = link["href"].strip()
            if not _is_document_link(href):
                continue
            text = link.get_text(strip=True)
            asset_type = _classify(text, href)
            meeting_date = _extract_date(text) or _extract_date(href)
            body = _infer_body_commissioner(text)
            assets.append(MeetingAsset(
                org_slug=ORG_SLUG, body_name=body, place=PLACE, state=STATE,
                asset_type=asset_type, meeting_date=meeting_date,
                title=text or f"Barry County {asset_type.title()}",
                url=_abs(href), source_url=MEETING_MATERIALS_URL,
            ))
        return assets

    def _scrape_public_notices(self) -> list:
        """Upcoming meeting notices posted to the public notices page."""
        soup = self._get(PUBLIC_NOTICES_URL)
        if soup is None:
            return []
        assets = []
        for link in soup.find_all("a", href=True):
            href = link["href"].strip()
            if not _is_document_link(href):
                continue
            text = link.get_text(strip=True)
            meeting_date = _extract_date(text) or _extract_date(href)
            assets.append(MeetingAsset(
                org_slug=ORG_SLUG,
                body_name=_infer_body_commissioner(text),
                place=PLACE, state=STATE,
                asset_type="notice",
                meeting_date=meeting_date,
                title=text or "Barry County Public Notice",
                url=_abs(href), source_url=PUBLIC_NOTICES_URL,
            ))
        return assets

    def _scrape_advisory_boards(self) -> list:
        """
        Walk the advisory boards index and scrape each board's own page
        for minutes/agenda links.
        """
        soup = self._get(BOARDS_URL)
        if soup is None:
            return []

        # Collect links to individual board pages (they live under
        # /departments_and_officials/advisory_boards_and_commissions/)
        board_links = []
        for link in soup.find_all("a", href=True):
            href = link["href"]
            if "advisory_boards_and_commissions" in href and href.endswith(".php"):
                board_links.append((_abs(href), link.get_text(strip=True)))

        assets = []
        for board_url, board_name in board_links:
            board_soup = self._get(board_url)
            if board_soup is None:
                continue
            for link in board_soup.find_all("a", href=True):
                href = link["href"].strip()
                if not _is_document_link(href):
                    continue
                text = link.get_text(strip=True)
                asset_type = _classify(text, href)
                meeting_date = _extract_date(text) or _extract_date(href)
                assets.append(MeetingAsset(
                    org_slug=ORG_SLUG,
                    body_name=board_name or "Barry County Advisory Board",
                    place=PLACE, state=STATE,
                    asset_type=asset_type, meeting_date=meeting_date,
                    title=text or f"{board_name} {asset_type.title()}",
                    url=_abs(href), source_url=board_url,
                ))
        return assets

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _get(self, url: str) -> Optional[BeautifulSoup]:
        try:
            resp = self._client.get(url)
            resp.raise_for_status()
            return BeautifulSoup(resp.text, "html.parser")
        except Exception as exc:
            log.warning("Barry County: failed to fetch %s: %s", url, exc)
            return None

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


# ------------------------------------------------------------------
# Shared helpers (also used by hastings scrapers)
# ------------------------------------------------------------------

def _is_document_link(href: str) -> bool:
    """True if href looks like it points to a document."""
    lowered = href.lower()
    return any(lowered.endswith(ext) for ext in [".pdf", ".doc", ".docx"]) \
        or any(x in lowered for x in ["agenda", "minutes", "packet", "notice"])


def _classify(text: str, href: str) -> str:
    combined = (text + " " + href).lower()
    if "minute" in combined:
        return "minutes"
    if "agenda" in combined or "packet" in combined:
        return "agenda"
    if "notice" in combined:
        return "notice"
    return "document"


def _infer_body_commissioner(text: str) -> str:
    text_lower = text.lower()
    if "planning" in text_lower:
        return "Barry County Planning Commission"
    if "road" in text_lower:
        return "Barry County Road Commission"
    if "health" in text_lower:
        return "Barry County Health Board"
    if "aging" in text_lower:
        return "Barry County Commission on Aging"
    if "park" in text_lower:
        return "Barry County Parks & Recreation"
    return "Barry County Board of Commissioners"


def _extract_date(text: str) -> Optional[date]:
    if not text:
        return None
    patterns = [
        r"(\d{1,2}[-/]\d{1,2}[-/]\d{2,4})",
        r"(\d{4}-\d{2}-\d{2})",
        r"(January|February|March|April|May|June|July|August|September|October|November|December)"
        r"\s+\d{1,2},?\s+\d{4}",
    ]
    for pattern in patterns:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            return _parse_date(m.group(0))
    return None


def _parse_date(raw: str) -> Optional[date]:
    if not raw:
        return None
    raw = raw.strip().replace("-", "/")
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%Y/%m/%d", "%B %d %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except (ValueError, TypeError):
            continue
    return None


def _abs(href: str) -> str:
    if href.startswith("http"):
        return href
    if href.startswith("/"):
        return BASE_URL + href
    return BASE_URL + "/" + href.lstrip("/")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with BarryCountyScraper() as s:
        assets = s.scrape()
        for a in assets[:10]:
            print(a.to_dict())
        print(f"\nTotal: {len(assets)}")
