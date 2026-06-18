"""
scrapers/platforms/primegov.py
------------------------------
Platform scraper for PrimeGov.
Grand Rapids uses: grandrapidscity.primegov.com

PrimeGov exposes a real JSON REST API -- no HTML parsing needed.

Usage:
    from opencommunity.scrapers.platforms.primegov import PrimeGovScraper
    scraper = PrimeGovScraper(
        org_slug="grand-rapids-mi",
        body_name="City of Grand Rapids",
        place="Grand Rapids",
        platform_id="grandrapidscity",
    )
    assets = scraper.scrape(start_date="2026-01-01", end_date="2026-06-30")
"""
from __future__ import annotations
import logging
from datetime import date, datetime
from typing import Optional
import httpx
from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)
PRIMEGOV_BASE = "https://{platform_id}.primegov.com"


class PrimeGovScraper:
    def __init__(self, org_slug, body_name, place, platform_id, state="mi", timeout=30):
        self.org_slug = org_slug
        self.body_name = body_name
        self.place = place
        self.platform_id = platform_id
        self.state = state
        self.base_url = PRIMEGOV_BASE.format(platform_id=platform_id)
        self._client = httpx.Client(timeout=timeout, follow_redirects=True)

    def scrape(self, start_date="2025-01-01", end_date=None) -> list:
        if isinstance(start_date, date):
            start_date = start_date.isoformat()
        if end_date is None:
            end_date = date.today().isoformat()
        elif isinstance(end_date, date):
            end_date = end_date.isoformat()
        meetings = self._fetch_meetings(start_date, end_date)
        assets = []
        for m in meetings:
            assets.extend(self._meeting_to_assets(m))
        log.info("PrimeGov [%s] found %d assets %s->%s", self.platform_id, len(assets), start_date, end_date)
        return assets

    def get_agenda_items(self, meeting_id) -> list:
        """Fetch structured agenda items for a single meeting (for agenda_item table)."""
        url = f"{self.base_url}/api/meeting/{meeting_id}/agendaItems"
        try:
            resp = self._client.get(url)
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:
            log.warning("Failed agenda items meeting %s: %s", meeting_id, exc)
            return []

    def _fetch_meetings(self, start_date, end_date):
        url = f"{self.base_url}/api/meeting/search"
        try:
            resp = self._client.get(url, params={"from": start_date, "to": end_date})
            resp.raise_for_status()
            data = resp.json()
            if isinstance(data, list):
                return data
            return data.get("meetings", data.get("data", []))
        except Exception as exc:
            log.error("Error fetching PrimeGov meetings: %s", exc)
            return []

    def _meeting_to_assets(self, m):
        assets = []
        body = (m.get("committeeTitle") or m.get("boardName")
                or m.get("title") or self.body_name)
        meeting_date = _parse_date(m.get("date") or m.get("meetingDate") or m.get("meetingTime"))
        date_str = meeting_date.isoformat() if meeting_date else ""
        mid = m.get("id", "")
        portal_url = f"{self.base_url}/public/portal?meeting={mid}" if mid else ""

        # Build direct PDF download URLs from meetingTemplateId.
        # The portal renders /Public/CompiledDocument?meetingTemplateId=ID&compileOutputType=1
        # which returns real PDFs without authentication.
        found_any = False
        for template in m.get("templates", []):
            t_title = template.get("title", "").lower()
            if "minute" in t_title or "proceeding" in t_title:
                atype = "minutes"
            elif "packet" in t_title:
                atype = "packet"
            else:
                atype = "agenda"
            template_id = template.get("id")
            if template_id:
                doc_url = f"{self.base_url}/Public/CompiledDocument?meetingTemplateId={template_id}&compileOutputType=1"
                assets.append(MeetingAsset(
                    org_slug=self.org_slug, body_name=body, place=self.place,
                    state=self.state, asset_type=atype, meeting_date=meeting_date,
                    title=f"{body} {atype.title()} {date_str}".strip(),
                    url=doc_url,
                    source_url=portal_url or f"{self.base_url}/api/meeting/search",
                ))
                found_any = True

        # Also check legacy top-level URL fields
        for atype, keys in [
            ("agenda",  ["agendaUrl", "publishedAgendaUrl", "agendaFileUrl"]),
            ("minutes", ["minutesUrl", "publishedMinutesUrl", "minutesFileUrl"]),
            ("packet",  ["packetUrl", "agendaPacketUrl"]),
        ]:
            url = next((m.get(k) for k in keys if m.get(k)), None)
            if url:
                assets.append(MeetingAsset(
                    org_slug=self.org_slug, body_name=body, place=self.place,
                    state=self.state, asset_type=atype, meeting_date=meeting_date,
                    title=f"{body} {atype.title()} {date_str}".strip(),
                    url=_abs(url, self.base_url),
                    source_url=portal_url or f"{self.base_url}/api/meeting/search",
                ))
                found_any = True

        # If no document links found at all, emit one record per meeting so the
        # meeting is indexed even without a fetchable document URL.
        if not found_any and portal_url:
            assets.append(MeetingAsset(
                org_slug=self.org_slug, body_name=body, place=self.place,
                state=self.state, asset_type="agenda", meeting_date=meeting_date,
                title=f"{body} Meeting {date_str}".strip(),
                url=portal_url,
                source_url=portal_url,
            ))

        return assets

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


def _parse_date(raw):
    if not raw:
        return None
    s = str(raw).strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d", "%m/%d/%Y",
                "%m/%d/%y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s[:19], fmt).date()  # 19 covers datetime strings
        except (ValueError, TypeError):
            pass
        try:
            return datetime.strptime(s, fmt).date()
        except (ValueError, TypeError):
            continue
    return None


def _abs(url, base):
    return url if url.startswith("http") else base.rstrip("/") + "/" + url.lstrip("/")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with PrimeGovScraper(
        org_slug="grand-rapids-mi",
        body_name="City of Grand Rapids City Commission",
        place="Grand Rapids",
        platform_id="grandrapidscity",
    ) as s:
        assets = s.scrape(start_date="2026-01-01")
        for a in assets[:5]:
            print(a.to_dict())
        print(f"\nTotal: {len(assets)}")
