"""
scrapers/platforms/html_board.py
---------------------------------
Generic "board page with PDF links" platform scraper.

Many small municipal websites publish board meeting documents as plain PDF
links on a static (or WordPress/Drupal) board-of-trustees page.  This
scraper handles that common pattern without needing a custom class per body.

Strategy:
  1. Fetch platform_url (the board/meeting documents page).
  2. Follow any board-related sub-pages one level deep on the same host.
  3. Collect all .pdf href links.
  4. Extract meeting date from: surrounding text → filename.
  5. Classify asset_type from filename + link text keywords.

Date filename patterns supported:
  M-D-YYYY      3-23-2026-Board-Agenda.pdf         (Allendale Twp style)
  MMDDYYYY      01132025-TB-Minutes.pdf             (Grand Haven Twp style)
  MMDDYY        031226-board-agenda.pdf             (Park Twp style)
  MM/DD/YY*     various                             (Grand Haven city)
  Month YYYY    March 2026 minutes.pdf              (Park Twp minutes)

Registry entry example:
  platform: html_board
  platform_url: "https://allendalemi.gov/board-of-trustees/"
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup, Tag

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

HEADERS = {"User-Agent": "opencommunity/0.1 (civic data project)"}

_SUBPAGE_KEYWORDS = re.compile(
    r"(minute|agenda|brief|notice|packet|board.?meet|boe|meeting|trustee|commissioner)",
    re.IGNORECASE,
)

_MONTH_MAP = {
    "january": 1, "jan": 1, "february": 2, "feb": 2,
    "march": 3, "mar": 3, "april": 4, "apr": 4,
    "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sept": 9, "sep": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}


class HtmlBoardScraper:
    """
    Scrapes any static HTML board-of-education/trustees page for PDF links.
    """

    def __init__(
        self,
        org_slug: str,
        body_name: str,
        place: str,
        platform_url: str,
        state: str = "mi",
        timeout: int = 30,
    ):
        self.org_slug     = org_slug
        self.body_name    = body_name
        self.place        = place
        self.platform_url = platform_url
        self.state        = state
        self._client      = httpx.Client(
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

        pdf_links: dict[str, str] = {}  # url → context_text
        pages_to_fetch = [self.platform_url]
        visited: set[str] = set()

        for page_url in pages_to_fetch:  # list grows as sub-pages are appended; capped below
            if len(visited) >= 12:
                break
            if page_url in visited:
                continue
            visited.add(page_url)

            html = self._fetch(page_url)
            if not html:
                continue
            soup = BeautifulSoup(html, "html.parser")

            # Collect all PDF links
            for a in soup.find_all("a", href=True):
                href: str = a["href"]
                if not href.lower().endswith(".pdf"):
                    continue
                abs_url = urljoin(page_url, href)
                if abs_url not in pdf_links:
                    pdf_links[abs_url] = _link_context(a)

            # Discover board-related sub-pages (first page only)
            if page_url == self.platform_url:
                base_host = urlparse(self.platform_url).netloc
                for a in soup.find_all("a", href=True):
                    href = a["href"]
                    sub = urljoin(self.platform_url, href)
                    if urlparse(sub).netloc != base_host:
                        continue
                    if sub in visited or sub == page_url:
                        continue
                    text = a.get_text(strip=True).lower()
                    path = urlparse(sub).path.lower()
                    if _SUBPAGE_KEYWORDS.search(text) or _SUBPAGE_KEYWORDS.search(path):
                        pages_to_fetch.append(sub)

        assets: list[MeetingAsset] = []
        seen: set[str] = set()

        for pdf_url, context in pdf_links.items():
            if pdf_url in seen:
                continue
            seen.add(pdf_url)

            fname = pdf_url.split("/")[-1].split("?")[0]
            # Also include path fragments for "Month YYYY" style detection
            path_context = pdf_url.replace("%20", " ").replace("+", " ")
            full_context = context + " " + path_context

            asset_type   = _classify(fname, context)
            meeting_date = _extract_date(full_context, fname)

            if meeting_date:
                if start and meeting_date < start:
                    continue
                if end and meeting_date > end:
                    continue

            title = context.strip() or f"{self.body_name} {asset_type.title()}"
            if meeting_date and meeting_date.isoformat() not in title:
                title += f" — {meeting_date.isoformat()}"

            assets.append(MeetingAsset(
                org_slug=self.org_slug,
                body_name=self.body_name,
                place=self.place,
                state=self.state,
                asset_type=asset_type,
                meeting_date=meeting_date,
                title=title[:120],
                url=pdf_url,
                source_url=self.platform_url,
            ))

        log.info("HtmlBoard [%s]: %d documents from %d pages",
                 self.org_slug, len(assets), len(visited))
        return assets

    def _fetch(self, url: str) -> Optional[str]:
        try:
            resp = self._client.get(url)
            resp.raise_for_status()
            return resp.text
        except Exception as exc:
            log.error("HtmlBoard [%s] %s: %s", self.org_slug, url, exc)
            return None

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


# ------------------------------------------------------------------
# Context / classification helpers
# ------------------------------------------------------------------

def _link_context(a: Tag) -> str:
    text = a.get_text(separator=" ", strip=True)
    if len(text) > 4:
        return text
    for parent in a.parents:
        if parent.name in ("li", "td", "th", "p", "div", "span"):
            t = parent.get_text(separator=" ", strip=True)
            if len(t) > 4:
                return t[:200]
        if parent.name in ("table", "ul", "ol", "section", "article", "main"):
            break
    return ""


def _classify(fname: str, context: str = "") -> str:
    text = (fname + " " + context).lower()
    if "packet" in text:
        return "packet"
    if "minute" in text or "mins" in text or "brief" in text:
        return "minutes"
    if "notice" in text or "public notice" in text:
        return "notice"
    if "agenda" in text:
        return "agenda"
    return "document"


# ------------------------------------------------------------------
# Date extraction — context text preferred, filename fallback
# ------------------------------------------------------------------

def _extract_date(context: str, fname: str) -> Optional[date]:
    d = _date_from_text(context)
    if d:
        return d
    return _date_from_filename(fname)


def _date_from_text(text: str) -> Optional[date]:
    if not text:
        return None
    # ISO
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if m:
        return _make_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    # "March 9, 2026"
    m = re.search(
        r"\b(January|February|March|April|May|June|July|August|September|October|November|December)"
        r"\s+(\d{1,2}),?\s+(\d{4})\b",
        text, re.IGNORECASE,
    )
    if m:
        month = _MONTH_MAP.get(m.group(1).lower())
        if month:
            return _make_date(int(m.group(3)), month, int(m.group(2)))
    return None


def _date_from_filename(fname: str) -> Optional[date]:
    """
    Parse dates from common municipal filename patterns.

    M-D-YYYY:   3-23-2026-Board-Agenda.pdf      → 2026-03-23
    MMDDYYYY:   01132025-TB-Minutes.pdf          → 2025-01-13
    MMDDYY:     031226-board-agenda.pdf          → 2026-03-12
    Month YYYY: March 2026 minutes.pdf           → 2026-03-01 (day=1)
    Agenda - M-D-YYYY: Agenda - 3-13-2025.pdf   → 2025-03-13
    """
    # Decode URL encoding
    name = fname.replace("%20", " ").replace("+", " ").lower()
    name = re.sub(r"\.pdf$", "", name, flags=re.IGNORECASE)

    # M-D-YYYY at start (or after label): "3-23-2026" or "agenda - 3-13-2025"
    m = re.search(r"(?:^|[-_ ])(\d{1,2})-(\d{1,2})-(\d{4})\b", name)
    if m:
        mo, day, yr = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= day <= 31:
            return _make_date(yr, mo, day)

    # MMDDYYYY (8-digit, no separators): 01132025
    m = re.match(r"^(\d{2})(\d{2})(\d{4})", name)
    if m:
        mo, day, yr = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= day <= 31 and yr >= 2000:
            return _make_date(yr, mo, day)

    # MMDDYY (6-digit, no separators): 031226
    m = re.match(r"^(\d{2})(\d{2})(\d{2})\b", name)
    if m:
        mo, day, yr = int(m.group(1)), int(m.group(2)), int(m.group(3))
        yr = 2000 + yr if yr < 50 else 1900 + yr
        if 1 <= mo <= 12 and 1 <= day <= 31:
            return _make_date(yr, mo, day)

    # "Month YYYY" in name or path: "march 2026 minutes" → 2026-03-01
    months_pat = "|".join(_MONTH_MAP.keys())
    m = re.search(rf"\b({months_pat})\s+(\d{{4}})\b", name)
    if m:
        month = _MONTH_MAP[m.group(1)]
        yr    = int(m.group(2))
        return _make_date(yr, month, 1)

    # MM.DD.YY or MM.DD.YYYY
    m = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{2,4})", name)
    if m:
        mo, day, yr = int(m.group(1)), int(m.group(2)), int(m.group(3))
        yr = _expand_year(yr)
        return _make_date(yr, mo, day)

    return None


def _expand_year(y: int) -> int:
    if y < 100:
        return 2000 + y if y < 50 else 1900 + y
    return y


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
    import sys
    logging.basicConfig(level=logging.INFO)
    slug = sys.argv[1] if len(sys.argv) > 1 else "allendale-township-mi"
    url  = sys.argv[2] if len(sys.argv) > 2 else "https://allendalemi.gov/board-of-trustees/"
    with HtmlBoardScraper(
        org_slug=slug,
        body_name="Board of Trustees",
        place=slug,
        platform_url=url,
    ) as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        for a in sorted(assets, key=lambda x: x.meeting_date or date.min, reverse=True)[:15]:
            print(f"  {a.meeting_date}  {a.asset_type:8s}  {a.title[:80]}")
