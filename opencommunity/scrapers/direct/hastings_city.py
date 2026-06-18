"""
scrapers/direct/hastings_city.py
---------------------------------
Direct scraper for City of Hastings, Michigan.
Hastings City runs a WordPress site with the Bluefire theme.
Each board has its own page under /boards/<board-slug>.
Documents (agendas, minutes) are posted as PDF links on those pages
and also collected in the Document Center.

Boards covered:
    /boards/city-council
    /boards/planning-commission
    /boards/zoning-board-of-appeals
    /boards/downtown-development-authority-dda
    /boards/joint-planning-commission
    /boards/library-board
    /boards/bra
    /boards/city-county-airport-authority
    /boards/nature-area-board
    /boards/hastings-parks-committee
    /boards/riverside-cemetery-preservation-advisory-board

WordPress REST API fallback:
    /wp-json/wp/v2/posts?categories=<agenda_cat_id>&per_page=50

Usage:
    from opencommunity.scrapers.direct.hastings_city import HastingsCityScraper
    assets = HastingsCityScraper().scrape()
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

BASE_URL = "https://www.hastingsmi.gov"
STATE = "mi"
ORG_SLUG = "hastings-city-mi"
PLACE = "Hastings"

HEADERS = {"User-Agent": "debatable-data/0.1 (civic data project)"}

# All known board pages — extend this list as new boards are added
BOARD_PAGES = [
    ("City Council",                             "/boards/city-council"),
    ("Hastings Planning Commission",             "/boards/planning-commission"),
    ("Hastings Zoning Board of Appeals",         "/boards/zoning-board-of-appeals"),
    ("Hastings Downtown Development Authority",  "/boards/downtown-development-authority-dda"),
    ("Hastings Joint Planning Commission",       "/boards/joint-planning-commission"),
    ("Hastings Library Board",                   "/boards/library-board"),
    ("Hastings Brownfield Redevelopment Authority", "/boards/bra"),
    ("Hastings City/County Airport Authority",   "/boards/city-county-airport-authority"),
    ("Hastings Nature Area Board",               "/boards/nature-area-board"),
    ("Hastings Parks Committee",                 "/boards/hastings-parks-committee"),
    ("Hastings Riverside Cemetery Board",        "/boards/riverside-cemetery-preservation-advisory-board"),
    ("Hastings Board of Review",                 "/boards/board-of-review"),
]

# WordPress REST API — public notices category typically contains meeting notices
WP_API_NOTICES = f"{BASE_URL}/wp-json/wp/v2/posts?categories=public_notice&per_page=50"


class HastingsCityScraper:
    """
    Scrapes all City of Hastings board pages for agenda/minutes PDFs.
    Also tries the WordPress REST API for public notice posts.
    """

    def __init__(self, timeout: int = 30):
        self._client = httpx.Client(timeout=timeout, follow_redirects=True, headers=HEADERS)

    def scrape(self, start_date: Optional[str] = None, end_date: Optional[str] = None) -> list:
        assets = []

        # 1. Scrape every known board page
        for board_name, path in BOARD_PAGES:
            assets.extend(self._scrape_board_page(board_name, f"{BASE_URL}{path}"))

        # 2. Try WordPress REST API for public notices / agendas posted as blog posts
        assets.extend(self._scrape_wp_api())

        # Deduplicate
        seen = set()
        unique = []
        for a in assets:
            key = a.url or a.title
            if key and key not in seen:
                seen.add(key)
                unique.append(a)

        # Date filter
        start = _parse_date(start_date) if start_date else None
        end = _parse_date(end_date) if end_date else None
        if start or end:
            unique = [
                a for a in unique
                if a.meeting_date is None
                or (not start or a.meeting_date >= start)
                and (not end or a.meeting_date <= end)
            ]

        log.info("Hastings City found %d assets", len(unique))
        return unique

    # ------------------------------------------------------------------

    def _scrape_board_page(self, board_name: str, url: str) -> list:
        soup = self._get(url)
        if soup is None:
            return []
        assets = []
        for link in soup.find_all("a", href=True):
            href = link["href"].strip()
            if not _is_document_link(href):
                continue
            text = link.get_text(strip=True)
            asset_type = _classify(text, href)
            meeting_date = _extract_date(text) or _extract_date(href)
            assets.append(MeetingAsset(
                org_slug=ORG_SLUG, body_name=board_name, place=PLACE, state=STATE,
                asset_type=asset_type, meeting_date=meeting_date,
                title=text or f"{board_name} {asset_type.title()}",
                url=_abs(href), source_url=url,
            ))
        return assets

    def _scrape_wp_api(self) -> list:
        """
        Use the WordPress JSON API to find posts in the public_notice category.
        Each post may embed links to agenda/minutes PDFs in its content.
        """
        assets = []
        try:
            # First get category ID for 'public_notice'
            cat_resp = self._client.get(f"{BASE_URL}/wp-json/wp/v2/categories?slug=public_notice")
            if cat_resp.status_code != 200:
                return []
            cats = cat_resp.json()
            if not cats:
                return []
            cat_id = cats[0]["id"]

            posts_resp = self._client.get(
                f"{BASE_URL}/wp-json/wp/v2/posts",
                params={"categories": cat_id, "per_page": 50, "orderby": "date", "order": "desc"},
            )
            posts_resp.raise_for_status()
            for post in posts_resp.json():
                post_date = _parse_date(post.get("date", "")[:10])
                title = BeautifulSoup(post.get("title", {}).get("rendered", ""), "html.parser").get_text()
                content_html = post.get("content", {}).get("rendered", "")
                content_soup = BeautifulSoup(content_html, "html.parser")
                # Extract any PDF/doc links embedded in the post
                post_assets_added = False
                for link in content_soup.find_all("a", href=True):
                    href = link["href"].strip()
                    if _is_document_link(href):
                        link_text = link.get_text(strip=True)
                        assets.append(MeetingAsset(
                            org_slug=ORG_SLUG, body_name="City of Hastings",
                            place=PLACE, state=STATE,
                            asset_type=_classify(link_text or title, href),
                            meeting_date=_extract_date(title) or post_date,
                            title=link_text or title,
                            url=_abs(href),
                            source_url=post.get("link", WP_API_NOTICES),
                        ))
                        post_assets_added = True
                # If the post itself is a notice (no embedded docs), record the post URL
                if not post_assets_added and title:
                    assets.append(MeetingAsset(
                        org_slug=ORG_SLUG, body_name="City of Hastings",
                        place=PLACE, state=STATE,
                        asset_type="notice",
                        meeting_date=_extract_date(title) or post_date,
                        title=title,
                        url=post.get("link", ""),
                        source_url=WP_API_NOTICES,
                    ))
        except Exception as exc:
            log.warning("Hastings City WP API error: %s", exc)
        return assets

    # ------------------------------------------------------------------

    def _get(self, url: str) -> Optional[BeautifulSoup]:
        try:
            resp = self._client.get(url)
            resp.raise_for_status()
            return BeautifulSoup(resp.text, "html.parser")
        except Exception as exc:
            log.warning("Hastings City: failed %s: %s", url, exc)
            return None

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


# ------------------------------------------------------------------
# Shared helpers
# ------------------------------------------------------------------

def _is_document_link(href: str) -> bool:
    lowered = href.lower()
    return (
        any(lowered.endswith(ext) for ext in [".pdf", ".doc", ".docx"])
        or "wp-content/uploads" in lowered
    )


def _classify(text: str, href: str) -> str:
    combined = (text + " " + href).lower()
    if "minute" in combined:
        return "minutes"
    if "agenda" in combined or "packet" in combined:
        return "agenda"
    if "notice" in combined:
        return "notice"
    return "document"


def _extract_date(text: str) -> Optional[date]:
    if not text:
        return None

    # Hastings City WordPress uploads use "Agenda 2026 03 23" (YYYY MM DD with spaces)
    m = re.search(r"\b(\d{4})\s+(\d{2})\s+(\d{2})\b", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass

    # Some filenames use MMDDYYYY with no separator: "03022026 PC Digital Packet"
    m = re.search(r"(?<!\d)(\d{2})(\d{2})(20\d{2})(?!\d)", text)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
        except ValueError:
            pass

    patterns = [
        r"(\d{1,2}[-/]\d{1,2}[-/]\d{2,4})",
        r"(\d{4}-\d{2}-\d{2})",
        r"(January|February|March|April|May|June|July|August|September|"
        r"October|November|December)\s+\d{1,2},?\s+\d{4}",
    ]
    for pattern in patterns:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            return _parse_date(m.group(0))
    return None


def _parse_date(raw: str) -> Optional[date]:
    if not raw:
        return None
    raw = raw.strip().replace("-", "/")
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%Y/%m/%d", "%B %d %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except (ValueError, TypeError):
            continue
    return None


def _abs(href: str) -> str:
    if href.startswith("http"):
        return href
    if href.startswith("/"):
        return BASE_URL + href
    return BASE_URL + "/" + href.lstrip("/")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with HastingsCityScraper() as s:
        assets = s.scrape()
        for a in assets[:10]:
            print(a.to_dict())
        print(f"\nTotal: {len(assets)}")
