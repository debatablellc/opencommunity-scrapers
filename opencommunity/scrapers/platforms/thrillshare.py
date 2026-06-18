"""
scrapers/platforms/thrillshare.py
-----------------------------------
Platform scraper for Thrillshare (Apptegy school CMS).

Thrillshare powers school websites built on the Apptegy platform.
Documents (board minutes, agendas, policies) are served through the
Thrillshare document API.

API endpoint (folder/document tree):
  GET https://thrillshare-cmsv2.services.thrillshare.com/api/v2/s/{site_id}/documents
  Returns: {"items": [...], "meta": {...}}

  Each item has:
    id, parent_id, name, content_type (or type), file_url (null for folders)

  Strategy: fetch all items (paginated), skip items with null file_url (folders),
  yield items with a file_url as documents.

Known site IDs:
  465756  — Hastings Area Schools (hassk12.org)

Registry entry example:
  platform: thrillshare
  platform_url: https://thrillshare-cmsv2.services.thrillshare.com/api/v2/s/465756/documents
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import urlparse

import httpx

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

HEADERS = {"User-Agent": "opencommunity/0.1 (civic data project)"}
_PER_PAGE = 100


class ThrillshareScraper:
    """
    Scrapes Thrillshare document API for school board documents.

    Usage:
        scraper = ThrillshareScraper(
            org_slug="hastings-area-schools-mi",
            body_name="Hastings Area Schools Board of Education",
            place="Hastings",
            site_id=465756,
        )
        assets = scraper.scrape()

    The site_id is extracted from platform_url by run.py:
      https://thrillshare-cmsv2.services.thrillshare.com/api/v2/s/465756/documents
                                                                           ^^^^^^
    """

    BASE_URL = "https://thrillshare-cmsv2.services.thrillshare.com"

    def __init__(
        self,
        org_slug: str,
        body_name: str,
        place: str,
        site_id: int,
        state: str = "mi",
        timeout: int = 30,
    ):
        self.org_slug  = org_slug
        self.body_name = body_name
        self.place     = place
        self.state     = state
        self.site_id   = site_id
        self._client   = httpx.Client(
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

        assets: list[MeetingAsset] = []
        page = 1

        while True:
            items, has_more = self._fetch_page(page)
            if not items:
                break

            for item in items:
                # Skip folders (no downloadable file)
                if not _has_file(item):
                    continue
                asset = self._to_asset(item)
                if asset is None:
                    continue
                if start and asset.meeting_date and asset.meeting_date < start:
                    continue
                if end and asset.meeting_date and asset.meeting_date > end:
                    continue
                assets.append(asset)

            if not has_more:
                break
            page += 1

        log.info("Thrillshare [%s]: %d documents", self.org_slug, len(assets))
        return assets

    # ------------------------------------------------------------------

    def _fetch_page(self, page: int) -> tuple[list[dict], bool]:
        """Return (items, has_more). items includes both folders and files; caller filters."""
        url = f"{self.BASE_URL}/api/v2/s/{self.site_id}/documents"
        params = {"page": page, "per_page": _PER_PAGE}
        try:
            resp = self._client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
            # Response shape: {"items": [...], "meta": {"total_pages": N, ...}}
            # Fallback: plain list, or {"documents":[...]}, or {"data":[...]}
            if isinstance(data, list):
                return data, len(data) == _PER_PAGE
            if isinstance(data, dict):
                items = (
                    data.get("items")
                    or data.get("documents")
                    or data.get("data")
                    or []
                )
                # Try to determine if more pages from meta
                meta = data.get("meta") or data.get("pagination") or {}
                total_pages = (
                    meta.get("total_pages")
                    or meta.get("totalPages")
                    or meta.get("pages")
                    or 0
                )
                has_more = (total_pages > page) if total_pages else (len(items) == _PER_PAGE)
                return items, has_more
            return [], False
        except Exception as exc:
            log.error("Thrillshare [%s] page %d: %s", self.org_slug, page, exc)
            return [], False

    def _to_asset(self, doc: dict) -> Optional[MeetingAsset]:
        title = (doc.get("title") or doc.get("name") or "").strip()
        if not title:
            return None

        # File URL: try several common field names
        url = (
            doc.get("file_url")
            or doc.get("url")
            or doc.get("download_url")
            or doc.get("attachment_url")
            or ""
        ).strip()
        if not url:
            return None

        # Date: created_at, published_at, or date field
        raw_date = (
            doc.get("published_at")
            or doc.get("created_at")
            or doc.get("date")
            or ""
        )
        meeting_date = _parse_iso_date(raw_date) if raw_date else None

        # Asset type from title keywords
        asset_type = _classify(title)

        # Body name from category/tag if present
        body_name = (
            doc.get("category")
            or doc.get("tag")
            or self.body_name
        )
        if isinstance(body_name, dict):
            body_name = body_name.get("name", self.body_name)

        date_str = meeting_date.isoformat() if meeting_date else ""
        full_title = f"{body_name} {asset_type.title()}"
        if date_str:
            full_title += f" — {date_str}"
        if title and title.lower() not in full_title.lower():
            full_title = title

        return MeetingAsset(
            org_slug=self.org_slug,
            body_name=body_name,
            place=self.place,
            state=self.state,
            asset_type=asset_type,
            meeting_date=meeting_date,
            title=full_title,
            url=url,
            source_url=f"{self.BASE_URL}/api/v2/s/{self.site_id}/documents",
        )

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _has_file(item: dict) -> bool:
    """True if this item is a downloadable document (not a folder)."""
    # Folders have null/missing file_url; files have a non-empty string
    url = (
        item.get("file_url")
        or item.get("url")
        or item.get("download_url")
        or item.get("attachment_url")
        or ""
    )
    if url:
        return True
    # Some APIs use content_type or type to distinguish
    ctype = (item.get("content_type") or item.get("type") or "").lower()
    if ctype in ("folder", "directory", "category"):
        return False
    # If there's a name ending in a known extension, treat as file
    name = (item.get("name") or item.get("title") or "")
    return bool(re.search(r"\.(pdf|docx?|xlsx?|pptx?|txt)$", name, re.IGNORECASE))


def _classify(text: str) -> str:
    t = text.lower()
    if "minute" in t:
        return "minutes"
    if "packet" in t or "packet" in t:
        return "packet"
    if "agenda" in t:
        return "agenda"
    if "notice" in t or "public notice" in t:
        return "notice"
    return "document"


def _parse_iso_date(raw: str) -> Optional[date]:
    """Parse ISO-8601 like '2026-03-09T00:00:00Z' or '2026-03-09'."""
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


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with ThrillshareScraper(
        org_slug="hastings-area-schools-mi",
        body_name="Hastings Area Schools Board of Education",
        place="Hastings",
        site_id=465756,
    ) as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        for a in assets[:5]:
            print(f"  {a.meeting_date}  {a.asset_type:<8}  {a.title[:60]}")
