"""
scrapers/direct/grand_rapids_township.py
------------------------------------------
Direct scraper for Grand Rapids Charter Township, Michigan.

Uses Revize CMS. Documents served from the township's own domain
(not a Revize CDN subdomain). Three listing pages for three bodies;
Planning Commission and ZBA pages are currently 404 and are skipped
gracefully — they will become active when the township publishes them.

Base:         https://www.grandrapidstwp.org
Document URL: https://www.grandrapidstwp.org/document_center/{filename}

The `?t=TIMESTAMP` cache-busting query parameter is stripped from URLs.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import unquote, urljoin

import httpx
from bs4 import BeautifulSoup

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

BASE_URL = "https://www.grandrapidstwp.org"
ORG_SLUG = "grand-rapids-township-mi"
PLACE    = "Grand Rapids Charter Township"
STATE    = "mi"
HEADERS  = {"User-Agent": "debatable-data/0.1 (civic data project)"}

# (listing_url, body_name) — skipped gracefully on 404
_PAGES = [
    (
        f"{BASE_URL}/government/agendas_and_minutes/township_board.php",
        "Grand Rapids Charter Township Board of Trustees",
    ),
    (
        f"{BASE_URL}/government/agendas_and_minutes/planning_commission.php",
        "Grand Rapids Charter Township Planning Commission",
    ),
    (
        f"{BASE_URL}/government/agendas_and_minutes/zoning_board_of_appeals.php",
        "Grand Rapids Charter Township Zoning Board of Appeals",
    ),
]


class GrandRapidsTownshipScraper:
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
        assets: list[MeetingAsset] = []
        seen:   set[str] = set()

        for page_url, body_name in _PAGES:
            try:
                resp = self._client.get(page_url)
                if resp.status_code == 404:
                    log.debug("Grand Rapids Township: %s not yet published (404)", page_url)
                    continue
                resp.raise_for_status()
            except Exception as exc:
                log.warning("Grand Rapids Township: failed %s: %s", page_url, exc)
                continue

            soup = BeautifulSoup(resp.text, "html.parser")
            for link in soup.find_all("a", href=True):
                href = link["href"].strip()
                # Strip cache-busting query param
                path = href.split("?")[0]
                if not path.lower().endswith(".pdf"):
                    continue

                abs_url = urljoin(BASE_URL, path)
                if abs_url in seen:
                    continue
                seen.add(abs_url)

                link_text    = link.get_text(strip=True)
                filename     = unquote(path.rsplit("/", 1)[-1])
                asset_type   = _classify(link_text, filename)
                meeting_date = _extract_date(link_text) or _extract_date(filename)

                date_str = meeting_date.isoformat() if meeting_date else ""
                title    = f"{body_name} {asset_type.title()}"
                if date_str:
                    title += f" — {date_str}"

                assets.append(MeetingAsset(
                    org_slug=ORG_SLUG,
                    body_name=body_name,
                    place=PLACE,
                    state=STATE,
                    asset_type=asset_type,
                    meeting_date=meeting_date,
                    title=title,
                    url=abs_url,
                    source_url=page_url,
                ))

        start = _parse_date(start_date) if start_date else None
        end   = _parse_date(end_date)   if end_date   else None
        if start or end:
            assets = [
                a for a in assets
                if a.meeting_date is None
                or (not start or a.meeting_date >= start)
                and (not end   or a.meeting_date <= end)
            ]

        log.info("Grand Rapids Township: %d unique assets", len(assets))
        return assets

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


def _classify(link_text: str, filename: str) -> str:
    t = (link_text + " " + filename).lower()
    if "minute" in t:
        return "minutes"
    if "packet" in t:
        return "packet"
    return "agenda"


_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
}

# Short month abbreviations used in GR Township filenames (e.g. "Feb 3.pdf")
_SHORT_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def _extract_date(text: str) -> Optional[date]:
    if not text:
        return None
    text = unquote(text).replace("_", " ")

    # Full month name + day + year  (e.g. "January 6, 2026", "January 6 2026")
    m = re.search(
        r"(January|February|March|April|May|June|July|August|"
        r"September|October|November|December)\s+(\d{1,2})[,.]?\s+(20\d{2})",
        text, re.IGNORECASE,
    )
    if m:
        try:
            return date(int(m.group(3)), _MONTHS[m.group(1).lower()], int(m.group(2)))
        except (ValueError, KeyError):
            pass

    # YYYY-M-D or YYYY-MM-DD  (e.g. "2026-1-6 Minutes")
    m = re.search(r"\b(20\d{2})[-.](\d{1,2})[-.](\d{1,2})\b", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass

    # M.D.YYYY  (e.g. "1.6.2026 Board Packet")
    m = re.search(r"\b(\d{1,2})\.(\d{1,2})\.(20\d{2})\b", text)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
        except ValueError:
            pass

    # MM-DD-YYYY
    m = re.search(r"\b(0?[1-9]|1[0-2])[-/](0?[1-9]|[12]\d|3[01])[-/](20\d{2})\b", text)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
        except ValueError:
            pass

    # Short month abbrev + day  (e.g. "Feb 3" — year unknown, return None)
    m = re.search(
        r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+(\d{1,2})\b",
        text, re.IGNORECASE,
    )
    if m:
        yr_m = re.search(r"\b(20\d{2})\b", text)
        if yr_m:
            try:
                return date(int(yr_m.group(1)), _SHORT_MONTHS[m.group(1).lower()], int(m.group(2)))
            except (ValueError, KeyError):
                pass

    return None


def _parse_date(raw: str) -> Optional[date]:
    if not raw:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except (ValueError, TypeError):
            continue
    return None


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with GrandRapidsTownshipScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        from collections import Counter
        for body, count in Counter(a.body_name for a in assets).most_common():
            dated = sum(1 for a in assets if a.body_name == body and a.meeting_date)
            print(f"  {count:3d} ({dated} dated)  {body}")
