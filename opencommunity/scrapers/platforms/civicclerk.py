"""
scrapers/platforms/civicclerk.py
---------------------------------
Platform scraper for CivicClerk (Granicus product).

CivicClerk is used by many local governments for meeting management.
Public portal: https://{tenant}.portal.civicclerk.com/
API base:      https://{tenant}.api.civicclerk.com/v1

Scraping strategy
-----------------
1. Walk paginated Events list via OData cursor ($skiptoken):
     GET /Events  →  {"value": [...], "@odata.nextLink": "...?$skiptoken=id-N"}
   Each event has: id, eventDate, categoryName, agendaId, isPublished

2. For each event where agendaId > 0 (meeting has published documents),
   fetch the meeting document list:
     GET /Meetings/{event_id}  →  {"publishedFiles": [{type, name, url, ...}]}
   File types seen: "Agenda", "Minutes", "Packet", "Supporting Documents"
   Direct download URL in `url` field (authenticated via Granicus CDN).

3. Build one MeetingAsset per published file.

Registry entry
--------------
  platform: civicclerk
  platform_url: https://{tenant}.portal.civicclerk.com/

The tenant name is extracted from the portal URL subdomain.

Known Michigan bodies:
  plainfieldchartertwpmi  — Plainfield Charter Township (high priority)
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta
from typing import Optional

import httpx

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "opencommunity/0.1 (civic data project)",
    "Accept":     "application/json",
}


class CivicClerkScraper:
    """
    Scrapes CivicClerk portals via the public OData API.

    Usage:
        scraper = CivicClerkScraper(
            org_slug="plainfield-township-mi",
            body_name="Plainfield Charter Township",
            place="Plainfield Township",
            tenant="plainfieldchartertwpmi",
        )
        assets = scraper.scrape()

    The tenant is extracted from the platform_url subdomain by run.py:
      https://plainfieldchartertwpmi.portal.civicclerk.com/
                ^^^^^^^^^^^^^^^^^^^^^^
    """

    def __init__(
        self,
        org_slug: str,
        body_name: str,
        place: str,
        tenant: str,
        state: str = "mi",
        timeout: int = 30,
    ):
        self.org_slug   = org_slug
        self.place      = place
        self.state      = state
        self._body_name = body_name
        self._tenant    = tenant
        self._api_base  = f"https://{tenant}.api.civicclerk.com/v1"

        self._client = httpx.Client(
            timeout=timeout, follow_redirects=True, headers=HEADERS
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

        events = self._fetch_all_events(start)
        log.debug("CivicClerk [%s]: %d total events", self.org_slug, len(events))

        assets: list[MeetingAsset] = []

        for event in events:
            # Only events with published documents
            if not event.get("agendaId"):
                continue

            meeting_date = _parse_iso_date(event.get("eventDate", ""))

            if meeting_date:
                if start and meeting_date < start:
                    continue
                if end and meeting_date > end:
                    continue

            event_id     = event["id"]
            category     = event.get("categoryName") or self._body_name
            event_name   = event.get("eventName", "")

            files = self._fetch_meeting_files(event_id)
            if not files:
                # Still emit a record pointing to the public portal page
                assets.append(self._make_asset(
                    event_id, category, event_name, meeting_date,
                    asset_type="agenda",
                    url=f"https://{self._tenant}.portal.civicclerk.com/event/{event_id}/files",
                    doc_name="",
                ))
                continue

            for f in files:
                asset_type = _classify(f.get("type", ""), f.get("name", ""))
                url        = f.get("url", "")
                doc_name   = f.get("name", "")
                if not url:
                    continue
                assets.append(self._make_asset(
                    event_id, category, event_name, meeting_date,
                    asset_type=asset_type, url=url, doc_name=doc_name,
                ))

        log.info("CivicClerk [%s]: %d assets from %d events with docs",
                 self.org_slug, len(assets),
                 sum(1 for e in events if e.get("agendaId")))
        return assets

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _fetch_all_events(self, start: Optional[date] = None) -> list[dict]:
        """Walk paginated Events list using the OData nextLink cursor.

        Newest-first (``$orderby=eventDate desc``) so large tenants (e.g.
        Lansing, ~15 events/page over years of history) can stop early:
        once a full page lands entirely before ``start`` minus a backfill
        buffer, there is nothing older worth fetching. With no ``start``,
        a hard page cap keeps the walk bounded.
        """
        events: list[dict] = []
        url: Optional[str] = f"{self._api_base}/Events?$orderby=eventDate desc"
        # events are sometimes created/backdated out of order — keep paging
        # a bit past `start` before giving up
        floor = (start - timedelta(days=180)) if start else None
        MAX_PAGES = 600  # ~9000 events; safety valve when no date window given
        pages = 0

        while url and pages < MAX_PAGES:
            try:
                resp = self._client.get(url)
                resp.raise_for_status()
            except Exception as exc:
                log.warning("CivicClerk [%s]: Events fetch failed: %s", self.org_slug, exc)
                break

            data  = resp.json()
            batch = data.get("value", [])
            events.extend(batch)
            pages += 1

            if floor and batch:
                newest_on_page = max(
                    (_parse_iso_date(e.get("eventDate", "")) or date.min) for e in batch
                )
                if newest_on_page < floor:
                    break

            url = data.get("@odata.nextLink")

        return events

    def _fetch_meeting_files(self, event_id: int) -> list[dict]:
        """
        Fetch published files for a meeting.
        Returns list of publishedFiles dicts, or [] on failure/none.
        """
        url = f"{self._api_base}/Meetings/{event_id}"
        try:
            resp = self._client.get(url)
            if resp.status_code in (404, 403):
                return []
            resp.raise_for_status()
        except Exception as exc:
            log.debug("CivicClerk [%s]: Meetings/%d failed: %s",
                      self.org_slug, event_id, exc)
            return []

        return resp.json().get("publishedFiles", [])

    def _make_asset(
        self,
        event_id: int,
        category: str,
        event_name: str,
        meeting_date: Optional[date],
        asset_type: str,
        url: str,
        doc_name: str,
    ) -> MeetingAsset:
        date_str = meeting_date.isoformat() if meeting_date else ""
        body_name = category or self._body_name

        # Title: "Category Type — YYYY-MM-DD"
        title = f"{body_name} {asset_type.title()}"
        if date_str:
            title += f" — {date_str}"

        return MeetingAsset(
            org_slug=self.org_slug,
            body_name=body_name,
            place=self.place,
            state=self.state,
            asset_type=asset_type,
            meeting_date=meeting_date,
            title=title,
            url=url,
            source_url=f"https://{self._tenant}.portal.civicclerk.com/event/{event_id}/files",
        )

    # ------------------------------------------------------------------

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _classify(doc_type: str, name: str) -> str:
    t = (doc_type + " " + name).lower()
    if "minute" in t:
        return "minutes"
    if "packet" in t:
        return "packet"
    if "agenda" in t:
        return "agenda"
    if "notice" in t:
        return "notice"
    return "document"


def _parse_iso_date(raw: str) -> Optional[date]:
    """Parse ISO-8601 like '2026-03-09T00:00:00Z'."""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", raw or "")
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
    import json
    logging.basicConfig(level=logging.INFO)
    # Test: Plainfield Charter Township (MI) — high-priority US-131 corridor
    with CivicClerkScraper(
        org_slug="plainfield-township-mi",
        body_name="Plainfield Charter Township",
        place="Plainfield Township",
        tenant="plainfieldchartertwpmi",
    ) as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        for a in assets[:10]:
            print(f"  {a.meeting_date}  {a.asset_type:8s}  {a.body_name}")
            print(f"    {a.url[:80]}")
