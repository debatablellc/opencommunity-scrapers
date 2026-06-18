"""
tests/test_civicengage.py
--------------------------
Unit tests for scrapers/platforms/civicengage.py — pure functions only, no network calls.
Tests cover the primary ViewFile URL regex, the ?fileID fallback regex, category-page
URL detection, and the date-from-text helper added for fileID-style links.
"""
from __future__ import annotations

from datetime import date

import pytest
from bs4 import BeautifulSoup

from opencommunity.scrapers.platforms.civicengage import (
    CivicEngageScraper,
    _VIEWFILE_RE,
    _VIEWFILE_FILEID_RE,
    _CATEGORY_RE,
    _date_from_text,
    _parse_date,
)


# ---------------------------------------------------------------------------
# _VIEWFILE_RE — primary URL pattern (date embedded)
# ---------------------------------------------------------------------------

class TestViewfileRe:
    def test_agenda_standard(self):
        href = "/AgendaCenter/ViewFile/Agenda/_03162026-539"
        m = _VIEWFILE_RE.search(href)
        assert m is not None
        assert m.group(1).lower() == "agenda"
        assert m.group(2) == "03"   # mm
        assert m.group(3) == "16"   # dd
        assert m.group(4) == "2026" # yyyy
        assert m.group(5) == "539"  # id

    def test_minutes_standard(self):
        href = "/AgendaCenter/ViewFile/Minutes/_01072025-100"
        m = _VIEWFILE_RE.search(href)
        assert m is not None
        assert m.group(1).lower() == "minutes"

    def test_case_insensitive(self):
        href = "/agendacenter/viewfile/agenda/_03162026-1"
        assert _VIEWFILE_RE.search(href) is not None

    def test_single_digit_month_day(self):
        # Some sites emit _1122026-5 (month=1, day=1)
        href = "/AgendaCenter/ViewFile/Agenda/_192026-42"
        m = _VIEWFILE_RE.search(href)
        assert m is not None

    def test_no_match_plain_pdf(self):
        assert _VIEWFILE_RE.search("/docs/meeting.pdf") is None

    def test_no_match_boarddocs(self):
        assert _VIEWFILE_RE.search("/go.boarddocs.com/mi/fhps/Board.nsf") is None

    def test_full_url_with_base(self):
        href = "https://www.caledoniatownship.org/AgendaCenter/ViewFile/Agenda/_03162026-539"
        assert _VIEWFILE_RE.search(href) is not None


# ---------------------------------------------------------------------------
# _VIEWFILE_FILEID_RE — fallback pattern (?fileID=NNN)
# ---------------------------------------------------------------------------

class TestViewfileFileIdRe:
    def test_agenda_fileid(self):
        href = "/AgendaCenter/ViewFile/Agenda/?fileID=123"
        m = _VIEWFILE_FILEID_RE.search(href)
        assert m is not None
        assert m.group(1).lower() == "agenda"
        assert m.group(2) == "123"

    def test_minutes_fileid(self):
        href = "/AgendaCenter/ViewFile/Minutes/?fileID=456"
        m = _VIEWFILE_FILEID_RE.search(href)
        assert m is not None
        assert m.group(1).lower() == "minutes"

    def test_case_insensitive(self):
        assert _VIEWFILE_FILEID_RE.search("/agendacenter/viewfile/agenda/?fileID=1") is not None

    def test_no_match_primary_pattern(self):
        # Primary pattern should NOT match fileID regex
        href = "/AgendaCenter/ViewFile/Agenda/_03162026-539"
        assert _VIEWFILE_FILEID_RE.search(href) is None

    def test_no_match_no_fileid(self):
        assert _VIEWFILE_FILEID_RE.search("/AgendaCenter/ViewFile/Agenda/") is None


# ---------------------------------------------------------------------------
# _CATEGORY_RE — category sub-page detection
# ---------------------------------------------------------------------------

