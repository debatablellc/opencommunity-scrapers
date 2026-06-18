"""
scrapers/direct/godfrey_lee_public_schools.py
----------------------------------------------
Direct scraper for Godfrey-Lee Public Schools Board of Education.

Platform: Diligent Community (diligentoneplatform.com)
Portal:   https://godfrey-lee.community.diligentoneplatform.com/Portal/

Strategy:
  The meeting list (MeetingSchedule.aspx) is JS-rendered but individual
  meeting pages (MeetingInformation.aspx?Id=N) are server-rendered and
  contain the signed-minutes document download URL including the handle
  parameter required for download.

  Walk integer IDs 1..MAX_ID, parse each page for:
    - Meeting date (extracted from page title / heading)
    - Meeting type (Regular, Work Session, Special, etc.)
    - Document download URL (.docx files with ?handle= token)

  Known ID range: ~80 (Nov 2022) – ~175+ (Mar 2026).
  Stop early after STOP_AFTER_EMPTY consecutive empty/invalid pages.

  Documents are DOCX format (Word) — not PDF.  They are recorded with
  asset_type="minutes" and the raw download URL.  The PDF extractor will
  skip them; text extraction would require a separate docx parser.
"""
from __future__ import annotations

import logging
import re
import time
from datetime import date, datetime
from typing import Optional
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

PORTAL_BASE = "https://godfrey-lee.community.diligentoneplatform.com"
SOURCE_URL  = f"{PORTAL_BASE}/Portal/MeetingSchedule.aspx"

ORG_SLUG  = "godfrey-lee-public-schools-mi"
PLACE     = "Wyoming"
BODY_NAME = "Godfrey-Lee Public Schools Board of Education"
STATE     = "mi"

HEADERS = {"User-Agent": "opencommunity/0.1 (civic data project)"}

MAX_ID            = 300    # Stop scanning after this ID
STOP_AFTER_EMPTY  = 25     # Stop early after this many consecutive invalid pages
REQUEST_DELAY     = 0.3    # Seconds between requests

_MONTH_MAP = {
    "january": 1, "jan": 1, "february": 2, "feb": 2,
    "march": 3, "mar": 3, "april": 4, "apr": 4,
    "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sept": 9, "sep": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

# Meeting type keywords → normalised label
_MEETING_TYPES = {
    "regular": "Board Meeting",
    "work session": "Work Session",
    "special": "Special Meeting",
    "committee of the whole": "Committee of the Whole",
    "finance": "Finance Committee",
    "budget": "Budget Hearing",
}


class GodfreyLeePublicSchoolsScraper:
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

        assets: list[MeetingAsset] = []
        consecutive_empty = 0

        for meeting_id in range(1, MAX_ID + 1):
            result = self._scrape_meeting(meeting_id)
            if result is None:
                consecutive_empty += 1
                if consecutive_empty >= STOP_AFTER_EMPTY:
                    log.debug("Godfrey-Lee: stopping at ID %d after %d consecutive empty",
                              meeting_id, STOP_AFTER_EMPTY)
                    break
                time.sleep(REQUEST_DELAY)
                continue

            consecutive_empty = 0
            for asset in result:
                if start and asset.meeting_date and asset.meeting_date < start:
                    continue
                if end and asset.meeting_date and asset.meeting_date > end:
                    continue
                assets.append(asset)

            time.sleep(REQUEST_DELAY)

        log.info("Godfrey-Lee: %d documents (scanned IDs 1–%d)",
                 len(assets), MAX_ID)
        return assets

    # ------------------------------------------------------------------

    def _scrape_meeting(self, meeting_id: int) -> Optional[list[MeetingAsset]]:
        """
        Returns list of MeetingAsset for this meeting ID, or None if invalid.
        """
        url = f"{PORTAL_BASE}/Portal/MeetingInformation.aspx?Id={meeting_id}"
        try:
            resp = self._client.get(url)
            resp.raise_for_status()
        except Exception as exc:
            log.debug("Godfrey-Lee ID %d: %s", meeting_id, exc)
            return None

        soup = BeautifulSoup(resp.text, "html.parser")
        page_text = soup.get_text(separator=" ")

        # Detect invalid/empty meeting page
        if "Jan 01 0001" in page_text or "Jan 1 0001" in page_text:
            return None
        if "No meetings for this meeting type" in page_text:
            return None

        # Extract meeting date
        meeting_date = _extract_meeting_date(page_text)
        if not meeting_date or meeting_date.year < 2000:
            return None

        # Extract meeting type from page title or heading
        meeting_type = _extract_meeting_type(page_text)

        # Collect document download links
        doc_links = []
        for a in soup.find_all("a", href=True):
            href: str = a["href"]
            if "/document/" not in href:
                continue
            if "handle=" not in href:
                continue
            abs_url = urljoin(PORTAL_BASE, href)
            link_text = a.get_text(strip=True)
            doc_links.append((abs_url, link_text))

        if not doc_links:
            return None

        assets = []
        for doc_url, link_text in doc_links:
            asset_type = _classify_doc(doc_url, link_text)
            date_str = meeting_date.isoformat()
            title = f"{BODY_NAME} {meeting_type} {asset_type.title()} — {date_str}"

            assets.append(MeetingAsset(
                org_slug=ORG_SLUG,
                body_name=BODY_NAME,
                place=PLACE,
                state=STATE,
                asset_type=asset_type,
                meeting_date=meeting_date,
                title=title[:120],
                url=doc_url,
                source_url=SOURCE_URL,
            ))

        return assets or None

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


# ------------------------------------------------------------------
# Parsers
# ------------------------------------------------------------------

def _extract_meeting_date(text: str) -> Optional[date]:
    """Parse 'November 14, 2022' or 'Mar 09 2026' style dates from page text."""
    # "Month DD, YYYY" or "Month DD YYYY"
    months_pattern = "|".join(k.capitalize() for k in set(_MONTH_MAP) if len(k) > 3)
    m = re.search(
        rf"\b({months_pattern})\s+(\d{{1,2}}),?\s+(\d{{4}})\b",
        text,
        re.IGNORECASE,
    )
    if m:
        month = _MONTH_MAP.get(m.group(1).lower())
        if month:
            return _make_date(int(m.group(3)), month, int(m.group(2)))

    # Short form: "Mar 09 2026"
    m = re.search(
        r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\s+(\d{1,2})\s+(\d{4})\b",
        text,
        re.IGNORECASE,
    )
    if m:
        month = _MONTH_MAP.get(m.group(1).lower())
        if month:
            return _make_date(int(m.group(3)), month, int(m.group(2)))

    return None


def _extract_meeting_type(text: str) -> str:
    t = text.lower()
    for keyword, label in _MEETING_TYPES.items():
        if keyword in t:
            return label
    return "Board Meeting"


def _classify_doc(url: str, link_text: str) -> str:
    combined = (url + " " + link_text).lower()
    if "minute" in combined or "min " in combined:
        return "minutes"
    if "agenda" in combined:
        return "agenda"
    if "packet" in combined:
        return "packet"
    # DOCX files on this platform are almost always minutes
    if ".docx" in combined:
        return "minutes"
    return "document"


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
    with GodfreyLeePublicSchoolsScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        for a in sorted(assets, key=lambda x: x.meeting_date or date.min, reverse=True)[:15]:
            print(f"  {a.meeting_date}  {a.asset_type:8s}  {a.title[:80]}")
