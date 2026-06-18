"""
tests/test_html_board.py
------------------------
Unit tests for the pure functions in scrapers/platforms/html_board.py.
All tests use static inputs — no network calls.
"""
from __future__ import annotations

from datetime import date

import pytest

from opencommunity.scrapers.platforms.html_board import (
    _classify,
    _date_from_filename,
    _date_from_text,
    _extract_date,
)


class TestClassify:
    def test_packet(self):
        assert _classify("2026-03-11-board-packet.pdf") == "packet"

    def test_minutes(self):
        assert _classify("01132025-TB-Minutes.pdf") == "minutes"

    def test_minutes_from_context(self):
        assert _classify("doc.pdf", "March 2026 Minutes") == "minutes"

    def test_agenda(self):
        assert _classify("3-23-2026-Board-Agenda.pdf") == "agenda"

    def test_agenda_from_context(self):
        assert _classify("document.pdf", "Regular Meeting Agenda") == "agenda"

    def test_notice(self):
        assert _classify("public-notice-2026.pdf") == "notice"

    def test_notice_from_context(self):
        assert _classify("doc.pdf", "Public Notice of Hearing") == "notice"

    def test_default_document(self):
        assert _classify("resolution-2026-04.pdf") == "document"

    def test_brief_is_minutes(self):
        assert _classify("meeting-brief-jan-2026.pdf") == "minutes"


class TestDateFromFilename:
    def test_m_d_yyyy_format(self):
        assert _date_from_filename("3-23-2026-Board-Agenda.pdf") == date(2026, 3, 23)

    def test_mmddyyyy_format(self):
        assert _date_from_filename("01132025-TB-Minutes.pdf") == date(2025, 1, 13)

    def test_mmddyy_format(self):
        assert _date_from_filename("031226-board-agenda.pdf") == date(2026, 3, 12)

    def test_month_yyyy_format(self):
        assert _date_from_filename("March 2026 minutes.pdf") == date(2026, 3, 1)

    def test_month_yyyy_abbreviated(self):
        assert _date_from_filename("jan 2025 agenda.pdf") == date(2025, 1, 1)

    def test_url_encoded_spaces(self):
        assert _date_from_filename("March%202026%20minutes.pdf") == date(2026, 3, 1)

    def test_no_date_returns_none(self):
        assert _date_from_filename("board-resolution.pdf") is None

    def test_invalid_date_returns_none(self):
        # Month 13 — invalid
        assert _date_from_filename("13-01-2026-doc.pdf") is None

    def test_mm_dot_dd_dot_yyyy(self):
        assert _date_from_filename("03.23.2026-agenda.pdf") == date(2026, 3, 23)

    def test_agenda_prefix_with_date(self):
        # "Agenda - 3-13-2025.pdf" style
        assert _date_from_filename("Agenda - 3-13-2025.pdf") == date(2025, 3, 13)


class TestDateFromText:
    def test_iso_date(self):
        assert _date_from_text("Meeting on 2026-03-11") == date(2026, 3, 11)

    def test_month_name_full(self):
        assert _date_from_text("March 9, 2026 Regular Meeting") == date(2026, 3, 9)

    def test_month_name_abbreviated_not_matched(self):
        # _date_from_text only handles full month names; abbreviated are in filename
        result = _date_from_text("Mar 9, 2026")
        assert result is None

    def test_none_on_no_date(self):
        assert _date_from_text("Board of Trustees Regular Meeting Agenda") is None

    def test_empty_string(self):
        assert _date_from_text("") is None


class TestExtractDate:
    def test_context_takes_priority_over_filename(self):
        # Context has 2026-01-15; filename encodes a different date
        result = _extract_date("Meeting 2026-01-15 agenda", "03012025-minutes.pdf")
        assert result == date(2026, 1, 15)

    def test_falls_back_to_filename(self):
        result = _extract_date("Board of Trustees Regular Meeting", "3-23-2026-Agenda.pdf")
        assert result == date(2026, 3, 23)

    def test_none_when_no_date_anywhere(self):
        result = _extract_date("Meeting agenda", "board-resolution.pdf")
        assert result is None