class TestCategoryRe:
    def test_amid_param(self):
        href = "/AgendaCenter?CivicEngage=archive_all&AMID=5&Type=Recent"
        assert _CATEGORY_RE.search(href) is not None

    def test_catid_param(self):
        href = "/AgendaCenter?catID=12"
        assert _CATEGORY_RE.search(href) is not None

    def test_categoryid_param(self):
        href = "/AgendaCenter?CategoryID=7"
        assert _CATEGORY_RE.search(href) is not None

    def test_case_insensitive(self):
        assert _CATEGORY_RE.search("/agendacenter?amid=3") is not None

    def test_no_match_plain_agendacenter(self):
        assert _CATEGORY_RE.search("/AgendaCenter") is None

    def test_no_match_viewfile(self):
        assert _CATEGORY_RE.search("/AgendaCenter/ViewFile/Agenda/_03162026-539") is None


# ---------------------------------------------------------------------------
# _date_from_text — used for ?fileID assets that have no date in URL
# ---------------------------------------------------------------------------

class TestDateFromText:
    def test_iso_format(self):
        assert _date_from_text("Meeting 2026-03-11") == date(2026, 3, 11)

    def test_slash_format(self):
        assert _date_from_text("Agenda 3/11/2026") == date(2026, 3, 11)

    def test_long_month(self):
        assert _date_from_text("March 11, 2026") == date(2026, 3, 11)

    def test_abbreviated_month(self):
        assert _date_from_text("Jan 7, 2025") == date(2025, 1, 7)

    def test_month_with_period(self):
        assert _date_from_text("Feb. 14, 2026") == date(2026, 2, 14)

    def test_none_on_empty(self):
        assert _date_from_text("") is None

    def test_none_on_no_date(self):
        assert _date_from_text("City Council Agenda") is None

    def test_none_on_none(self):
        assert _date_from_text(None) is None


# ---------------------------------------------------------------------------
# _parse — HTML parsing with synthetic pages
# ---------------------------------------------------------------------------

