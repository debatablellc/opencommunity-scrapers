"""
tests/test_tagger.py
---------------------
Unit tests for normalize/tagger.py — keyword-based topic tagging.
"""
from __future__ import annotations

import pytest

from opencommunity.schema import MeetingAsset
from opencommunity import tagger


def _asset(body_name: str = "", title: str = "", asset_type: str = "agenda") -> MeetingAsset:
    return MeetingAsset(
        org_slug="test-mi",
        body_name=body_name,
        place="Test",
        state="mi",
        asset_type=asset_type,
        title=title,
    )


class TestDocumentTypeTag:
    def test_agenda_always_tagged(self):
        tags = tagger.tag_asset(_asset(asset_type="agenda"))
        assert "agenda" in tags

    def test_minutes_always_tagged(self):
        tags = tagger.tag_asset(_asset(asset_type="minutes"))
        assert "minutes" in tags

    def test_packet_always_tagged(self):
        tags = tagger.tag_asset(_asset(asset_type="packet"))
        assert "packet" in tags

    def test_notice_always_tagged(self):
        tags = tagger.tag_asset(_asset(asset_type="notice"))
        assert "notice" in tags


class TestBodyTypeTags:
    def test_city_council(self):
        tags = tagger.tag_asset(_asset(body_name="Grand Rapids City Commission"))
        assert "city-council" in tags

    def test_township_board_of_trustees(self):
        tags = tagger.tag_asset(_asset(body_name="Cascade Township Board of Trustees"))
        assert "township-board" in tags

    def test_county_board(self):
        tags = tagger.tag_asset(_asset(body_name="Kent County Board of Commissioners"))
        assert "county-board" in tags

    def test_school_board(self):
        tags = tagger.tag_asset(_asset(body_name="Forest Hills Public Schools Board of Education"))
        assert "school-board" in tags

    def test_planning_commission(self):
        tags = tagger.tag_asset(_asset(body_name="Cascade Township Planning Commission"))
        assert "planning-commission" in tags

    def test_zba(self):
        tags = tagger.tag_asset(_asset(body_name="Ada Township ZBA"))
        assert "zba" in tags

    def test_dda(self):
        tags = tagger.tag_asset(_asset(body_name="Grand Rapids Downtown Development Authority"))
        assert "dda" in tags

    def test_road_commission(self):
        tags = tagger.tag_asset(_asset(body_name="Kent County Road Commission"))
        assert "road-commission" in tags


