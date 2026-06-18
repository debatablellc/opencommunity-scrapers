"""
scrapers/platforms/foxbright.py
--------------------------------
Platform scraper for Foxbright CMS school district websites.

Foxbright powers many Michigan school district websites.  Board meeting
documents (agendas, minutes, packets) are hosted on a per-district CDN:
  https://{org}-cdn.fxbrt.com/downloads/{category}/{filename}.pdf

Strategy:
  1. Fetch platform_url (the board of education page).
  2. Collect all fxbrt.com CDN PDF links from that page.
  3. Follow any board-related sub-links (minutes, agendas, briefs, notices)
     one level deep on the same hostname, collect more CDN PDF links.
  4. Parse date from link / surrounding text (preferred) or filename (fallback).
  5. Classify asset_type from filename and link-text keywords.

Known Foxbright CDN subdomains:
  rockford-cdn.fxbrt.com        — Rockford Public Schools
  caledonia-cdn.fxbrt.com       — Caledonia Community Schools
  lowellschools-cdn.fxbrt.com   — Lowell Area Schools
  spartaschools-cdn.fxbrt.com   — Sparta Area Schools

Registry entry example:
  platform: foxbright
  platform_url: "https://www.rockfordschools.org/our-district/board-of-education/"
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

# Sub-page URL keyword filter (only follow these board-related sub-pages)
_SUBPAGE_KEYWORDS = re.compile(
    r"(minute|agenda|brief|notice|packet|board.?meet|boe|meeting)",
    re.IGNORECASE,
)

_MONTH_MAP = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sept": 9, "sep": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}


class FoxbrightScraper:
    """
    Scrapes Foxbright CMS board-of-education pages for meeting documents.

    All PDF links pointing to the district's fxbrt.com CDN are collected
    from the main board page and one level of board-related sub-pages.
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

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def scrape(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[MeetingAsset]:
        start = _parse_date(start_date) if start_date else None
        end   = _parse_date(end_date)   if end_date   else None

        pdf_links: dict[str, str] = {}   # cdn_url -> context_text

        # Fetch main board page + board-related sub-pages (1 level deep)
        pages_to_fetch = [self.platform_url]
        visited = set()

        for page_url in pages_to_fetch[:10]:   # hard cap: 10 pages
            if page_url in visited:
                continue
            visited.add(page_url)

            html = self._fetch_html(page_url)
            if not html:
                continue
            soup = BeautifulSoup(html, "html.parser")

            # Collect CDN PDF links from this page
            for link, context in _extract_cdn_links(soup):
                abs_link = urljoin(page_url, link)
                if abs_link not in pdf_links:
                    pdf_links[abs_link] = context

            # Discover board-related sub-pages on same host
            if page_url == self.platform_url:
                base_host = urlparse(self.platform_url).netloc
                for a in soup.find_all("a", href=True):
                    href: str = a["href"]
                    sub_url = urljoin(self.platform_url, href)
                    if urlparse(sub_url).netloc != base_host:
                        continue
                    if sub_url in visited:
                        continue
                    link_text = a.get_text(strip=True).lower()
                    url_path  = urlparse(sub_url).path.lower()
                    if _SUBPAGE_KEYWORDS.search(link_text) or _SUBPAGE_KEYWORDS.search(url_path):
                        pages_to_fetch.append(sub_url)

        # Build assets
        assets: list[MeetingAsset] = []
        seen_urls: set[str] = set()

        for pdf_url, context in pdf_links.items():
            if pdf_url in seen_urls:
                continue
            seen_urls.add(pdf_url)

            fname = pdf_url.split("/")[-1].split("?")[0]
            asset_type  = _classify(fname, context)
            meeting_date = _extract_date(context, fname)

            if meeting_date:
                if start and meeting_date < start:
                    continue
                if end and meeting_date > end:
                    continue

            title_text = context.strip() or f"{self.body_name} {asset_type.title()}"
            if meeting_date and meeting_date.isoformat() not in title_text:
                title_text += f" — {meeting_date.isoformat()}"

            assets.append(MeetingAsset(
                org_slug=self.org_slug,
                body_name=self.body_name,
                place=self.place,
                state=self.state,
                asset_type=asset_type,
                meeting_date=meeting_date,
                title=title_text[:120],
                url=pdf_url,
                source_url=self.platform_url,
            ))

        log.info("Foxbright [%s]: %d documents from %d pages",
                 self.org_slug, len(assets), len(visited))
        return assets

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _fetch_html(self, url: str) -> Optional[str]:
        try:
            resp = self._client.get(url)
            resp.raise_for_status()
            return resp.text
        except Exception as exc:
            log.error("Foxbright [%s] fetch %s: %s", self.org_slug, url, exc)
            return None

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


# ------------------------------------------------------------------
# HTML helpers
# ------------------------------------------------------------------

def _extract_cdn_links(soup: BeautifulSoup) -> list[tuple[str, str]]:
    """
    Return list of (href, context_text) for all fxbrt.com CDN PDF links.
    context_text is the best available human-readable label for the link
    (anchor text, parent list item text, or table row text).
    """
    results = []
    for a in soup.find_all("a", href=True):
        href: str = a["href"]
        if "fxbrt.com" not in href:
            continue
        if not href.lower().endswith(".pdf"):
            continue
        context = _link_context(a)
        results.append((href, context))
    return results


def _link_context(a: Tag) -> str:
    """Extract the best human-readable context for a PDF link."""
    # Try anchor text first
    text = a.get_text(separator=" ", strip=True)
    if len(text) > 4:
        return text

    # Walk up to find a meaningful parent: li, td, tr, p, div
    for parent in a.parents:
        if parent.name in ("li", "td", "th", "p", "div", "span"):
            t = parent.get_text(separator=" ", strip=True)
            if len(t) > 4:
                return t[:200]
        if parent.name in ("table", "ul", "ol", "section", "article"):
            break
    return ""


# ------------------------------------------------------------------
# Date extraction
# ------------------------------------------------------------------

def _extract_date(context: str, fname: str) -> Optional[date]:
    """Try context text first, fall back to filename."""
    d = _date_from_text(context)
    if d:
        return d
    return _date_from_filename(fname)


def _date_from_text(text: str) -> Optional[date]:
    """Parse dates like 'March 9, 2026' or '2026-03-09' from context text."""
    if not text:
        return None

    # ISO: 2026-03-09
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if m:
        return _make_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))

    # "March 9, 2026" or "March 9 2026"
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

    return None


