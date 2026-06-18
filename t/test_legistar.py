"""
tests/test_legistar.py
-----------------------
Unit tests for scrapers/platforms/legistar.py — pure functions only, no network calls.
"""
from __future__ import annotations

import pytest

from opencommunity.scrapers.platforms.legistar import (
    LegistarScraper,
    _parse_legistar_date,
    _classify_url,
    client_from_url,
)


class TestParseLegistarDate:
    def test_epoch_ms(self):
        # /Date(1741564800000-0500)/ → 2025-03-10 (UTC)
        d = _parse_legistar_date("/Date(1741564800000-0500)/")
        assert d is not None
        assert d.year == 2025

    def test_epoch_ms_utc_offset(self):
        # /Date(1741651200000+0000)/ → 2025-03-11
        d = _parse_legistar_date("/Date(1741651200000+0000)/")
        assert d is not None
        assert d.year == 2025

    def test_iso_fallback(self):
        d = _parse_legistar_date("2026-03-11T07:00:00")
        assert d is not None
        assert d.isoformat() == "2026-03-11"

    def test_none_on_empty(self):
        assert _parse_legistar_date("") is None
        assert _parse_legistar_date(None) is None

    def test_none_on_garbage(self):
        assert _parse_legistar_date("not-a-date") is None

    def test_year_2026(self):
        # 2026-04-01T00:00:00 UTC = 1775001600000
        d = _parse_legistar_date("/Date(1775001600000+0000)/")
        assert d is not None
        assert d.year == 2026


class TestClassifyUrl:
    def test_agenda(self):
        assert _classify_url("https://example.com/docs/agenda-2026-04-01.pdf") == "agenda"

    def test_minutes(self):
        assert _classify_url("https://example.com/docs/minutes-2026-03-15.pdf") == "minutes"

    def test_packet_in_url(self):
        assert _classify_url("https://example.com/packet/meeting-packet-123.pdf") == "packet"

    def test_fallback_document(self):
        assert _classify_url("https://example.com/files/attachment-99.pdf") == "document"


class TestClientFromUrl:
    def test_detroit(self):
        assert client_from_url("https://detroitmi.legistar.com/Calendar.aspx") == "detroitmi"

    def test_ann_arbor(self):
        assert client_from_url("https://a2gov.legistar.com/") == "a2gov"

    def test_lansing(self):
        assert client_from_url("https://lansing.legistar.com/Calendar.aspx") == "lansing"

    def test_flint(self):
        assert client_from_url("https://flint.legistar.com/Calendar.aspx") == "flint"

    def test_columbus(self):
        assert client_from_url("https://columbus.legistar.com/Calendar.aspx") == "columbus"

    def test_non_legistar_url(self):
        assert client_from_url("https://www.cityofdetroit.com/council") == ""

    def test_empty(self):
        assert client_from_url("") == ""


class TestLegistarScraperInit:
    def test_constructor(self):
        s = LegistarScraper(
            org_slug="detroit-mi",
            body_name="Detroit City Council",
            place="Detroit",
            client="detroitmi",
            state="mi",
        )
        assert s.org_slug == "detroit-mi"
        assert s.client == "detroitmi"
        assert s.state == "mi"
        s.close()

    def test_ohio_state(self):
        s = LegistarScraper(
            org_slug="columbus-oh",
            body_name="Columbus City Council",
            place="Columbus",
            client="columbus",
            state="oh",
        )
        assert s.state == "oh"
        s.close()

    def test_default_state_mi(self):
        s = LegistarScraper(
            org_slug="test-mi",
            body_name="Test Body",
            place="Test",
            client="test",
        )
        assert s.state == "mi"
        s.close()

    def test_context_manager(self):
        with LegistarScraper(
            org_slug="detroit-mi",
            body_name="Detroit City Council",
            place="Detroit",
            client="detroitmi",
        ) as s:
            assert s.client == "detroitmi"
