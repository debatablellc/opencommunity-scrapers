"""
scrapers/direct/cascade_township.py
-------------------------------------
Direct scraper for Cascade Charter Township, Michigan.

Site migrated to MuniCMS v2 (Umbraco) in 2025/2026.

New URL structure:
  Agendas/minutes: /government/agendas-and-minutes/{board-slug}/{year}
  Documents:       /media/{hash}/{filename}.pdf

Date extraction handles three patterns in filenames:
  1. ISO prefix:   2026-05-18_pc_agenda.pdf   → 2026-05-18
  2. MMDDYYYY:     5132026-agenda-packet.pdf   → 2026-05-13
  3. _YYMMDD:      agenda_260311.pdf           → 2026-03-11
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

BASE_URL    = "https://www.cascadetwp.com"
AGENDAS_NAV = f"{BASE_URL}/government/agendas-and-minutes"
ORG_SLUG    = "cascade-township-mi"
PLACE       = "Cascade Township"
STATE       = "mi"
HEADERS     = {"User-Agent": "debatable-data/0.1 (civic data project)"}

# Board slug → display name  (new slugs as of 2025 site migration)
_BOARDS: dict[str, str] = {
    "board-of-trustees":               "Cascade Township Board of Trustees",
    "planning-commission":             "Cascade Township Planning Commission",
    "zoning-board-of-appeals":        "Cascade Township Zoning Board of Appeals",
    "downtown-development-authority":  "Cascade Township Downtown Development Authority",
    "brownfield-redevelopment-authority": "Cascade Township Brownfield Redevelopment Authority",
    "election-commission":             "Cascade Township Election Commission",
    "parks-committee":                 "Cascade Township Parks Committee",
    "transportation-committee":        "Cascade Township Transportation Committee",
    "pfas-citizens-committee":         "Cascade Township PFAS Citizens Committee",
    "village-design-review-committee": "Cascade Township Village Design Review Committee",
    "thornapple-river-sad-committee":  "Cascade Township Thornapple River SAD Committee",
}

# Document type keywords
_MINUTES_KW = ("minutes", "approved-minutes", "draft-minutes")
_PACKET_KW  = ("packet", "board-packet", "agenda-packet", "additionaldocs",
                "additional-docs", "add-doc")
_AGENDA_KW  = ("agenda", "draft-agenda")

# ── Date patterns ─────────────────────────────────────────────────────────────
# 1. ISO prefix: 2026-05-18_… or 2026-05-18-…
_ISO_PREFIX_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
# 2. MMDDYYYY anywhere in the name (no separator)
_MMDDYYYY_RE   = re.compile(r"(?<!\d)(\d{1,2})(\d{2})(\d{4})(?!\d)")
# 3. _YYMMDD suffix: agenda_260311.pdf
_YYMMDD_RE     = re.compile(r"_(\d{2})(\d{2})(\d{2})(?=\.\w+$|$)")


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
                url = f"{AGENDAS_NAV}/{board_slug}/{year}/"
                soup = self._get(url)
                if soup is None:
                    continue
                assets.extend(self._parse_board_page(soup, body_name, url))

        start = _parse_date(start_date) if start_date else None
        end   = _parse_date(end_date)   if end_date   else None
        if start or end:
            assets = [
                a for a in assets
                if a.meeting_date is None
                or ((not start or a.meeting_date >= start)
                    and (not end   or a.meeting_date <= end))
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
            # Only /media/*.pdf links
            if not (href.startswith("/media/") and href.lower().endswith(".pdf")):
                continue
            link_text  = link.get_text(strip=True)
            fname      = href.rsplit("/", 1)[-1].lower()
            asset_type = _classify(link_text, fname)
            meeting_date = _date_from_filename(fname)
            abs_url   = urljoin(BASE_URL, href)
            date_str  = meeting_date.isoformat() if meeting_date else ""
            title     = f"{body_name} {asset_type.title()} {date_str}".strip()
            assets.append(MeetingAsset(
                org_slug    = ORG_SLUG,
                body_name   = body_name,
                place       = PLACE,
                state       = STATE,
                asset_type  = asset_type,
                meeting_date = meeting_date,
                title       = title,
                url         = abs_url,
                source_url  = page_url,
            ))
        return assets

    # ------------------------------------------------------------------

    def _get(self, url: str) -> Optional[BeautifulSoup]:
        try:
            resp = self._client.get(url)
            if resp.status_code in (404, 410):
                return None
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

def _classify(link_text: str, fname: str) -> str:
    combined = (link_text + " " + fname).lower()
    if any(kw in combined for kw in _MINUTES_KW):
        return "minutes"
    if any(kw in combined for kw in _PACKET_KW):
        return "packet"
    return "agenda"


def _date_from_filename(fname: str) -> Optional[date]:
    """Try all three date patterns; return first match."""
    # Strip extension for cleaner matching
    base = fname.rsplit(".", 1)[0]

    # 1. ISO prefix: 2026-05-18
    m = _ISO_PREFIX_RE.search(base)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass

    # 2. _YYMMDD suffix: agenda_260311
    m = _YYMMDD_RE.search(base)
    if m:
        yy, mm, dd = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return date(2000 + yy, mm, dd)
        except ValueError:
            pass

    # 3. MMDDYYYY embedded: 5132026 or 04222026
    m = _MMDDYYYY_RE.search(base)
    if m:
        mo, dy, yr = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return date(yr, mo, dy)
        except ValueError:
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
    import json
    logging.basicConfig(level=logging.INFO)
    with CascadeTownshipScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        for a in assets[:10]:
            print(json.dumps(a.to_dict(), default=str))