def _date_from_filename(fname: str) -> Optional[date]:
    """
    Parse dates from common Foxbright filename patterns:
      MM.DD.YY   → 03.16.26
      MM-DD-YYYY → 9-22-2025
      MM-DD-YY   → 2-23-2026
      month_day_year → feb_9_2026, august_11_2025
      month_day (no year) → march_9_board_brief → skip (ambiguous)
    """
    name = fname.lower().replace(".pdf", "")

    # MM.DD.YY or MM.DD.YYYY
    m = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{2,4})", name)
    if m:
        month, day, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        year = _expand_year(year)
        return _make_date(year, month, day)

    # MM-DD-YYYY or MM-DD-YY (at start of name)
    m = re.match(r"^(\d{1,2})-(\d{1,2})-(\d{2,4})", name)
    if m:
        month, day, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        year = _expand_year(year)
        return _make_date(year, month, day)

    # month_day_year e.g. feb_9_2026, august_11_2025, march_9_2026
    months_pattern = "|".join(_MONTH_MAP.keys())
    m = re.search(
        rf"({months_pattern})_(\d{{1,2}})_(\d{{4}})",
        name,
    )
    if m:
        month = _MONTH_MAP[m.group(1)]
        day   = int(m.group(2))
        year  = int(m.group(3))
        return _make_date(year, month, day)

    # month_day_year where month comes after underscore: dec_8_2025
    m = re.search(
        rf"_({months_pattern})_(\d{{1,2}})_(\d{{4}})",
        "_" + name,
    )
    if m:
        month = _MONTH_MAP[m.group(1)]
        day   = int(m.group(2))
        year  = int(m.group(3))
        return _make_date(year, month, day)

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


# ------------------------------------------------------------------
# Classification
# ------------------------------------------------------------------

def _classify(fname: str, context: str = "") -> str:
    text = (fname + " " + context).lower()
    if "packet" in text:
        return "packet"
    if "minute" in text or "mins" in text or "final" in text or "brief" in text:
        return "minutes"
    if "notice" in text:
        return "notice"
    if "agenda" in text:
        return "agenda"
    return "document"


# ------------------------------------------------------------------
# Date string parser for scrape() parameters
# ------------------------------------------------------------------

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
    slug = sys.argv[1] if len(sys.argv) > 1 else "rockford-public-schools-mi"
    url  = sys.argv[2] if len(sys.argv) > 2 else "https://www.rockfordschools.org/our-district/board-of-education/"
    with FoxbrightScraper(
        org_slug=slug,
        body_name="Board of Education",
        place=slug,
        platform_url=url,
    ) as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        for a in sorted(assets, key=lambda x: x.meeting_date or date.min, reverse=True)[:15]:
            print(f"  {a.meeting_date}  {a.asset_type:8s}  {a.title[:80]}")
