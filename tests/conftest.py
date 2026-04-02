"""
tests/conftest.py
-----------------
Shared pytest fixtures for the OpenCommunity test suite.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from normalize.schema import MeetingAsset, Official

REPO_ROOT = Path(__file__).parent.parent


@pytest.fixture
def sample_asset() -> MeetingAsset:
    return MeetingAsset(
        org_slug="cascade-township-mi",
        body_name="Cascade Township Board of Trustees",
        place="Cascade Township",
        state="mi",
        level="township",
        asset_type="packet",
        meeting_date=date(2026, 3, 11),
        title="Cascade Township Board of Trustees Packet 2026-03-11",
        url="https://www.cascadetwp.com/docs/2026-03-11-packet.pdf",
        source_url="https://www.cascadetwp.com/board",
    )


@pytest.fixture
def sample_official() -> Official:
    return Official(
        org_slug="cascade-township-mi",
        name="Jane Trustee",
        role="Trustee",
        body_name="Cascade Township Board of Trustees",
        place="Cascade Township",
        state="mi",
        term_start=date(2024, 1, 1),
        term_end=date(2028, 12, 31),
        email="jtrustee@cascadetwp.com",
    )


@pytest.fixture
def mi_registry_path() -> Path:
    return REPO_ROOT / "registry" / "michigan.yaml"


@pytest.fixture
def oh_registry_path() -> Path:
    return REPO_ROOT / "registry" / "ohio.yaml"


@pytest.fixture
def in_registry_path() -> Path:
    return REPO_ROOT / "registry" / "indiana.yaml"
