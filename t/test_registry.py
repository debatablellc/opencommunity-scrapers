"""Static validation for every state registry; these checks never access the network."""
import re
import warnings
from pathlib import Path
from urllib.parse import urlparse

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
KNOWN_PLATFORMS = {
    "direct", "civicengage", "boarddocs", "legistar", "boardbook",
    "html_board", "foxbright", "granicus", "civicclerk", "civicweb",
    "thrillshare", "primegov",
}


@pytest.fixture(scope="module", params=sorted((ROOT / "registry").glob("*.yaml")),
                ids=lambda path: path.stem)
def entries(request):
    data = yaml.safe_load(request.param.read_text(encoding="utf-8"))
    assert isinstance(data, list), f"{request.param}: expected a YAML list"
    assert all(isinstance(entry, dict) for entry in data), request.param
    for entry in data:
        assert entry.get("state") == request.param.stem, entry
    return data


def test_mi_registry_is_list(mi_registry_path):
    data = yaml.safe_load(mi_registry_path.read_text(encoding="utf-8"))
    assert isinstance(data, list)
    assert data, "Michigan registry must not be empty"
    assert all(isinstance(entry, dict) for entry in data)


def test_all_entries_have_required_fields(entries):
    required = {"name", "org_slug", "place", "state", "level", "platform", "priority"}
    for entry in entries:
        assert required <= entry.keys(), entry
        assert all(entry[key] for key in required), entry
        assert re.fullmatch(r"[a-z]{2}", entry["state"]), entry
        assert entry["org_slug"].endswith("-" + entry["state"]), entry
        assert entry["level"] in {"county", "city", "township", "school"}, entry
        assert type(entry["priority"]) is int and entry["priority"] in {1, 2, 3}, entry
        assert isinstance(entry.get("notes"), str) and entry["notes"].strip(), entry
        if "verified" in entry:
            assert type(entry["verified"]) is bool, entry


def test_org_slugs_are_unique(entries):
    slugs = [entry["org_slug"] for entry in entries]
    assert len(slugs) == len(set(slugs)), "Duplicate org_slug values"


def test_slug_format(entries):
    for entry in entries:
        assert re.fullmatch(r"[a-z0-9-]+-[a-z]{2}", entry["org_slug"]), entry


def test_platform_values(entries):
    for entry in entries:
        assert entry["platform"] in KNOWN_PLATFORMS, entry


def test_direct_entries_have_scraper(entries):
    for entry in entries:
        if entry["platform"] == "direct":
            assert isinstance(entry.get("scraper"), str) and entry["scraper"].strip(), entry
            assert "platform_url" not in entry, entry


def test_direct_scraper_modules_exist(entries):
    for entry in entries:
        if "scraper" in entry:
            module = entry["scraper"]
            assert re.fullmatch(r"[a-z][a-z0-9_]*", module), entry
            assert (ROOT / "opencommunity" / "scrapers" / "direct" / f"{module}.py").is_file(), entry


def test_platform_entries_have_url(entries):
    for entry in entries:
        if entry["platform"] != "direct":
            url = entry.get("platform_url")
            assert isinstance(url, str) and url.strip(), entry
            parsed = urlparse(url)
            assert parsed.scheme in {"http", "https"} and parsed.hostname, entry


def test_no_hardcoded_ids_in_slugs(entries):
    for entry in entries:
        if re.search(r"(?:^|-)\d+(?:-[a-z]{2})?$", entry["org_slug"]):
            warnings.warn(f"org_slug appears to end in a numeric ID: {entry['org_slug']}", UserWarning)
