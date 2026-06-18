"""
scrapers/direct/zeeland_township.py
-------------------------------------
Direct scraper for Zeeland Charter Township, Michigan.

Uses the Ameriscan Documents-On-Demand platform at:
  https://zeelandchartertwpmi.documents-on-demand.com/

Documents include: Township Board agendas/minutes, Planning Commission,
Zoning Board of Appeals, and Fire Committee materials.
"""
from __future__ import annotations

import logging
from typing import Optional

from opencommunity.schema import MeetingAsset
from opencommunity.scrapers.platforms.documents_on_demand import DocumentsOnDemandScraper

log = logging.getLogger(__name__)

ORG_SLUG = "zeeland-township-mi"
PLACE    = "Zeeland Township"
STATE    = "mi"

_BODY_MAP = {
    "tb":    "Zeeland Charter Township Board of Trustees",
    "pc":    "Zeeland Charter Township Planning Commission",
    "zba":   "Zeeland Charter Township Zoning Board of Appeals",
    "fire":  "Zeeland Charter Township Fire Committee",
    "bor":   "Zeeland Charter Township Board of Review",
}


class ZeelandTownshipScraper:
    def __init__(self, timeout: int = 30):
        self._inner = DocumentsOnDemandScraper(
            org_slug=ORG_SLUG,
            body_name="Zeeland Charter Township Board of Trustees",
            place=PLACE,
            subdomain="zeelandchartertwpmi",
            state=STATE,
            timeout=timeout,
            body_name_map=_BODY_MAP,
        )

    def scrape(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[MeetingAsset]:
        return self._inner.scrape(start_date=start_date, end_date=end_date)

    def close(self): self._inner.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with ZeelandTownshipScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        from collections import Counter
        for body, count in Counter(a.body_name for a in assets).most_common():
            dated = sum(1 for a in assets if a.body_name == body and a.meeting_date)
            print(f"  {count:3d} ({dated} dated)  {body}")