class TestTopicTags:
    def test_data_center(self):
        tags = tagger.tag_asset(_asset(title="Special Use Permit — data center computing campus"))
        assert "data-center" in tags

    def test_data_center_server_farm(self):
        tags = tagger.tag_asset(_asset(title="Server farm facility application review"))
        assert "data-center" in tags

    def test_data_center_hyperscale(self):
        tags = tagger.tag_asset(_asset(title="Hyperscale computing facility discussion"))
        assert "data-center" in tags

    def test_moratorium(self):
        tags = tagger.tag_asset(_asset(title="6-month moratorium on data center construction"))
        assert "moratorium" in tags

    def test_broadband(self):
        tags = tagger.tag_asset(_asset(title="Broadband infrastructure expansion grant"))
        assert "broadband" in tags

    def test_budget(self):
        tags = tagger.tag_asset(_asset(title="FY 2026 Budget Appropriation Resolution"))
        assert "budget" in tags

    def test_zoning(self):
        tags = tagger.tag_asset(_asset(title="Rezoning petition for 5400 Cascade Rd SE"))
        assert "zoning" in tags

    def test_tax_abatement(self):
        tags = tagger.tag_asset(_asset(title="Industrial Facilities Exemption — PA 198 request"))
        assert "tax-abatement" in tags

    def test_energy(self):
        tags = tagger.tag_asset(_asset(title="Substation upgrade for 40MW load — Consumers Energy"))
        assert "energy" in tags

    def test_ai_policy(self):
        tags = tagger.tag_asset(_asset(title="Discussion of AI use policy for administrative staff"))
        assert "ai" in tags

    def test_public_hearing(self):
        tags = tagger.tag_asset(_asset(title="Public hearing on proposed zoning amendment"))
        assert "public-hearing" in tags

    def test_housing(self):
        tags = tagger.tag_asset(_asset(title="Affordable housing development — site plan review"))
        assert "housing" in tags

    def test_roads(self):
        tags = tagger.tag_asset(_asset(title="Road resurfacing contract award — 36th St"))
        assert "roads" in tags

    def test_solar_farm(self):
        tags = tagger.tag_asset(_asset(title="Solar farm special use permit — 40-acre ground-mounted array"))
        assert "solar" in tags

    def test_solar_ordinance(self):
        tags = tagger.tag_asset(_asset(title="Proposed solar energy ordinance amendment"))
        assert "solar" in tags

    def test_wind_turbine(self):
        tags = tagger.tag_asset(_asset(title="Wind turbine setback variance request"))
        assert "wind-energy" in tags

    def test_wind_farm(self):
        tags = tagger.tag_asset(_asset(title="Wind farm special use permit application"))
        assert "wind-energy" in tags

    def test_short_term_rental(self):
        tags = tagger.tag_asset(_asset(title="Short-term rental ordinance — public hearing"))
        assert "short-term-rental" in tags

    def test_str_airbnb(self):
        tags = tagger.tag_asset(_asset(title="Airbnb and VRBO vacation rental regulation discussion"))
        assert "short-term-rental" in tags

    def test_cannabis_dispensary(self):
        tags = tagger.tag_asset(_asset(title="Cannabis dispensary special use permit — 4th St"))
        assert "cannabis" in tags

    def test_cannabis_ordinance(self):
        tags = tagger.tag_asset(_asset(title="Medical marijuana cultivation facility zoning ordinance"))
        assert "cannabis" in tags

    def test_harbor(self):
        tags = tagger.tag_asset(_asset(title="Marina expansion permit — South Harbor"))
        assert "harbor" in tags

    def test_harbor_seawall(self):
        tags = tagger.tag_asset(_asset(title="Seawall repair contract award"))
        assert "harbor" in tags

    def test_tribal(self):
        tags = tagger.tag_asset(_asset(title="Tribal consultation — Saginaw Chippewa land use agreement"))
        assert "tribal" in tags

    def test_tribal_gun_lake(self):
        tags = tagger.tag_asset(_asset(title="Gun Lake Tribe gaming revenue sharing discussion"))
        assert "tribal" in tags

    def test_utility_board(self):
        tags = tagger.tag_asset(_asset(body_name="Traverse City Light and Power Utility Board"))
        assert "utility-board" in tags

    def test_harbor_commission(self):
        tags = tagger.tag_asset(_asset(body_name="Grand Haven Harbor Commission"))
        assert "harbor-commission" in tags

    def test_no_false_positives_on_empty(self):
        tags = tagger.tag_asset(_asset(body_name="", title="", asset_type="agenda"))
        # Only the document-type tag should be present
        assert tags == ["agenda"]


class TestTagAssets:
    def test_tags_assets_in_place(self):
        assets = [
            _asset(body_name="City Council", title="Budget Discussion"),
            _asset(body_name="Planning Commission", title="Rezoning petition"),
        ]
        tagger.tag_assets(assets)
        assert "city-council" in assets[0].tags
        assert "planning-commission" in assets[1].tags

    def test_tags_are_sorted(self):
        asset = _asset(
            body_name="Planning Commission",
            title="Data center special use permit",
            asset_type="packet",
        )
        tags = tagger.tag_asset(asset)
        assert tags == sorted(tags)

    def test_tags_are_deduplicated(self):
        asset = _asset(
            body_name="City Council",
            title="City council budget discussion",
        )
        tags = tagger.tag_asset(asset)
        assert len(tags) == len(set(tags))