class TestCivicEngageParse:
    def _make_scraper(self):
        return CivicEngageScraper(
            org_slug="test-mi",
            body_name="Test Body",
            place="Test",
            platform_url="https://www.test.gov/AgendaCenter",
        )

    def _soup(self, html: str) -> BeautifulSoup:
        return BeautifulSoup(html, "html.parser")

    def test_parses_standard_viewfile_links(self):
        html = """
        <div id="AgendaCenterContent">
          <h2>City Council</h2>
          <a href="/AgendaCenter/ViewFile/Agenda/_03112026-42">Agenda</a>
          <a href="/AgendaCenter/ViewFile/Minutes/_02102026-41">Minutes</a>
        </div>
        """
        s = self._make_scraper()
        assets = s._parse(self._soup(html))
        assert len(assets) == 2
        types = {a.asset_type for a in assets}
        assert types == {"agenda", "minutes"}
        dates = {a.meeting_date for a in assets}
        assert date(2026, 3, 11) in dates
        assert date(2026, 2, 10) in dates

    def test_body_name_from_h2(self):
        html = """
        <div id="AgendaCenterContent">
          <h2>Planning Commission</h2>
          <a href="/AgendaCenter/ViewFile/Agenda/_03112026-10">Agenda</a>
        </div>
        """
        s = self._make_scraper()
        assets = s._parse(self._soup(html))
        assert assets[0].body_name == "Planning Commission"

    def test_body_name_from_h3(self):
        html = """
        <div id="AgendaCenterContent">
          <h3>Zoning Board of Appeals</h3>
          <a href="/AgendaCenter/ViewFile/Minutes/_03112026-99">Minutes</a>
        </div>
        """
        s = self._make_scraper()
        assets = s._parse(self._soup(html))
        assert assets[0].body_name == "Zoning Board of Appeals"

    def test_h3_date_heading_not_used_as_body_name(self):
        """h3 date headings like 'Oct7, 2024' must not overwrite the body name."""
        html = """
        <div id="AgendaCenterContent">
          <h2>City Council</h2>
          <h3>Oct7, 2024</h3>
          <a href="/AgendaCenter/ViewFile/Agenda/_10072024-237">Agenda</a>
          <h3>Jul8, 2024</h3>
          <a href="/AgendaCenter/ViewFile/Minutes/_07082024-225">Minutes</a>
        </div>
        """
        s = self._make_scraper()
        assets = s._parse(self._soup(html))
        assert len(assets) == 2
        assert all(a.body_name == "City Council" for a in assets)

    def test_h2_date_heading_falls_back_to_default_body(self):
        """Sites like ionia-mi use h2 for date headings — must fall back to default_body."""
        html = """
        <div id="AgendaCenterContent">
          <h2>Oct7, 2024</h2>
          <a href="/AgendaCenter/ViewFile/Agenda/_10072024-237">Agenda</a>
          <h2>Jul8, 2024</h2>
          <a href="/AgendaCenter/ViewFile/Minutes/_07082024-225">Minutes</a>
        </div>
        """
        s = self._make_scraper()
        assets = s._parse(self._soup(html))
        assert len(assets) == 2
        assert all(a.body_name == "Test Body" for a in assets)

    def test_h3_non_date_still_used_as_body_name(self):
        """h3 non-date text (e.g. 'Zoning Board of Appeals') is still a body name."""
        html = """
        <div id="AgendaCenterContent">
          <h3>Zoning Board of Appeals</h3>
          <a href="/AgendaCenter/ViewFile/Minutes/_03112026-99">Minutes</a>
        </div>
        """
        s = self._make_scraper()
        assets = s._parse(self._soup(html))
        assert assets[0].body_name == "Zoning Board of Appeals"

    def test_deduplicates_same_href(self):
        html = """
        <div id="AgendaCenterContent">
          <h2>Council</h2>
          <a href="/AgendaCenter/ViewFile/Agenda/_03112026-1">PDF</a>
          <a href="/AgendaCenter/ViewFile/Agenda/_03112026-1">HTML</a>
        </div>
        """
        s = self._make_scraper()
        assets = s._parse(self._soup(html))
        assert len(assets) == 1

    def test_fileid_fallback(self):
        html = """
        <div id="AgendaCenterContent">
          <h2>City Council</h2>
          <a href="/AgendaCenter/ViewFile/Agenda/?fileID=77">March 11, 2026 Agenda</a>
        </div>
        """
        s = self._make_scraper()
        assets = s._parse(self._soup(html))
        assert len(assets) == 1
        assert assets[0].asset_type == "agenda"
        assert assets[0].meeting_date == date(2026, 3, 11)

    def test_empty_page_returns_empty(self):
        html = "<div id='AgendaCenterContent'><p>No meetings found.</p></div>"
        s = self._make_scraper()
        assets = s._parse(self._soup(html))
        assert assets == []

    def test_multiple_bodies(self):
        html = """
        <div id="AgendaCenterContent">
          <h2>City Council</h2>
          <a href="/AgendaCenter/ViewFile/Agenda/_03112026-1">Agenda</a>
          <h2>Planning Commission</h2>
          <a href="/AgendaCenter/ViewFile/Agenda/_03082026-2">Agenda</a>
        </div>
        """
        s = self._make_scraper()
        assets = s._parse(self._soup(html))
        assert len(assets) == 2
        body_names = {a.body_name for a in assets}
        assert "City Council" in body_names
        assert "Planning Commission" in body_names


# ---------------------------------------------------------------------------
# CivicEngageScraper constructor
# ---------------------------------------------------------------------------

class TestCivicEngageScraperInit:
    def test_state_propagated(self):
        s = CivicEngageScraper(
            org_slug="dublin-oh",
            body_name="Dublin City Council",
            place="Dublin",
            platform_url="https://dublinohiousa.gov/AgendaCenter",
            state="oh",
        )
        assert s.state == "oh"
        s.close()

    def test_default_state_mi(self):
        s = CivicEngageScraper(
            org_slug="test-mi",
            body_name="Test",
            place="Test",
            platform_url="https://test.gov/AgendaCenter",
        )
        assert s.state == "mi"
        s.close()

    def test_base_url_derived(self):
        s = CivicEngageScraper(
            org_slug="test-mi",
            body_name="Test",
            place="Test",
            platform_url="https://www.caledoniatownship.org/AgendaCenter",
        )
        assert s._base == "https://www.caledoniatownship.org"
        s.close()
