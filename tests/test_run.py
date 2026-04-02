"""
tests/test_run.py
------------------
Tests for run.py — registry loading and scraper wiring.
These tests validate that the registry is well-formed and that every entry
can be resolved to a scraper class (without actually calling .scrape()).
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from run import load_registry, build_scraper, PLATFORM_SCRAPERS, DIRECT_SCRAPERS


class TestLoadRegistry:
    def test_michigan_loads(self, mi_registry_path):
        entries = load_registry(mi_registry_path)
        assert isinstance(entries, list)
        assert len(entries) > 0

    def test_ohio_loads(self, oh_registry_path):
        entries = load_registry(oh_registry_path)
        assert isinstance(entries, list)
        assert len(entries) > 0

    def test_indiana_loads(self, in_registry_path):
        entries = load_registry(in_registry_path)
        assert isinstance(entries, list)
        assert len(entries) > 0

    def test_indiana_entries_have_state_in(self, in_registry_path):
        entries = load_registry(in_registry_path)
        for entry in entries:
            assert entry.get("state") == "in", (
                f"Indiana registry entry missing state:in — {entry.get('org_slug')}"
            )

    def test_indiana_slugs_end_in_in(self, in_registry_path):
        entries = load_registry(in_registry_path)
        for entry in entries:
            slug = entry.get("org_slug", "")
            assert slug.endswith("-in"), f"IN slug does not end in -in: {slug}"

    def test_no_duplicate_slugs_indiana(self, in_registry_path):
        entries = load_registry(in_registry_path)
        slugs = [e["org_slug"] for e in entries if "org_slug" in e]
        assert len(slugs) == len(set(slugs)), "Duplicate org_slug values found in indiana.yaml"

    def test_michigan_has_required_fields(self, mi_registry_path):
        entries = load_registry(mi_registry_path)
        for entry in entries:
            assert "name" in entry, f"Missing 'name': {entry}"
            assert "org_slug" in entry, f"Missing 'org_slug': {entry}"
            assert "platform" in entry, f"Missing 'platform': {entry}"
            assert "level" in entry, f"Missing 'level': {entry}"

    def test_ohio_entries_have_state_oh(self, oh_registry_path):
        entries = load_registry(oh_registry_path)
        for entry in entries:
            assert entry.get("state") == "oh", (
                f"Ohio registry entry missing state:oh — {entry.get('org_slug')}"
            )

    def test_michigan_slugs_end_in_mi(self, mi_registry_path):
        entries = load_registry(mi_registry_path)
        for entry in entries:
            slug = entry.get("org_slug", "")
            assert slug.endswith("-mi"), f"MI slug does not end in -mi: {slug}"

    def test_ohio_slugs_end_in_oh(self, oh_registry_path):
        entries = load_registry(oh_registry_path)
        for entry in entries:
            slug = entry.get("org_slug", "")
            assert slug.endswith("-oh"), f"OH slug does not end in -oh: {slug}"

    def test_no_duplicate_slugs_michigan(self, mi_registry_path):
        entries = load_registry(mi_registry_path)
        slugs = [e["org_slug"] for e in entries if "org_slug" in e]
        assert len(slugs) == len(set(slugs)), "Duplicate org_slug values found in michigan.yaml"

    def test_no_duplicate_slugs_ohio(self, oh_registry_path):
        entries = load_registry(oh_registry_path)
        slugs = [e["org_slug"] for e in entries if "org_slug" in e]
        assert len(slugs) == len(set(slugs)), "Duplicate org_slug values found in ohio.yaml"

    def test_michigan_levels_valid(self, mi_registry_path):
        valid_levels = {"county", "city", "township", "school"}
        entries = load_registry(mi_registry_path)
        for entry in entries:
            level = entry.get("level", "")
            assert level in valid_levels, (
                f"Invalid level '{level}' for {entry.get('org_slug')}"
            )

    def test_no_unsupported_platform_michigan(self, mi_registry_path):
        entries = load_registry(mi_registry_path)
        for entry in entries:
            assert entry.get("platform") != "unsupported", (
                f"Unsupported platform entry should be removed: {entry.get('org_slug')}"
            )

    def test_direct_scrapers_have_registered_key(self, mi_registry_path):
        """Every platform:direct entry must have a scraper: key in DIRECT_SCRAPERS."""
        entries = load_registry(mi_registry_path)
        for entry in entries:
            if entry.get("platform") != "direct":
                continue
            scraper_key = entry.get("scraper", "")
            assert scraper_key, (
                f"platform:direct entry missing 'scraper' field: {entry.get('org_slug')}"
            )
            assert scraper_key in DIRECT_SCRAPERS, (
                f"scraper '{scraper_key}' not registered in DIRECT_SCRAPERS "
                f"(org_slug: {entry.get('org_slug')})"
            )

    def test_legistar_entries_have_parseable_client(self, mi_registry_path):
        """Every platform:legistar entry must have a parseable client slug."""
        from scrapers.platforms.legistar import client_from_url
        entries = load_registry(mi_registry_path)
        for entry in entries:
            if entry.get("platform") != "legistar":
                continue
            url = entry.get("platform_url", "")
            client = client_from_url(url)
            assert client, (
                f"Legistar entry has unparseable client slug from '{url}' "
                f"(org_slug: {entry.get('org_slug')})"
            )


class TestBuildScraper:
    def test_civicengage_returns_scraper(self):
        entry = {
            "name": "East Grand Rapids City Commission",
            "org_slug": "east-grand-rapids-mi",
            "place": "East Grand Rapids",
            "state": "mi",
            "level": "city",
            "platform": "civicengage",
            "platform_url": "https://www.eastgrmi.gov/AgendaCenter",
        }
        scraper = build_scraper(entry)
        assert scraper is not None
        assert hasattr(scraper, "scrape")

    def test_boarddocs_returns_scraper(self):
        entry = {
            "name": "Forest Hills Public Schools",
            "org_slug": "forest-hills-public-schools-mi",
            "place": "Forest Hills",
            "state": "mi",
            "level": "school",
            "platform": "boarddocs",
            "platform_url": "https://go.boarddocs.com/mi/fhps/Board.nsf/Public",
        }
        scraper = build_scraper(entry)
        assert scraper is not None
        assert hasattr(scraper, "scrape")

    def test_boardbook_returns_scraper(self):
        entry = {
            "name": "Forest Hills Public Schools",
            "org_slug": "forest-hills-public-schools-mi",
            "place": "Forest Hills",
            "state": "mi",
            "level": "school",
            "platform": "boardbook",
            "platform_url": "https://meetings.boardbook.org/Public/Organization/691",
        }
        scraper = build_scraper(entry)
        assert scraper is not None

    def test_civicweb_returns_scraper(self):
        entry = {
            "name": "Algoma Township Board",
            "org_slug": "algoma-township-mi",
            "place": "Algoma Township",
            "state": "mi",
            "level": "township",
            "platform": "civicweb",
            "platform_url": "https://algoma.civicweb.net/Portal/",
        }
        scraper = build_scraper(entry)
        assert scraper is not None

    def test_html_board_returns_scraper(self):
        entry = {
            "name": "Allendale Township Board",
            "org_slug": "allendale-township-mi",
            "place": "Allendale Township",
            "state": "mi",
            "level": "township",
            "platform": "html_board",
            "platform_url": "https://allendalemi.gov/board-of-trustees/",
        }
        scraper = build_scraper(entry)
        assert scraper is not None
        assert scraper.org_slug == "allendale-township-mi"
        assert scraper.state == "mi"

    def test_direct_scraper_kent_county(self):
        entry = {
            "name": "Kent County Board of Commissioners",
            "org_slug": "kent-county-mi",
            "place": "Kent County",
            "state": "mi",
            "level": "county",
            "platform": "direct",
            "scraper": "kent_county",
        }
        scraper = build_scraper(entry)
        assert scraper is not None
        assert hasattr(scraper, "scrape")

    def test_unknown_platform_returns_none(self):
        entry = {
            "name": "Unknown Body",
            "org_slug": "unknown-mi",
            "place": "Unknown",
            "state": "mi",
            "level": "city",
            "platform": "not_a_real_platform",
        }
        scraper = build_scraper(entry)
        assert scraper is None

    def test_unsupported_returns_none(self):
        entry = {
            "name": "Unsupported Body",
            "org_slug": "unsupported-mi",
            "place": "Somewhere",
            "state": "mi",
            "level": "city",
            "platform": "unsupported",
        }
        scraper = build_scraper(entry)
        assert scraper is None

    def test_legistar_returns_scraper(self):
        entry = {
            "name": "Detroit City Council",
            "org_slug": "detroit-mi",
            "place": "Detroit",
            "state": "mi",
            "level": "city",
            "platform": "legistar",
            "platform_url": "https://detroitmi.legistar.com/Calendar.aspx",
        }
        scraper = build_scraper(entry)
        assert scraper is not None
        assert hasattr(scraper, "scrape")
        assert scraper.client == "detroitmi"
        assert scraper.org_slug == "detroit-mi"

    def test_legistar_extracts_client_from_url(self):
        entry = {
            "name": "Ann Arbor City Council",
            "org_slug": "ann-arbor-mi",
            "place": "Ann Arbor",
            "state": "mi",
            "level": "city",
            "platform": "legistar",
            "platform_url": "https://a2gov.legistar.com/Calendar.aspx",
        }
        scraper = build_scraper(entry)
        assert scraper is not None
        assert scraper.client == "a2gov"

    def test_legistar_ohio_uses_oh_state(self):
        entry = {
            "name": "Columbus City Council",
            "org_slug": "columbus-oh",
            "place": "Columbus",
            "state": "oh",
            "level": "city",
            "platform": "legistar",
            "platform_url": "https://columbus.legistar.com/Calendar.aspx",
        }
        scraper = build_scraper(entry)
        assert scraper is not None
        assert scraper.state == "oh"
        assert scraper.client == "columbus"

    def test_ohio_civicengage_uses_oh_state(self):
        entry = {
            "name": "Dublin City Council",
            "org_slug": "dublin-oh",
            "place": "Dublin",
            "state": "oh",
            "level": "city",
            "platform": "civicengage",
            "platform_url": "https://dublinohiousa.gov/AgendaCenter",
        }
        scraper = build_scraper(entry)
        assert scraper is not None
        assert scraper.state == "oh"

    def test_all_platform_scrapers_importable(self):
        """Every platform in PLATFORM_SCRAPERS should be importable."""
        import importlib
        for platform, (module_path, class_name) in PLATFORM_SCRAPERS.items():
            mod = importlib.import_module(module_path)
            cls = getattr(mod, class_name)
            assert cls is not None, f"Could not import {class_name} from {module_path}"

    def test_all_direct_scrapers_importable(self):
        """Every scraper in DIRECT_SCRAPERS should be importable."""
        import importlib
        for name, (module_path, class_name) in DIRECT_SCRAPERS.items():
            mod = importlib.import_module(module_path)
            cls = getattr(mod, class_name)
            assert cls is not None, f"Could not import {class_name} from {module_path}"
