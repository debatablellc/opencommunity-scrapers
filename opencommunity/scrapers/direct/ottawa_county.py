"""
scrapers/direct/ottawa_county.py
---------------------------------
Direct scraper for Ottawa County Board of Commissioners, Michigan.

Ottawa County uses a custom WordPress site at boards.miottawa.org.
All documents for the Board of Commissioners are linked from:
  https://boards.miottawa.org/board/board-of-commissioners/

Document filenames encode date and type:
  Agendas:  MMDDYYYY-BOC-Agenda.pdf
  Packets:  MMDDYYYY-BOC-Agenda-Packet[-N].pdf
  Minutes:  BC{MMDDYY}[-N].pdf   (2-digit year)

All PDFs are hosted at:
  https://boards.miottawa.org/wp-content/uploads/...
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

BASE_URL    = "https://boards.miottawa.org"
SOURCE_URL  = f"{BASE_URL}/board/board-of-commissioners/"

ORG_SLUG    = "ottawa-county-mi"
PLACE       = "Ottawa County"
BODY_NAME   = "Ottawa County Board of Commissioners"
STATE       = "mi"

HEADERS = {"User-Agent": "debatable-data/0.1 (civic data project)"}

# MMDDYYYY-BOC-Agenda[-Packet[-N]].pdf
_AGENDA_RE = re.compile(
    r"^(\d{2})(\d{2})(\d{4})-BOC-(Agenda(?:-Packet)?(?:-\d+)?)\.pdf$",
    re.IGNORECASE,
)

# BC{MMDDYY}[-N].pdf  (minutes, 2-digit year)
_MINUTES_RE = re.compile(
    r"^BC(\d{2})(\d{2})(\d{2})(?:-\d+)?\.pdf$",
    re.IGNORECASE,
)


class OttawaCountyScraper:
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
            log.error("Ottawa County: failed to fetch listing page: %s", exc)
            return []

        soup   = BeautifulSoup(resp.text, "html.parser")
        assets: list[MeetingAsset] = []
        seen:   set[str] = set()

        for link in soup.find_all("a", href=True):
            href: str = link["href"]
            if not href.lower().endswith(".pdf"):
                continue
            abs_url = urljoin(BASE_URL, href)
            if abs_url in seen:
                continue
            seen.add(abs_url)

            fname = abs_url.split("/")[-1].split("?")[0]
            parsed = _parse_filename(fname)
            if parsed is None:
                continue

            asset_type, meeting_date = parsed
            date_str = meeting_date.isoformat() if meeting_date else ""
            title = f"{BODY_NAME} {asset_type.title()}"
            if date_str:
                title += f" \u2014 {date_str}"

            if meeting_date:
                if start and meeting_date < start:
                    continue
                if end and meeting_date > end:
                    continue

            assets.append(MeetingAsset(
                org_slug=ORG_SLUG,
                body_name=BODY_NAME,
                place=PLACE,
                state=STATE,
                asset_type=asset_type,
                meeting_date=meeting_date,
                title=title,
                url=abs_url,
                source_url=SOURCE_URL,
            ))

        log.info("Ottawa County: %d assets", len(assets))
        return assets

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


# ------------------------------------------------------------------
# Parsers
# ------------------------------------------------------------------

def _parse_filename(fname: str) -> Optional[tuple[str, Optional[date]]]:
    """Return (asset_type, meeting_date) or None if not a recognized pattern."""
    m = _AGENDA_RE.match(fname)
    if m:
        month, day, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        doc_part = m.group(4).lower()
        asset_type = "packet" if "packet" in doc_part else "agenda"
        meeting_date = _make_date(year, month, day)
        return asset_type, meeting_date

    m = _MINUTES_RE.match(fname)
    if m:
        month, day, year_2 = int(m.group(1)), int(m.group(2)), int(m.group(3))
        year = 2000 + year_2
        meeting_date = _make_date(year, month, day)
        return "minutes", meeting_date

    return None


def _make_date(year: int, month: int, day: int) -> Optional[date]:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _parse_date(raw: str) -> Optional[date]:
    if not raw:
        return None
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%B %d %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except (ValueError, TypeError):
            continue
    return None


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with OttawaCountyScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        for a in sorted(assets, key=lambda x: x.meeting_date or date.min, reverse=True)[:20]:
            print(f"  {a.meeting_date}  {a.asset_type:8s}  {a.title[:70]}")
