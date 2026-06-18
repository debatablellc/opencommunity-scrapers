"""
scrapers/platforms/documents_on_demand.py
------------------------------------------
Platform scraper for Ameriscan Documents-On-Demand.

Used by: Ada Township (adatwpmi.documents-on-demand.com),
         Byron Township (byrontwpmi.documents-on-demand.com)

API: POST /Search/DocumentSearch
  Fields: Search.SearchText, Search.SearchType (any/all/exact), Count
  Returns: JSON { Success, Message, PartialViewHtml }
  HTML contains <a class="search-link" href="/Document/{uuid}/{filename}">

500 result cap per query — search year-by-year to avoid truncation.
Document URL: https://{subdomain}.documents-on-demand.com/Document/{uuid}/{filename}
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import unquote

import httpx
from bs4 import BeautifulSoup

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

# Start year for historical searches
_FIRST_YEAR = 2010

# Asset type keywords in document names
_TYPE_KEYWORDS = {
    "minutes": "minutes",
    "minute":  "minutes",
    "min-":    "minutes",
    "packet":  "packet",
    "agenda":  "agenda",
    "agnd":    "agenda",
}


class DocumentsOnDemandScraper:
    """
    Scrapes Ameriscan Documents-On-Demand for meeting agendas/minutes.

    Searches year-by-year for "agenda OR minutes" documents.
    Filters by keywords in document title to classify asset type.

    body_name_map: optional dict mapping lowercase filename prefix
      (e.g. "tb") → full body name.  If provided, overrides body_name
      for matching documents.
    """

    def __init__(
        self,
        org_slug: str,
        body_name: str,
        place: str,
        subdomain: str,
        state: str = "mi",
        timeout: int = 30,
        body_name_map: Optional[dict[str, str]] = None,
    ):
        self.org_slug      = org_slug
        self.body_name     = body_name
        self.place         = place
        self.state         = state
        self.base_url      = f"https://{subdomain}.documents-on-demand.com"
        self.body_name_map = body_name_map or {}
        self._client   = httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": "debatable-data/0.1 (civic data project)"},
        )

    def scrape(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[MeetingAsset]:
        start = _parse_date(start_date) if start_date else None
        end   = _parse_date(end_date)   if end_date   else None

        current_year = datetime.today().year
        assets: list[MeetingAsset] = []
        seen:   set[str] = set()

        for year in range(_FIRST_YEAR, current_year + 1):
            date_from = f"01/01/{year}"
            date_to   = f"12/31/{year}"
            for search_term in ("minutes", "agenda"):
                try:
                    batch = self._search(search_term, date_from, date_to)
                    for a in batch:
                        if a.url not in seen:
                            seen.add(a.url)
                            assets.append(a)
                except Exception as exc:
                    log.warning("DoD %s %d %s: %s", self.base_url, year, search_term, exc)

        if start or end:
            assets = [
                a for a in assets
                if a.meeting_date is None
                or (not start or a.meeting_date >= start)
                and (not end   or a.meeting_date <= end)
            ]

        log.info("DoD [%s]: %d unique assets", self.base_url, len(assets))
        return assets

    def _search(self, search_text: str, date_from: str, date_to: str) -> list[MeetingAsset]:
        resp = self._client.post(
            f"{self.base_url}/Search/AdvancedDocumentSearch",
            data={
                "AdvancedSearch.SearchText":          search_text,
                "AdvancedSearch.SearchType":          "any",
                "AdvancedSearch.SearchDocumentTitle": "true",
                "AdvancedSearch.SearchFromDate":      date_from,
                "AdvancedSearch.SearchToDate":        date_to,
                "Count": "0",
            },
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        resp.raise_for_status()
        data = resp.json()
        if not data.get("Success"):
            return []

        soup    = BeautifulSoup(data.get("PartialViewHtml", ""), "html.parser")
        assets  = []
        src_url = f"{self.base_url}/"

        for a_tag in soup.find_all("a", class_="search-link"):
            href     = a_tag.get("href", "").strip()
            doc_name = a_tag.get("data-documentname", "") or href.split("/")[-1]
            doc_name = unquote(doc_name)

            if not href:
                continue

            abs_url = self.base_url + href if href.startswith("/") else href

            asset_type   = _classify(doc_name)
            meeting_date = _extract_date(doc_name)
            body_name    = _infer_body(doc_name, self.body_name, self.body_name_map)

            date_str = meeting_date.isoformat() if meeting_date else ""
            title    = f"{body_name} {asset_type.title()}"
            if date_str:
                title += f" — {date_str}"

            assets.append(MeetingAsset(
                org_slug=self.org_slug,
                body_name=body_name,
                place=self.place,
                state=self.state,
                asset_type=asset_type,
                meeting_date=meeting_date,
                title=title,
                url=abs_url,
                source_url=src_url,
            ))

        return assets

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _infer_body(doc_name: str, default_body: str, body_map: dict[str, str]) -> str:
    """Infer body name from filename prefix (e.g. 'tb-min-...' → Township Board)."""
    if not body_map:
        return default_body
    lower = doc_name.lower()
    # Try longest-match prefix first
    for prefix in sorted(body_map, key=len, reverse=True):
        if lower.startswith(prefix + "-") or lower.startswith(prefix + "_") or lower.startswith(prefix + " "):
            return body_map[prefix]
    return default_body


def _classify(name: str) -> str:
    lower = name.lower()
    if "minute" in lower or "min-" in lower or lower.endswith("-min"):
        return "minutes"
    if "packet" in lower:
        return "packet"
    return "agenda"


_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
}


def _extract_date(text: str) -> Optional[date]:
    if not text:
        return None
    text = unquote(text)

    # Month D(D), YYYY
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

    # MM-DD-YYYY or M-D-YYYY
    m = re.search(r"\b(0?[1-9]|1[0-2])[-/](0?[1-9]|[12]\d|3[01])[-/](20\d{2})\b", text)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
        except ValueError:
            pass

    # YYYY-MM-DD
    m = re.search(r"\b(20\d{2})[.\-](0?[1-9]|1[0-2])[.\-](0?[1-9]|[12]\d|3[01])\b", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass

    # prlp-min-08-21-2026 style → MM-DD-YYYY embedded after "min-"
    m = re.search(r"-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])-(20\d{2})", text)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
        except ValueError:
            pass

    # M-D-YY or MM-DD-YY  (e.g. "3-23-26")
    m = re.search(r"\b(0?[1-9]|1[0-2])-(0?[1-9]|[12]\d|3[01])-(\d{2})\b", text)
    if m:
        mm, dd, yy = int(m.group(1)), int(m.group(2)), int(m.group(3))
        yr = 2000 + yy
        if 2010 <= yr <= 2035:
            try:
                return date(yr, mm, dd)
            except ValueError:
                pass

    # MMDDYYYY (8 digits embedded, e.g. "12082025" in "tb-min-12082025.pdf")
    m = re.search(r"(?<!\d)(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(20\d{2})(?!\d)", text)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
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


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with DocumentsOnDemandScraper(
        org_slug="ada-township-mi",
        body_name="Ada Township Board of Trustees",
        place="Ada Township",
        subdomain="adatwpmi",
    ) as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        from collections import Counter
        for atype, count in Counter(a.asset_type for a in assets).most_common():
            dated = sum(1 for a in assets if a.asset_type == atype and a.meeting_date)
            print(f"  {count:3d} ({dated} dated)  {atype}")
