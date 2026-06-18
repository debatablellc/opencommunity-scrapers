"""
scrapers/direct/east_grand_rapids_public_schools.py
-----------------------------------------------------
Direct scraper for East Grand Rapids Public Schools Board of Education.

Source: https://www.egrps.org/district-information/board-of-education/board-agendas-and-minutes-archive

Page structure:
  Year-grouped listing (2022-2023 through present). Each meeting row contains
  a date string ("August 12, 2025 - 9:00 a.m.") followed by "agenda" and/or
  "minutes" links to Google Drive viewer URLs.

  Example:
    "August 12, 2025 - 9:00 a.m. — agenda • minutes"
    href: https://drive.google.com/file/d/{file_id}/view?usp=sharing

  Direct download URL:
    https://drive.google.com/uc?export=download&id={file_id}

Bodies: Board of Education (single body).
Archive: 2022–present (~110 meetings, 221 documents).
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

SOURCE_URL = (
    "https://www.egrps.org/district-information/board-of-education"
    "/board-agendas-and-minutes-archive"
)
HEADERS = {"User-Agent": "opencommunity/0.1 (civic data project)"}

_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
}
_DATE_RE = re.compile(
    r"(January|February|March|April|May|June|July|August|"
    r"September|October|November|December)"
    r"\s+(\d{1,2}),\s+(20\d{2})",
    re.IGNORECASE,
)
_FILE_ID_RE = re.compile(r"/d/([^/]+)/")


class EastGrandRapidsPublicSchoolsScraper:

    ORG_SLUG  = "east-grand-rapids-public-schools-mi"
    BODY_NAME = "East Grand Rapids Public Schools Board of Education"
    PLACE     = "East Grand Rapids"
    STATE     = "mi"

    def scrape(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[MeetingAsset]:
        start = _parse_date(start_date) if start_date else None
        end   = _parse_date(end_date)   if end_date   else None

        try:
            resp = httpx.get(SOURCE_URL, headers=HEADERS, timeout=20, follow_redirects=True)
            resp.raise_for_status()
        except Exception as exc:
            log.error("EGRPS: fetch failed: %s", exc)
            return []

        soup   = BeautifulSoup(resp.text, "html.parser")
        assets = []
        seen: set[str] = set()

        # Each meeting is represented as a text node with the date,
        # followed by sibling <a> links to Google Drive.
        for date_node in soup.find_all(string=_DATE_RE):
            raw_date = date_node.strip()
            meeting_date = _extract_date(raw_date)

            if meeting_date:
                if start and meeting_date < start:
                    continue
                if end and meeting_date > end:
                    continue

            # Collect all Google Drive links in the same parent block
            parent = date_node.parent
            for _ in range(3):
                drive_links = parent.find_all(
                    "a", href=lambda h: h and "drive.google.com" in h
                )
                if drive_links:
                    break
                parent = parent.parent

            for a in drive_links:
                href = a["href"]
                m = _FILE_ID_RE.search(href)
                if not m:
                    continue
                file_id  = m.group(1)
                dl_url   = f"https://drive.google.com/uc?export=download&id={file_id}"
                if dl_url in seen:
                    continue
                seen.add(dl_url)

                label      = a.get_text(strip=True).lower()
                asset_type = _classify(label)

                date_str = meeting_date.isoformat() if meeting_date else ""
                title    = f"{self.BODY_NAME} {asset_type.title()}"
                if date_str:
                    title += f" — {date_str}"

                assets.append(MeetingAsset(
                    org_slug=self.ORG_SLUG,
                    body_name=self.BODY_NAME,
                    place=self.PLACE,
                    state=self.STATE,
                    asset_type=asset_type,
                    meeting_date=meeting_date,
                    title=title,
                    url=dl_url,
                    source_url=SOURCE_URL,
                ))

        log.info("EGRPS: %d assets", len(assets))
        return assets


def _classify(label: str) -> str:
    if "minute" in label:
        return "minutes"
    if "packet" in label:
        return "packet"
    if "agenda" in label:
        return "agenda"
    return "document"


def _extract_date(text: str) -> Optional[date]:
    m = _DATE_RE.search(text)
    if m:
        try:
            return date(int(m.group(3)), _MONTHS[m.group(1).lower()], int(m.group(2)))
        except (ValueError, KeyError):
            pass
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
    s = EastGrandRapidsPublicSchoolsScraper()
    assets = s.scrape()
    print(f"\nTotal: {len(assets)}")
    for a in assets[:8]:
        print(f"  {a.meeting_date}  {a.asset_type:8}  {a.url[38:70]}")
