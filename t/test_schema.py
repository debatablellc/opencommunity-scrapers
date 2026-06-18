"""
tests/test_schema.py
---------------------
Unit tests for normalize/schema.py — MeetingAsset and Official dataclasses.
"""
from __future__ import annotations

from datetime import date, datetime

import pytest

from opencommunity.schema import MeetingAsset, Official


class TestMeetingAsset:
    def test_to_dict_has_all_fields(self, sample_asset):
        d = sample_asset.to_dict()
        expected_keys = {
            "org_slug", "body_name", "place", "state", "level", "county",
            "asset_type", "meeting_date", "title", "url",
            "scraped_at", "source_url", "tags",
        }
        assert expected_keys == set(d.keys())

    def test_to_dict_date_serialized_as_iso(self, sample_asset):
        d = sample_asset.to_dict()
        assert d["meeting_date"] == "2026-03-11"

    def test_to_dict_none_date(self):
        asset = MeetingAsset(
            org_slug="test-mi", body_name="Test Body", place="Test", state="mi"
        )
        d = asset.to_dict()
        assert d["meeting_date"] is None

    def test_to_dict_scraped_at_is_string(self, sample_asset):
        d = sample_asset.to_dict()
        assert isinstance(d["scraped_at"], str)
        # Should be parseable as ISO datetime
        datetime.fromisoformat(d["scraped_at"])

    def test_to_dict_tags_default_empty(self):
        asset = MeetingAsset(
            org_slug="test-mi", body_name="Test Body", place="Test", state="mi"
        )
        assert asset.to_dict()["tags"] == []

    def test_to_dict_preserves_tags(self, sample_asset):
        sample_asset.tags = ["packet", "township-board", "data-center"]
        d = sample_asset.to_dict()
        assert d["tags"] == ["packet", "township-board", "data-center"]

    def test_state_field_round_trips(self, sample_asset):
        assert sample_asset.to_dict()["state"] == "mi"

    def test_level_field_round_trips(self, sample_asset):
        assert sample_asset.to_dict()["level"] == "township"

    def test_state_default_is_empty(self):
        # state is intentionally empty by default — run.py sets it from the registry
        asset = MeetingAsset(org_slug="x", body_name="X", place="X")
        assert asset.state == ""

    def test_state_set_explicitly(self):
        asset = MeetingAsset(org_slug="x-ca", body_name="X", place="X", state="ca")
        assert asset.state == "ca"

    def test_asset_types(self):
        for atype in ("agenda", "minutes", "packet", "notice", "document"):
            asset = MeetingAsset(
                org_slug="test-mi", body_name="Test", place="Test",
                asset_type=atype,
            )
            assert asset.to_dict()["asset_type"] == atype


class TestOfficial:
    def test_to_dict_has_all_fields(self, sample_official):
        d = sample_official.to_dict()
        expected_keys = {
            "org_slug", "name", "role", "body_name", "place", "state",
            "leadership", "district", "party",
            "term_start", "term_end",
            "email", "phone", "photo_url", "source_url",
        }
        assert expected_keys == set(d.keys())

    def test_to_dict_dates_serialized(self, sample_official):
        d = sample_official.to_dict()
        assert d["term_start"] == "2024-01-01"
        assert d["term_end"] == "2028-12-31"

    def test_to_dict_none_optional_fields(self, sample_official):
        d = sample_official.to_dict()
        assert d["leadership"] is None
        assert d["district"] is None
        assert d["party"] is None
        assert d["phone"] is None
        assert d["photo_url"] is None

    def test_email_round_trips(self, sample_official):
        assert sample_official.to_dict()["email"] == "jtrustee@cascadetwp.com"

    def test_state_default_is_empty(self):
        official = Official(
            org_slug="x", name="X", role="Trustee",
            body_name="X Board", place="X",
        )
        assert official.state == ""

    def test_optional_dates_none(self):
        official = Official(
            org_slug="x", name="X", role="Trustee",
            body_name="X Board", place="X",
        )
        d = official.to_dict()
        assert d["term_start"] is None
        assert d["term_end"] is None
