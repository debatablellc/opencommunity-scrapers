"""
tests/test_lansing_notices.py
-----------------------------
Unit tests for scrapers/direct/lansing_notices.py — pure parsing, no network.

Feeds a trimmed copy of the Lansing City Pulse "Public Notices" WordPress RSS
through LansingNoticesScraper._parse_feed and asserts:
  * only City-of-Lansing items are kept (East Lansing / townships filtered out)
  * asset_type is "notice"
  * hearing dates are parsed out of the title / body
  * brownfield / lbra / ordinance / tax-abatement tags are seeded
"""
from __future__ import annotations

from datetime import date

from opencommunity.scrapers.direct.lansing_notices import (
    LansingNoticesScraper,
    _clean_subject,
    _extract_hearing_date,
    _parse_month_day_year,
    _truncate,
)

FEED = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"
     xmlns:dc="http://purl.org/dc/elements/1.1/">
<channel>
<title>Public Notices Archives &#8211; Lansing City Pulse</title>
<item>
  <title>City of Lansing, Notice of Public Hearing, Sept. 14, 2026, Re: approval of Brownfield Plan #92 &#8211; 416 N. Cedar St. Redevelopment</title>
  <link>https://lansingcitypulse.com/city-of-lansing-nph-brownfield-plan-92/</link>
  <pubDate>Fri, 04 Sep 2026 19:36:00 +0000</pubDate>
  <category><![CDATA[Public Notices]]></category>
  <category><![CDATA[Brownfield Plan #92]]></category>
  <content:encoded><![CDATA[<p>Notice is hereby given that the Lansing City Council will hold a public hearing on Monday, September 14, 2026 at 7:00 p.m. regarding approval of Brownfield Plan #92 under the Lansing Brownfield Redevelopment Authority (LBRA).</p>]]></content:encoded>
</item>
<item>
  <title>City of Lansing, Notice of Public Hearing, Sept. 14, 2026, to amend Chapter 230 of the Lansing Codified Ordinances</title>
  <link>https://lansingcitypulse.com/city-of-lansing-nph-chapter-230/</link>
  <pubDate>Fri, 04 Sep 2026 19:10:00 +0000</pubDate>
  <category><![CDATA[Public Notices]]></category>
  <content:encoded><![CDATA[<p>...public hearing on September 14, 2026 to amend an ordinance...</p>]]></content:encoded>
</item>
<item>
  <title>City of Lansing, Notice of Availability, Consolidated Annual Performance and Evaluation Report (CAPER)</title>
  <link>https://lansingcitypulse.com/city-of-lansing-caper/</link>
  <pubDate>Wed, 01 Sep 2026 12:00:00 +0000</pubDate>
  <category><![CDATA[Public Notices]]></category>
  <content:encoded><![CDATA[<p>The CAPER covering the CDBG and HOME programs is available for review.</p>]]></content:encoded>
</item>
<item>
  <title>Notice of Public Hearing, East Lansing Planning Commission, Sept. 23, 2026, Special Use Permit Request</title>
  <link>https://lansingcitypulse.com/east-lansing-pc-sept-23/</link>
  <pubDate>Fri, 04 Sep 2026 21:20:00 +0000</pubDate>
  <category><![CDATA[Public Notices]]></category>
  <content:encoded><![CDATA[<p>The City of East Lansing Planning Commission will hold a public hearing.</p>]]></content:encoded>
</item>
<item>
  <title>Meridian Township Legal Notice, Zoning Amendment #26025, Public Hearing</title>
  <link>https://lansingcitypulse.com/meridian-township-za-26025/</link>
  <pubDate>Fri, 04 Sep 2026 20:07:00 +0000</pubDate>
  <category><![CDATA[Public Notices]]></category>
  <content:encoded><![CDATA[<p>CHARTER TOWNSHIP OF MERIDIAN LEGAL NOTICE ... public hearing on Monday, September 21, 2026.</p>]]></content:encoded>
</item>
</channel>
</rss>"""


def _parse():
    with LansingNoticesScraper() as s:
        return s._parse_feed(FEED)


class TestFeedParsing:
    def test_only_city_of_lansing_items_kept(self):
        rows = _parse()
        assert len(rows) == 3
        for r in rows:
            assert "east-lansing" not in r.url
            assert "meridian" not in r.url
            assert r.org_slug == "lansing-notices-mi"
            assert r.asset_type == "notice"
            assert r.state == "mi"

    def test_publication_date_is_meeting_date(self):
        rows = _parse()
        brownfield = next(r for r in rows if "brownfield" in r.tags)
        assert brownfield.meeting_date == date(2026, 9, 4)

    def test_hearing_date_in_title(self):
        rows = _parse()
        for r in rows:
            if "Public Hearing" in r.title:
                assert "hearing 2026-09-14" in r.title

    def test_brownfield_notice_tags(self):
        rows = _parse()
        brownfield = next(r for r in rows if "Brownfield Plan #92" in r.title)
        assert set(["brownfield", "lbra", "notice", "public-hearing"]).issubset(set(brownfield.tags))

    def test_ordinance_notice_tags(self):
        rows = _parse()
        ordn = next(r for r in rows if "Chapter 230" in r.title)
        assert "ordinance" in ordn.tags
        assert "notice" in ordn.tags

    def test_notice_of_availability_has_no_public_hearing_tag(self):
        rows = _parse()
        caper = next(r for r in rows if "CAPER" in r.title)
        assert "public-hearing" not in caper.tags
        assert "notice" in caper.tags
        assert "housing" in caper.tags  # CDBG / HOME program


class TestHelpers:
    def test_parse_month_day_year_abbrev(self):
        assert _parse_month_day_year("Sept. 14, 2026") == date(2026, 9, 14)
        assert _parse_month_day_year("September 14, 2026") == date(2026, 9, 14)
        assert _parse_month_day_year("Jan 3, 2027") == date(2027, 1, 3)

    def test_parse_month_day_year_garbage(self):
        assert _parse_month_day_year("someday soon") is None

    def test_extract_hearing_date_prefers_body(self):
        d = _extract_hearing_date(
            "City of Lansing, Notice of Public Hearing, Sept. 30, 2026, subject",
            "will hold a public hearing on Monday, September 14, 2026 at 7 p.m.",
        )
        assert d == date(2026, 9, 14)

    def test_clean_subject_strips_prefix_and_date(self):
        s = _clean_subject(
            "City of Lansing, Notice of Public Hearing, Sept. 14, 2026, Re: approval of Brownfield Plan #92"
        )
        assert s.startswith("Notice of Public Hearing — approval of Brownfield Plan #92")
        assert "Sept. 14, 2026" not in s

    def test_truncate_word_boundary(self):
        out = _truncate("one two three four five", 12)
        assert out == "one two…"
