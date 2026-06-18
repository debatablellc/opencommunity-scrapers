"""
scrapers/direct/barry_county.py
--------------------------------
Direct scraper for Barry County, Michigan.  Barry County uses the Revize CMS.
Meeting documents are embedded directly in the page HTML (accordion-style,
not JavaScript-loaded), so plain httpx + BeautifulSoup works fine.

Pages scraped:
  Landing page (links to all board sub-pages):
    /public_information/meeting_materials_and_records.php

  Board sub-pages (followed dynamically from the landing page):
    /departments_and_officials/officials/board_of_commissioners/meetings.php
    /public_information/planning_commission.php
    /public_information/parks_and_recreation_board.php
    /public_information/zoning_board_of_appeals.php
    /public_information/brownfield_redevelopment_authority.php
    /public_information/airport_commission.php

  Public notices (separate table: Date | Department | PDF link):
    /public_information/public_notices.php

URL resolution: each page has a <base href="…"> tag that always points to the
site root (e.g. https://www.barrycounty.org/meetings.php).  We use
urllib.parse.urljoin(base_href, rel_href) to resolve all relative links.

Document link recognition: strip the ?t=… cache-buster before checking the
file extension (.pdf / .doc / .docx).

Usage:
    from opencommunity.scrapers.direct.barry_county import BarryCountyScraper
    assets = BarryCountyScraper().scrape()
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import urljoin, urlparse, quote

import httpx
from bs4 import BeautifulSoup

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

BASE_URL             = "https://www.barrycounty.org"
MEETING_MATERIALS_URL = f"{BASE_URL}/public_information/meeting_materials_and_records.php"
PUBLIC_NOTICES_URL   = f"{BASE_URL}/public_information/public_notices.php"

ORG_SLUG = "barry-county-mi"
PLACE    = "Barry County"
STATE    = "mi"

HEADERS  = {"User-Agent": "debatable-data/0.1 (civic data project)"}


class BarryCountyScraper:
    """
    Scrapes Barry County for meeting documents across all boards and commissions.
    """

    def __init__(self, timeout: int = 30):
        self._client = httpx.Client(timeout=timeout, follow_redirects=True, headers=HEADERS)

    def scrape(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[MeetingAsset]:
        assets: list[MeetingAsset] = []
        assets.extend(self._scrape_board_pages())
        assets.extend(self._scrape_public_notices())

        # Deduplicate by URL
        seen: set[str] = set()
        unique: list[MeetingAsset] = []
        for a in assets:
            if a.url not in seen:
                seen.add(a.url)
                unique.append(a)

        # Date filter
        start = _parse_date(start_date) if start_date else None
        end   = _parse_date(end_date)   if end_date   else None
        if start or end:
            unique = [
                a for a in unique
                if a.meeting_date is None
                or (not start or a.meeting_date >= start)
                and (not end   or a.meeting_date <= end)
            ]

        log.info("Barry County: %d unique assets", len(unique))
        return unique

    # ------------------------------------------------------------------
    # Board pages (landing page + sub-pages)
    # ------------------------------------------------------------------

    def _scrape_board_pages(self) -> list[MeetingAsset]:
        """
        Fetch the meeting-materials landing page, identify board sub-page links
        (those in <li> elements without a CSS class — content links, not nav),
        then scrape each board's documents.
        """
        soup = self._get(MEETING_MATERIALS_URL)
        if soup is None:
            return []

        base_tag  = soup.find("base")
        page_base = base_tag["href"] if base_tag and base_tag.get("href") else MEETING_MATERIALS_URL

        # Content board links: internal .php pages whose path contains a
        # board/commission/authority keyword.  We check the PATH only (before ?)
        # to avoid matching social-share URLs whose query string ends in .php.
        _BOARD_KEYWORDS = (
            "board", "commission", "authority", "meetings", "committee",
        )
        board_links: list[tuple[str, str]] = []
        for link in soup.find_all("a", href=True):
            href = link["href"].strip()
            path = href.split("?")[0]           # strip query string
            if not path.endswith(".php"):
                continue
            # External sites — check domain only, not the full URL (which may
            # contain "barrycounty.org" in its query string, e.g. social share links)
            if href.startswith("http") and not _is_barrycounty(href):
                continue
            # Must look like a board page
            if not any(kw in path.lower() for kw in _BOARD_KEYWORDS):
                continue
            # Skip this landing page itself and the public notices page
            # (notices are scraped separately)
            if path.endswith("meeting_materials_and_records.php"):
                continue
            if path.endswith("public_notices.php"):
                continue
            parent_li = link.find_parent("li")
            # Nav links always carry CSS classes; content links do not
            if parent_li is not None and parent_li.get("class"):
                continue
            board_name = link.get_text(strip=True)
            if not board_name:
                continue
            board_url = _resolve_url(href, page_base)
            board_links.append((board_url, board_name))

        assets: list[MeetingAsset] = []
        for board_url, board_name in board_links:
            assets.extend(self._scrape_single_board(board_url, board_name))
        return assets

    def _scrape_single_board(self, url: str, board_name: str) -> list[MeetingAsset]:
        """Scrape all document links from a single board sub-page."""
        soup = self._get(url)
        if soup is None:
            return []

        base_tag  = soup.find("base")
        page_base = base_tag["href"] if base_tag and base_tag.get("href") else url

        full_board_name = _qualify_body(board_name)
        assets: list[MeetingAsset] = []

        for link in soup.find_all("a", href=True):
            href = link["href"].strip()
            if not _is_document_link(href):
                continue
            # Skip external sites (domain check only)
            if href.startswith("http") and not _is_barrycounty(href):
                continue

            text       = link.get_text(strip=True)
            abs_url    = _resolve_url(href, page_base)
            fname      = href.split("?")[0].split("/")[-1]
            asset_type = _classify(text, href)
            meeting_date = _extract_date(fname)
            title = _build_title(text, fname, full_board_name, asset_type, meeting_date)

            assets.append(MeetingAsset(
                org_slug     = ORG_SLUG,
                body_name    = full_board_name,
                place        = PLACE,
                state        = STATE,
                asset_type   = asset_type,
                meeting_date = meeting_date,
                title        = title,
                url          = abs_url,
                source_url   = url,
            ))

        return assets

    # ------------------------------------------------------------------
    # Public notices (table: Date | Department/Event | Link)
    # ------------------------------------------------------------------

    def _scrape_public_notices(self) -> list[MeetingAsset]:
        soup = self._get(PUBLIC_NOTICES_URL)
        if soup is None:
            return []

        base_tag  = soup.find("base")
        page_base = base_tag["href"] if base_tag and base_tag.get("href") else PUBLIC_NOTICES_URL

        table = soup.find("table")
        if not table:
            return []

        assets: list[MeetingAsset] = []
        for row in table.find_all("tr"):
            cells = row.find_all("td")
            if len(cells) < 3:
                continue

            date_text  = cells[0].get_text(strip=True)
            event_text = cells[1].get_text(strip=True)
            link_tag   = cells[2].find("a", href=True)
            if not link_tag:
                continue

            href = link_tag["href"].strip()
            if not _is_document_link(href):
                continue

            meeting_date = _parse_date(date_text) if date_text else None
            body_name    = _qualify_body(event_text) if event_text else "Barry County"
            abs_url      = _resolve_url(href, page_base)

            title = event_text or "Barry County Public Notice"
            if meeting_date:
                title += f" — {meeting_date.strftime('%-m/%-d/%Y')}"

            assets.append(MeetingAsset(
                org_slug     = ORG_SLUG,
                body_name    = body_name,
                place        = PLACE,
                state        = STATE,
                asset_type   = "notice",
                meeting_date = meeting_date,
                title        = title,
                url          = abs_url,
                source_url   = PUBLIC_NOTICES_URL,
            ))

        return assets

    # ------------------------------------------------------------------

    def _get(self, url: str) -> Optional[BeautifulSoup]:
        try:
            resp = self._client.get(url)
            resp.raise_for_status()
            return BeautifulSoup(resp.text, "html.parser")
        except Exception as exc:
            log.warning("Barry County: failed %s: %s", url, exc)
            return None

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _is_barrycounty(href: str) -> bool:
    """True if href's domain is barrycounty.org (not a social-share URL whose
    query string happens to mention barrycounty.org)."""
    return urlparse(href).netloc.endswith("barrycounty.org")


def _is_document_link(href: str) -> bool:
    """True if href points to a PDF or Word document (ignores ?t=… cache buster)."""
    path = href.split("?")[0].lower()
    return any(path.endswith(ext) for ext in (".pdf", ".doc", ".docx"))


def _classify(text: str, href: str) -> str:
    combined = (text + " " + href).lower()
    if "minute" in combined:
        return "minutes"
    if "packet" in combined:
        return "agenda"
    if "agenda" in combined:
        return "agenda"
    if "notice" in combined:
        return "notice"
    return "document"


def _qualify_body(name: str) -> str:
    """Ensure body name is prefixed with 'Barry County' if not already."""
    if not name:
        return "Barry County Board of Commissioners"
    # Normalize slashes: "Board of Commissioners/Committee of the Whole" → keep full name
    if name.lower().startswith("barry"):
        return name
    # Map short names to canonical full names
    lower = name.lower()
    if "commissioner" in lower and "of the whole" in lower:
        return "Barry County Board of Commissioners"
    if "commissioner" in lower:
        return "Barry County Board of Commissioners"
    if "planning" in lower and "commission" in lower:
        return "Barry County Planning Commission"
    if "zoning" in lower:
        return "Barry County Zoning Board of Appeals"
    if "park" in lower:
        return "Barry County Parks and Recreation Board"
    if "brownfield" in lower:
        return "Barry County Brownfield Redevelopment Authority"
    if "airport" in lower:
        return "Barry County Airport Commission"
    if "aging" in lower:
        return "Barry County Commission on Aging"
    if "road" in lower:
        return "Barry County Road Commission"
    if "health" in lower:
        return "Barry County Health Board"
    return f"Barry County {name}"


def _extract_date(fname: str) -> Optional[date]:
    """
    Extract a meeting date from Barry County document filenames.

    Patterns:
        BOC - 20260324 - Agenda.docx      → 2026-03-24  (8-digit YYYYMMDD)
        BOC - 20260224 - Meeting Packet…  → 2026-02-24
        PC Agenda 3-23-2026.docx          → 2026-03-23  (M-DD-YYYY)
        Final Minutes 2.24.26.pdf         → 2026-02-24  (M.DD.YY)
        BCPR/01 Agenda Meeting 1-29-26    → 2026-01-29
    """
    # 8-digit YYYYMMDD
    m = re.search(r"\b(20\d{6})\b", fname)
    if m:
        try:
            return datetime.strptime(m.group(1), "%Y%m%d").date()
        except ValueError:
            pass

    # M-DD-YYYY or M-D-YYYY
    m = re.search(r"\b(\d{1,2})-(\d{1,2})-(\d{4})\b", fname)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
        except ValueError:
            pass

    # M.DD.YY or M.DD.YYYY
    m = re.search(r"\b(\d{1,2})\.(\d{1,2})\.(\d{2,4})\b", fname)
    if m:
        yr = int(m.group(3))
        if yr < 100:
            yr += 2000
        try:
            return date(yr, int(m.group(1)), int(m.group(2)))
        except ValueError:
            pass

    # M-DD-YY (2-digit year)
    m = re.search(r"\b(\d{1,2})-(\d{1,2})-(\d{2})\b", fname)
    if m:
        try:
            return date(2000 + int(m.group(3)), int(m.group(1)), int(m.group(2)))
        except ValueError:
            pass

    return None


def _build_title(
    link_text: str,
    fname: str,
    board_name: str,
    asset_type: str,
    meeting_date: Optional[date],
) -> str:
    """
    Build a human-readable title.
    Prefer meaningful link text over filename-derived text.
    """
    date_str = meeting_date.strftime("%-m/%-d/%Y") if meeting_date else ""

    # Link text is meaningful (not "Click Here")
    skip = {"click here", "here", "download", "view", ""}
    if link_text.lower() not in skip:
        if date_str:
            return f"{link_text} — {date_str}"
        return link_text

    # Derive a readable name from the filename
    clean = fname.replace("-", " ").replace("_", " ")
    clean = re.sub(r"\?.*$", "", clean).strip()
    clean = re.sub(r"\.(pdf|doc|docx)$", "", clean, flags=re.IGNORECASE).strip()
    clean = re.sub(r"\s+", " ", clean).strip()
    if clean:
        if date_str:
            return f"{clean} — {date_str}"
        return clean

    # Final fallback
    label = asset_type.title()
    if date_str:
        return f"{board_name} {label} — {date_str}"
    return f"{board_name} {label}"


def _resolve_url(href: str, page_base: str) -> str:
    """
    Resolve href against page_base and percent-encode any bare spaces or
    unsafe characters in the path portion.

    Barry County's Revize CMS stores files with spaces and ampersands in
    their names (e.g. "MEETING NOTICE 5.7.2026.pdf", "Agenda & Packet.pdf").
    We encode the path *before* urljoin to avoid urlparse confusion, and
    keep % in safe to avoid double-encoding already-percent-encoded sequences.
    """
    # Separate path from query string so we don't encode = & in ?t=… params
    path_part, _, query_part = href.partition("?")
    # Encode bare spaces, &, and other path-unsafe chars; preserve % for
    # already-encoded sequences and preserve valid path delimiters
    safe_path = quote(path_part, safe="/:@!$'()*+,;=.-_~%")
    encoded_href = (safe_path + "?" + query_part) if query_part else safe_path
    if encoded_href.startswith("http"):
        return encoded_href
    return urljoin(page_base, encoded_href)


def _parse_date(raw: str) -> Optional[date]:
    if not raw:
        return None
    raw = raw.strip()
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d", "%B %d, %Y", "%B %d %Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except (ValueError, TypeError):
            continue
    return None


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with BarryCountyScraper() as s:
        assets = s.scrape()
        for a in assets[:10]:
            print(a.to_dict())
        print(f"\nTotal: {len(assets)}")
