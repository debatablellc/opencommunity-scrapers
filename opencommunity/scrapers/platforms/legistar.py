"""
scrapers/platforms/legistar.py
--------------------------------
Platform scraper for Legistar (Granicus civic management system).

Legistar is the most widely-deployed civic meeting management system in the US,
used by Detroit, Ann Arbor, Flint, Lansing (Michigan), Columbus, Chicago, NYC,
and hundreds of other municipalities.

API endpoint:
    GET https://webapi.legistar.com/v1/{client}/events
        ?$top=1000
        &$orderby=EventDate desc
        &$filter=EventDate ge datetime'YYYY-MM-DDT00:00:00'

The ``client`` slug is the subdomain of the Legistar portal, e.g.:
    detroitmi.legistar.com → client = "detroitmi"
    a2gov.legistar.com     → client = "a2gov"

Key response fields per event:
    EventId          — numeric event ID
    EventBodyName    — name of the board/commission (e.g. "City Council")
    EventDate        — ISO-like datetime string "/Date(epoch_ms-offset)/"
    EventTime        — time string "7:00 PM"
    EventAgendaFile  — URL to the agenda PDF (null if none published)
    EventMinutesFile — URL to the minutes PDF (null if none published)
    EventInSiteURL   — URL to the Legistar event detail page

Registry entry example:
    platform: legistar
    platform_url: https://detroitmi.legistar.com/Calendar.aspx
    org_slug: detroit-mi
    name: "Detroit City Council"
    place: Detroit
    level: city
    state: mi
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timezone
from typing import Optional
from urllib.parse import urlparse

import httpx

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

LEGISTAR_API = "https://webapi.legistar.com/v1/{client}/events"
HEADERS = {"User-Agent": "opencommunity/0.1 (civic data project)"}

# Legistar encodes dates as /Date(milliseconds-offset)/ in JSON
_DATE_RE = re.compile(r"/Date\((\d+)(?:[+-]\d+)?\)/")


def _parse_legistar_date(raw: str) -> Optional[date]:
    """Parse /Date(1234567890000-0500)/ → date object."""
    if not raw:
        return None
    m = _DATE_RE.search(raw)
    if m:
        ms = int(m.group(1))
        return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).date()
    # Fallback: try ISO format
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw[:19], fmt).date()
        except ValueError:
            continue
    return None


def _classify_url(url: str) -> str:
    name = url.lower()
    if "minute" in name:
        return "minutes"
    if "agenda" in name:
        return "agenda"
    if "packet" in name:
        return "packet"
    return "document"


class LegistarScraper:
    """
    Scrapes meeting records from the Legistar REST API.

    Parameters
    ----------
    org_slug : str
        Registry org_slug, e.g. ``"detroit-mi"``
    body_name : str
        Human-readable body name, e.g. ``"Detroit City Council"``
    place : str
        City/county name, e.g. ``"Detroit"``
    client : str
        Legistar client subdomain, e.g. ``"detroitmi"``
    state : str
        Two-letter state abbreviation (default ``"mi"``)
    """

    def __init__(
        self,
        org_slug: str,
        body_name: str,
        place: str,
        client: str,
        state: str = "mi",
        timeout: int = 30,
    ):
        self.org_slug  = org_slug
        self.body_name = body_name
        self.place     = place
        self.client    = client
        self.state     = state
        self._client   = httpx.Client(
            timeout=timeout, follow_redirects=True, headers=HEADERS
        )

    def scrape(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[MeetingAsset]:
        start = _parse_date(start_date) if start_date else None
        end   = _parse_date(end_date)   if end_date   else None

        # Default: last 2 years if no start given
        if not start:
            start = date(date.today().year - 2, 1, 1)

        events = self._fetch_events(start)
        assets: list[MeetingAsset] = []

        for ev in events:
            ev_date = _parse_legistar_date(ev.get("EventDate", ""))
            if ev_date is None:
                continue
            if end and ev_date > end:
                continue

            ev_body   = ev.get("EventBodyName") or self.body_name
            site_url  = ev.get("EventInSiteURL") or ""
            agenda_url    = ev.get("EventAgendaFile") or ""
            minutes_url   = ev.get("EventMinutesFile") or ""

            if agenda_url:
                assets.append(self._make_asset(
                    url=agenda_url,
                    asset_type="agenda",
                    meeting_date=ev_date,
                    body_name=ev_body,
                    source_url=site_url,
                ))
            if minutes_url:
                assets.append(self._make_asset(
                    url=minutes_url,
                    asset_type="minutes",
                    meeting_date=ev_date,
                    body_name=ev_body,
                    source_url=site_url,
                ))
            # If neither file published, emit the event page as a stub
            if not agenda_url and not minutes_url and site_url:
                assets.append(self._make_asset(
                    url=site_url,
                    asset_type="agenda",
                    meeting_date=ev_date,
                    body_name=ev_body,
                    source_url=site_url,
                    published=False,
                ))

        log.info(
            "Legistar[%s/%s]: %d events → %d assets",
            self.client, self.org_slug, len(events), len(assets),
        )
        return assets

    # ------------------------------------------------------------------

    def _fetch_events(self, start: date) -> list[dict]:
        url = LEGISTAR_API.format(client=self.client)
        date_filter = f"EventDate ge datetime'{start.isoformat()}T00:00:00'"
        params = {
            "$top": 1000,
            "$orderby": "EventDate desc",
            "$filter": date_filter,
        }
        try:
            resp = self._client.get(url, params=params)
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:
            log.error("Legistar[%s]: fetch failed — %s", self.client, exc)
            return []

    def _make_asset(
        self,
        url: str,
        asset_type: str,
        meeting_date: date,
        body_name: str,
        source_url: str,
        published: bool = True,
    ) -> MeetingAsset:
        date_str = meeting_date.isoformat()
        title = f"{body_name} {asset_type.title()} {date_str}"
        return MeetingAsset(
            org_slug=self.org_slug,
            body_name=body_name,
            place=self.place,
            state=self.state,
            asset_type=asset_type,
            meeting_date=meeting_date,
            title=title[:120],
            url=url,
            source_url=source_url,
        )

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


def _parse_date(raw: str) -> Optional[date]:
    for fmt in ("%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except (ValueError, TypeError):
            continue
    return None


def client_from_url(platform_url: str) -> str:
    """Extract Legistar client slug from a portal URL.

    Examples
    --------
    >>> client_from_url("https://detroitmi.legistar.com/Calendar.aspx")
    'detroitmi'
    >>> client_from_url("https://a2gov.legistar.com/")
    'a2gov'
    """
    parsed = urlparse(platform_url)
    # subdomain.legistar.com → subdomain
    host = parsed.netloc.lower()
    if ".legistar.com" in host:
        return host.split(".legistar.com")[0]
    return ""


if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO)
    client_slug = sys.argv[1] if len(sys.argv) > 1 else "detroitmi"
    with LegistarScraper(
        org_slug=f"{client_slug}-mi",
        body_name="City Council",
        place=client_slug,
        client=client_slug,
    ) as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        for a in sorted(assets, key=lambda x: x.meeting_date or date.min, reverse=True)[:10]:
            print(f"  {a.meeting_date}  {a.asset_type:8s}  {a.body_name[:40]}  {a.title[:60]}")
