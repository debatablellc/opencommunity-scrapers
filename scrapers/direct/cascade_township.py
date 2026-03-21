"""
scrapers/direct/cascade_township.py
-------------------------------------
Direct scraper for Cascade Charter Township, Michigan.

Uses MuniCMS (Municode) site with a clean URL structure:
  https://www.cascadetwp.com/government/meetings/{board-slug}/{year}

Documents are served as:
  /getattachment/{uuid}/{YYMMDD}.aspx   → resolves to PDF

Boards scraped (from /government/meetings nav):
  township-board, planning-commission, zoning-board-of-appeals,
  downtown-development-authority, brownfield-redevelopment-authority,
  election-commission, parks-committee, transportation-committee,
  pfas-committee, village-design-review-committee
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from normalize.schema import MeetingAsset

log = logging.getLogger(__name__)

BASE_URL = "https://www.cascadetwp.com"
MEETINGS_NAV = f"{BASE_URL}/government/meetings"
ORG_SLUG = "cascade-township-mi"
PLACE = "Cascade Township"
STATE = "mi"
HEADERS = {"User-Agent": "debatable-data/0.1 (civic data project)"}

# Board slug → display name
# Discovered from /government/meetings nav links
_BOARDS: dict[str, str] = {
    "township-board":                    "Cascade Township Board of Trustees",
    "planning-commission":               "Cascade Township Planning Commission",
    "zoning-board-of-appeals":          "Cascade Township Zoning Board of Appeals",
    "downtown-development-authority":   "Cascade Township Downtown Development Authority",
    "brownfield-redevelopment-authority": "Cascade Township Brownfield Redevelopment Authority",
    "election-commission":              "Cascade Township Election Commission",
    "parks-committee":                  "Cascade Township Parks Committee",
    "transportation-committee":         "Cascade Township Transportation Committee",
    "pfas-committee":                   "Cascade Township PFAS Citizens Committee",
    "village-design-review-committee":  "Cascade Township Village Design Review Committee",
}

# /getattachment/{uuid}/{YYMMDD}.aspx  (date code is 6-digit YYMMDD)
_DATE_CODE_RE = re.compile(r"/(\d{6})\.aspx", re.IGNORECASE)

# Known document type keywords in link text
_AGENDA_KW = ("agenda",)
_MINUTES_KW = ("minutes", "draft minutes")
_PACKET_KW  = ("packet", "add. doc", "additional")


class CascadeTownshipScraper:
    def __init__(self, timeout: int = 30):
        self._client = httpx.Client(
            timeout=timeout, follow_redirects=True, headers=HEADERS
        )

    def scrape(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[MeetingAsset]:
        current_year = datetime.today().year
        years = [current_year, current_year - 1]

        assets: list[MeetingAsset] = []
        for board_slug, body_name in _BOARDS.items():
            for year in years:
                url = f"{MEETINGS_NAV}/{board_slug}/{year}"
                soup = self._get(url)
                if soup is None:
                    continue
                assets.extend(self._parse_board_page(soup, body_name, url))

        start = _parse_date(start_date) if start_date else None
        end = _parse_date(end_date) if end_date else None
        if start or end:
            assets = [
                a for a in assets
                if a.meeting_date is None
                or (not start or a.meeting_date >= start)
                and (not end or a.meeting_date <= end)
            ]

        # Deduplicate by URL
        seen: set[str] = set()
        deduped = []
        for a in assets:
            if a.url not in seen:
                seen.add(a.url)
                deduped.append(a)

        log.info("Cascade Township found %d assets", len(deduped))
        return deduped

    # ------------------------------------------------------------------

    def _parse_board_page(
        self, soup: BeautifulSoup, body_name: str, page_url: str
    ) -> list[MeetingAsset]:
        assets = []
        for link in soup.find_all("a", href=True):
            href = link["href"].strip()
            if "getattachment" not in href.lower():
                continue
            link_text = link.get_text(strip=True)
            asset_type = _classify(link_text)
            meeting_date = _date_from_href(href)
            abs_url = urljoin(BASE_URL, href)
            date_str = meeting_date.isoformat() if meeting_date else ""
            title = f"{body_name} {asset_type.title()} {date_str}".strip()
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
        return assets

    # ------------------------------------------------------------------

    def _get(self, url: str) -> Optional[BeautifulSoup]:
        try:
            resp = self._client.get(url)
            if resp.status_code == 404:
                return None          # year page not yet created
            resp.raise_for_status()
            return BeautifulSoup(resp.text, "html.parser")
        except Exception as exc:
            log.warning("Cascade Township: failed %s: %s", url, exc)
            return None

    def close(self):
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _classify(text: str) -> str:
    t = text.lower()
    if any(kw in t for kw in _MINUTES_KW):
        return "minutes"
    if any(kw in t for kw in _PACKET_KW):
        return "packet"
    if any(kw in t for kw in _AGENDA_KW):
        return "agenda"
    return "agenda"


def _date_from_href(href: str) -> Optional[date]:
    """Parse date from /getattachment/{uuid}/{YYMMDD}.aspx URLs."""
    m = _DATE_CODE_RE.search(href)
    if not m:
        return None
    code = m.group(1)   # YYMMDD
    yy, mm, dd = int(code[0:2]), int(code[2:4]), int(code[4:6])
    year = 2000 + yy
    try:
        return date(year, mm, dd)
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
    import json
    logging.basicConfig(level=logging.INFO)
    with CascadeTownshipScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        for a in assets[:5]:
            print(json.dumps(a.to_dict(), default=str))
