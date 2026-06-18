"""
scrapers/platforms/boardbook.py
---------------------------------
Platform scraper for BoardBook Premier (Sparq Data).

The public listing page for an organization contains all meetings
in a simple HTML table — no JS rendering required.

URL pattern: https://meetings.boardbook.org/public/Organization/{org_id}

Each table row contains:
  - Date string (e.g. "March 9, 2026 at 6:30 PM - Regular Meeting...")
  - Links in the form /Public/Agenda/{org_id}?meeting={meeting_id}
                  and /Public/Minutes/{org_id}?meeting={meeting_id}

Document base: https://meetings.boardbook.org
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Optional

import httpx
from bs4 import BeautifulSoup

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

BOARDBOOK_BASE = "https://meetings.boardbook.org"
HEADERS        = {"User-Agent": "debatable-data/0.1 (civic data project)"}

_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
}


class BoardBookScraper:
    """
    Scrapes BoardBook Premier public organization pages.

    Usage:
        scraper = BoardBookScraper(
            org_slug="forest-hills-public-schools-mi",
            body_name="Forest Hills Public Schools Board of Education",
            place="Forest Hills",
            org_id=691,
        )
        assets = scraper.scrape()
    """

    def __init__(
        self,
        org_slug: str,
        body_name: str,
        place: str,
        org_id: int,
        state: str = "mi",
        timeout: int = 30,
    ):
        self.org_slug  = org_slug
        self.body_name = body_name
        self.place     = place
        self.state     = state
        self.org_id    = org_id
        self.source_url = f"{BOARDBOOK_BASE}/public/Organization/{org_id}"
        self._client   = httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers=HEADERS,
        )

    def scrape(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[MeetingAsset]:
        try:
            resp = self._client.get(self.source_url)
            resp.raise_for_status()
        except Exception as exc:
            log.error("BoardBook [%d]: failed to fetch: %s", self.org_id, exc)
            return []

        soup   = BeautifulSoup(resp.text, "html.parser")
        assets = []
        seen:  set[str] = set()

        for tr in soup.find_all("tr"):
            row_text = tr.get_text(" ", strip=True)

            # Parse date from row text (e.g. "March 9, 2026 at 6:30 PM - ...")
            meeting_date = _extract_date(row_text)

            # Find Agenda and Minutes links in the row
            for a_tag in tr.find_all("a", href=True):
                href = a_tag["href"]
                text = a_tag.get_text(strip=True).lower()

                if "/Public/Agenda/" in href:
                    asset_type = "agenda"
                elif "/Public/Minutes/" in href:
                    asset_type = "minutes"
                elif "/Public/PublicNotice/" in href:
                    asset_type = "document"
                else:
                    continue

                abs_url = BOARDBOOK_BASE + href if href.startswith("/") else href
                if abs_url in seen:
                    continue
                seen.add(abs_url)

                date_str = meeting_date.isoformat() if meeting_date else ""
                title    = f"{self.body_name} {asset_type.title()}"
                if date_str:
                    title += f" — {date_str}"

                assets.append(MeetingAsset(
                    org_slug=self.org_slug,
                    body_name=self.body_name,
                    place=self.place,
                    state=self.state,
                    asset_type=asset_type,
                    meeting_date=meeting_date,
                    title=title,
                    url=abs_url,
                    source_url=self.source_url,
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

        log.info("BoardBook [%d]: %d unique assets", self.org_id, len(assets))
        return assets

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


def _extract_date(text: str) -> Optional[date]:
    """Extract date from row text like 'March 9, 2026 at 6:30 PM - ...'"""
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
    with BoardBookScraper(
        org_slug="forest-hills-public-schools-mi",
        body_name="Forest Hills Public Schools Board of Education",
        place="Forest Hills",
        org_id=691,
    ) as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        from collections import Counter
        for atype, count in Counter(a.asset_type for a in assets).most_common():
            dated = sum(1 for a in assets if a.asset_type == atype and a.meeting_date)
            print(f"  {count:3d} ({dated} dated)  {atype}")
