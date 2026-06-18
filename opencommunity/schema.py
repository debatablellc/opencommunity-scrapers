"""
normalize/schema.py
-------------------
Shared dataclasses that every scraper returns.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import List, Optional


@dataclass
class MeetingAsset:
    """One discoverable document (agenda, minutes, notice) from any scraper."""
    org_slug: str
    body_name: str
    place: str
    state: str = ""             # set by run.py from registry; never leave as default
    level: str = ""             # "county" | "city" | "township" | "school" — set by run.py from registry
    county: str = ""            # county name, e.g. "kent" — set by run.py from registry
    asset_type: str = "unknown"     # "agenda" | "minutes" | "notice" | "packet"
    meeting_date: Optional[date] = None
    title: str = ""
    url: str = ""
    scraped_at: datetime = field(default_factory=datetime.utcnow)
    source_url: str = ""
    tags: List[str] = field(default_factory=list)   # from normalize/tagger.py

    def to_dict(self) -> dict:
        return {
            "org_slug": self.org_slug,
            "body_name": self.body_name,
            "place": self.place,
            "state": self.state,
            "level": self.level,
            "county": self.county,
            "asset_type": self.asset_type,
            "meeting_date": self.meeting_date.isoformat() if self.meeting_date else None,
            "title": self.title,
            "url": self.url,
            "scraped_at": self.scraped_at.isoformat(),
            "source_url": self.source_url,
            "tags": self.tags,
        }


@dataclass
class Official:
    """One elected or appointed official for a local government body."""
    org_slug: str
    name: str
    role: str           # "Commissioner", "Mayor", "Trustee", "Council Member", etc.
    body_name: str
    place: str
    state: str = ""             # set from registry; never leave as default
    leadership: Optional[str] = None    # "Chair", "Vice Chair", "Mayor Pro Tem", etc.
    district: Optional[str] = None      # "District 3", "1st Ward", etc.
    party: Optional[str] = None         # "R", "D", "I"
    term_start: Optional[date] = None
    term_end: Optional[date] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    photo_url: Optional[str] = None
    source_url: str = ""

    def to_dict(self) -> dict:
        return {
            "org_slug": self.org_slug,
            "name": self.name,
            "role": self.role,
            "body_name": self.body_name,
            "place": self.place,
            "state": self.state,
            "leadership": self.leadership,
            "district": self.district,
            "party": self.party,
            "term_start": self.term_start.isoformat() if self.term_start else None,
            "term_end": self.term_end.isoformat() if self.term_end else None,
            "email": self.email,
            "phone": self.phone,
            "photo_url": self.photo_url,
            "source_url": self.source_url,
        }
