"""
scrapers/platforms/boarddocs.py
---------------------------------
Platform scraper for BoardDocs Pro (Diligent).

BoardDocs is a Lotus Domino SPA. Document attachments require an authenticated
session and are not publicly accessible. What IS public:

  1. Meeting list — BD-GETMeetingsListForSEO returns a JSON array of all
     publicly-visible meetings (typically 2–4 years of history):
       [{"Name": "...", "Description": "...", "Unique": "ABCD1234", "Date": "2026-03-09T00:00:00Z"}, ...]

  2. Committee ID — embedded in the public page HTML as a committee-trigger link:
       <a class="committee-trigger" committeeid="CGWUE37BA2D2">Board of Education</a>

Strategy: emit one MeetingAsset per meeting, pointing to the public BoardDocs
meeting page (Public?open&id={unique}). The URL gives users direct access to
the interactive agenda viewer.

URL pattern:
  Public page:  https://go.boarddocs.com/{board_code}/Board.nsf/Public
  Meeting page: https://go.boarddocs.com/{board_code}/Board.nsf/Public?open&id={unique}
  SEO endpoint: https://go.boarddocs.com/{board_code}/Board.nsf/BD-GETMeetingsListForSEO?open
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

BOARDDOCS_BASE = "https://go.boarddocs.com"
HEADERS        = {"User-Agent": "debatable-data/0.1 (civic data project)"}


class BoardDocsScraper:
    """
    Scrapes BoardDocs Pro public meeting lists.

    Usage:
        scraper = BoardDocsScraper(
            org_slug="thornapple-kellogg-schools-mi",
            body_name="Thornapple Kellogg Schools Board of Education",
            place="Thornapple Kellogg",
            board_code="mi/thor",
        )
        assets = scraper.scrape()

    Parameters:
        board_code  — the path segment after go.boarddocs.com/
                      e.g. "mi/thor" for go.boarddocs.com/mi/thor/Board.nsf
    """

    def __init__(
        self,
        org_slug: str,
        body_name: str,
        place: str,
        board_code: str,
        state: str = "mi",
        timeout: int = 30,
    ):
        self.org_slug   = org_slug
        self.body_name  = body_name
        self.place      = place
        self.state      = state
        self.board_code = board_code.strip("/")
        self.base_url   = f"{BOARDDOCS_BASE}/{self.board_code}/Board.nsf"
        self._client    = httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers=HEADERS,
        )

    def scrape(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[MeetingAsset]:
        meetings = self._fetch_meetings()
        if not meetings:
            return []

        start = _parse_date(start_date) if start_date else None
        end   = _parse_date(end_date)   if end_date   else None

        assets: list[MeetingAsset] = []
        for m in meetings:
            meeting_date = _parse_iso_date(m.get("Date", ""))
            unique       = m.get("Unique", "")
            name         = m.get("Name", self.body_name)

            if start and meeting_date and meeting_date < start:
                continue
            if end and meeting_date and meeting_date > end:
                continue

            url = f"{self.base_url}/Public?open&id={unique}" if unique else self.base_url + "/Public"
            date_str = meeting_date.isoformat() if meeting_date else ""
            title    = f"{self.body_name} — {name}"
            if date_str:
                title += f" — {date_str}"

            assets.append(MeetingAsset(
                org_slug=self.org_slug,
                body_name=self.body_name,
                place=self.place,
                state=self.state,
                asset_type="agenda",
                meeting_date=meeting_date,
                title=title,
                url=url,
                source_url=self.base_url + "/Public",
            ))

        log.info("BoardDocs [%s]: %d meetings", self.board_code, len(assets))
        return assets

    def _fetch_meetings(self) -> list[dict]:
        seo_url = f"{self.base_url}/BD-GETMeetingsListForSEO?open"
        try:
            resp = self._client.get(seo_url)
            resp.raise_for_status()
            data = resp.json()
            if isinstance(data, list):
                return data
            log.warning("BoardDocs [%s]: unexpected SEO response type %s", self.board_code, type(data))
            return []
        except Exception as exc:
            log.error("BoardDocs [%s]: failed to fetch meetings: %s", self.board_code, exc)
            return []

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


def _parse_iso_date(raw: str) -> Optional[date]:
    """Parse ISO-8601 date string like '2026-03-09T00:00:00Z'."""
    if not raw:
        return None
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", raw)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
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


def _extract_board_code(platform_url: str) -> str:
    """
    Extract board_code from a full BoardDocs URL.

    e.g. 'https://go.boarddocs.com/mi/thor/Board.nsf/Public' → 'mi/thor'
    """
    m = re.search(r"go\.boarddocs\.com/([^/]+/[^/]+)/Board\.nsf", platform_url)
    return m.group(1) if m else ""


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with BoardDocsScraper(
        org_slug="thornapple-kellogg-schools-mi",
        body_name="Thornapple Kellogg Schools Board of Education",
        place="Thornapple Kellogg",
        board_code="mi/thor",
    ) as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        for a in assets[:5]:
            print(f"  {a.meeting_date}  {a.title[:70]}")
