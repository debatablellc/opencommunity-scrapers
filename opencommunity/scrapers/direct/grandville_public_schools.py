"""
scrapers/direct/grandville_public_schools.py
---------------------------------------------
Direct scraper for Grandville Public Schools Board of Education.

Website: https://www.gpsbulldogs.org
Platform: Edlio CMS
PDFs: 4.files.edl.io (UUID-based)

Page scraped: https://www.gpsbulldogs.org/apps/pages/minutes

Link text format: "Jan. 5 2026 Organizational mtg. minutes"
                  "Feb. 11 2026 Special mtg. minutes"
                  "Jan. 20 2026 minutes"
Date pattern: abbreviated month with period, day, 4-digit year.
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

BASE_URL   = "https://www.gpsbulldogs.org"
SOURCE_URL = f"{BASE_URL}/apps/pages/minutes"

ORG_SLUG  = "grandville-public-schools-mi"
PLACE     = "Grandville"
BODY_NAME = "Grandville Public Schools Board of Education"
STATE     = "mi"

HEADERS = {"User-Agent": "opencommunity/0.1 (civic data project)"}

_MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4,
    "may": 5, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    # full names too
    "january": 1, "february": 2, "march": 3, "april": 4,
    "june": 6, "july": 7, "august": 8, "september": 9,
    "october": 10, "november": 11, "december": 12,
}


class GrandvillePublicSchoolsScraper:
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

        try:
            resp = self._client.get(SOURCE_URL)
            resp.raise_for_status()
        except Exception as exc:
            log.error("Grandville PS: fetch %s: %s", SOURCE_URL, exc)
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        assets: list[MeetingAsset] = []
        seen: set[str] = set()

        for a in soup.find_all("a", href=True):
            href: str = a["href"]
            if "4.files.edl.io" not in href:
                continue
            abs_url = urljoin(BASE_URL, href)
            if abs_url in seen:
                continue
            seen.add(abs_url)

            link_text    = a.get_text(separator=" ", strip=True)
            context      = link_text or _parent_text(a)
            meeting_date = _date_from_text(context)
            asset_type   = _classify(context)

            if meeting_date:
                if start and meeting_date < start:
                    continue
                if end and meeting_date > end:
                    continue

            title = context.strip() or f"{BODY_NAME} {asset_type.title()}"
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
                url=abs_url,
                source_url=SOURCE_URL,
            ))

        log.info("Grandville PS: %d documents", len(assets))
        return assets

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _parent_text(a: Tag) -> str:
    for parent in a.parents:
        if parent.name in ("li", "td", "th", "p", "div", "span"):
            t = parent.get_text(separator=" ", strip=True)
            if len(t) > 4:
                return t[:200]
        if parent.name in ("table", "ul", "ol", "section"):
            break
    return ""


def _classify(text: str) -> str:
    t = text.lower()
    if "packet" in t:
        return "packet"
    if "minute" in t or "mtg" in t:
        return "minutes"
    if "notice" in t:
        return "notice"
    if "agenda" in t:
        return "agenda"
    return "minutes"  # Edlio minutes page — default to minutes


def _date_from_text(text: str) -> Optional[date]:
    """
    Parse Edlio GPS link text formats:
      "Jan. 5 2026 Organizational mtg. minutes"   → Mon. D YYYY
      "Feb. 11 2026 Special mtg. minutes"         → Mon. DD YYYY
      "January 20, 2026 minutes"                  → Month DD, YYYY
    """
    if not text:
        return None

    # "Mon. D YYYY" or "Mon. DD YYYY" — abbreviated with period
    m = re.search(
        r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\.?\s+(\d{1,2})\s+(\d{4})\b",
        text,
        re.IGNORECASE,
    )
    if m:
        month = _MONTH_MAP.get(m.group(1).lower())
        if month:
            return _make_date(int(m.group(3)), month, int(m.group(2)))

    # "January 20, 2026"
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

    # ISO
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if m:
        return _make_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))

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
    with GrandvillePublicSchoolsScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        for a in sorted(assets, key=lambda x: x.meeting_date or date.min, reverse=True)[:15]:
            print(f"  {a.meeting_date}  {a.asset_type:8s}  {a.title[:80]}")
