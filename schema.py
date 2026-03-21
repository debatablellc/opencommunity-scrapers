"""
normalize/schema.py
-------------------
Shared dataclasses that every scraper returns.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional


@dataclass
class MeetingAsset:
    """One discoverable document (agenda, minutes, notice) from any scraper."""
    org_slug: str
    body_name: str
    place: str
    state: str = "mi"
    asset_type: str = "unknown"     # "agenda" | "minutes" | "notice" | "packet"
    meeting_date: Optional[date] = None
    title: str = ""
    url: str = ""
    scraped_at: datetime = field(default_factory=datetime.utcnow)
    source_url: str = ""

    def to_dict(self) -> dict:
        return {
            "org_slug": self.org_slug,
            "body_name": self.body_name,
            "place": self.place,
            "state": self.state,
            "asset_type": self.asset_type,
            "meeting_date": self.meeting_date.isoformat() if self.meeting_date else None,
            "title": self.title,
            "url": self.url,
            "scraped_at": self.scraped_at.isoformat(),
            "source_url": self.source_url,
        }
