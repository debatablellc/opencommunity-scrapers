# Contributing to OpenCommunity

OpenCommunity tracks city councils, county boards, townships, and school boards across the US, making their meeting records searchable and structured data available. Every contribution, whether adding a YAML entry or fixing a scraper, expands coverage and increases value for all users.

**🌟 Starting Out? You don't need to be an experienced developer.**
The most common contribution is simply adding a YAML entry for a government body that uses a supported platform—this takes about 10 minutes of research and requires no code.

---

## 🧭 Contribution Paths (Choose Your Goal)

We have three paths, ordered by difficulty:

### 🚀 Path 1: Add a Locality to the Registry (Easy - No Code)
*   **When to use:** The government body has a consistent public URL that matches one of our supported platforms.
*   **Goal:** Get new bodies into the `registry/{state}.yaml` file.
*   **Process:** Follow the **Adding Locality** guide below (Steps 1-4).

### ✨ Path 2: Write/Fix a Platform Scraper (Medium - Python)
*   **When to use:** The body uses a common CMS (e.g., CivicEngage, BoardDocs) that we have already scraped for other communities. This scraper can serve many localities.
*   **Goal:** Create or update `opencommunity/scrapers/platforms/{platform_name}.py`.

### ⚙️ Path 3: Write a Direct Scraper (Advanced - Python)
*   **When to use:** The body has a unique, custom website and uses an unsupported platform. This is a one-off scraper for one locality only.
*   **Goal:** Create `opencommunity/scrapers/direct/{locality_slug}_scraper.py` and link it in the registry.

---

## 📚 Step-by-Step Guides (The How)

### 🥇 Guide: Adding Locality (Path 1 - No Code Required)

Follow these steps to onboard a new body that uses a known platform.

**Step 1: Identify the Platform**
Visit the government body's meeting or agendas page and match the URL pattern against our list of supported platforms.

| URL pattern | Platform key |
| :--- | :--- |
| `yourtown.gov/AgendaCenter` | `civicengage` |
| `go.boarddocs.com/mi/...` | `boarddocs` |
| `meetings.boardbook.org/...` | `boardbook` |
| `TENANT.portal.civicclerk.com` | `civicclerk` |
| `yourtown.civicweb.net/Portal/` | `civicweb` |
| `{client}.legistar.com/Calendar.aspx` | `legistar` |
| `yourtown.primegov.com` | `primegov` |
| `yourtown.granicus.com/...` | `granicus` |

*Tip: Not sure? Open a GitHub issue — the community is here to help!*

**Step 2: Write the YAML Entry**
Open `registry/{state}.yaml` (e.g., `registry/mi.yaml`) and add the entry in YAML format, ensuring slugs are unique and follow kebab-case:

```yaml
- name: "Vergennes Charter Township Board"
  org_slug: "vergennes-township-mi"
  place: "Vergennes Township"
  state: mi
  level: township                    # county | city | township | school
  platform: civicengage             # Must match Step 1 key
  platform_url: "https://www.vergennestownship.org/AgendaCenter"
  priority: 2                        # 1=high, 2=medium, 3=low
```

**Slug Rules:**
*   Must be lowercase kebab-case (e.g., `east-grand-rapids-mi`).
*   The state suffix (`mi`, `oh`, etc.) is mandatory for uniqueness.

*(Refer to the [Registry fields reference](#registry-fields-reference) below for all field definitions.)*

**Step 3: Test and Verify**
Run the following command sequence in your terminal using the new slug:

```bash
# 1. Run scraper with the slug
python run.py --slug vergennes-township-mi

# 2. Inspect output data (should return > 0 records)
cat output/mi/township/vergennes-township-mi/meetings.json | python -m json.tool | head -30
```
**Verification Checklist:**
*   ✅ The command runs without fatal errors.
*   ✅ `meeting_date` values are recent and non-null.
*   ✅ At least one record contains a valid, openable URL.

**Step 4: Submit the PR**
Use this title format for your Pull Request: `[Add Locality] Vergennes Township (CivicEngage)`.

### 💻 Guide: Writing a Scraper (Path 2/3 - Advanced)

All scrapers must adhere to strict interface rules:

**File Placement:**
*   **Platform Scrapers** (reusable): `opencommunity/scrapers/platforms/{platform_name}.py`
*   **Direct Scrapers** (one-off, single locality): `opencommunity/scrapers/direct/{locality_slug}_scraper.py`

**The Core Interface:**
Every scraper class must implement the `scrape()` method:

```python
# Example structure for a direct scraper file
from opencommunity.schema import MeetingAsset

class LocalityScraperClassName:

    def scrape(self, start_date: str | None = None, end_date: str | None = None) -> list[MeetingAsset]:
        """Fetches and transforms all meeting assets for this locality."""
        try:
            # --- HTTP & Parsing Logic Here (use httpx/BeautifulSoup) ---
            assets = [...] # Build list of MeetingAsset objects
            return assets
        except Exception as e:
            # CRITICAL: Never raise from .scrape()
            import logging; logging.getLogger(__name__).warning("Scraping failed for %s: %s", self.locality_slug, e)
            return [] # Always return an empty list on failure!

    def close(self) -> None:
        """Clean up resources (e.g., closing sessions/connections)."""
        pass
```

**Rules:**
*   Always start the file with `from __future__ import annotations`.
*   Use robust libraries like `httpx` and `BeautifulSoup`; do not rely on simple requests.get().
*   Handle all network errors internally by logging warnings and returning `[]`.

---

## 📂 Registry Fields Reference

This section defines the structured data points used across all registries (`registry/*.yaml`).

| Field | Required | Type/Options | Description | Example |
| :--- | :--- | :--- | :--- | :--- |
| `name` | Yes | String | Full display name. | `"City of East Grand Rapids City Commission"` |
| `org_slug` | Yes | Kebab-Case Slug | Unique, stable ID (used by the system). | `east-grand-rapids-mi` |
| `place` | Yes | String | Common name used by locals. | `"East Grand Rapids"` |
| `state` | Yes | Alpha-2 Code | State code (`mi`, `oh`). | `mi` |
| `level` | Yes | Enum | The political/administrative level. | `county` / `city` / `township` / `school` |
| `platform` | Yes | String | Key from the supported platforms table (or `direct` for custom). | `civicengage` |
| `platform_url` | Most | URL | Full URL to the main agenda center/portal. | `https://example.gov/agenda-center` |
| `scraper` | Direct only | Module Name | The corresponding scraper module name in `opencommunity/scrapers/direct/`. | `vergennes_township_scraper` |
| `priority` | Yes | Integer (1-3) | Significance: `1`=high, `2`=medium, `3`=low. | `1` |
| `notes` | No | String | Details about platform quirks or why this community is newsworthy. | "Uses an internal CMS only accessible via API key." |

---

## 🧪 Testing & Execution (The Commands)

### Running the Full Test Suite
To ensure no regressions have occurred, always run:
```bash
python -m pytest t/ -v
# Expected output: 147 tests, ~2 seconds, no network calls.
```

### Working with Data
*   **Run a single body:** `python run.py --slug {slug}`
*   **Bulk processing:** `python run.py --start YYYY-MM-DD` (scans from this date forward).

## ⚙️ Advanced: Extractors and Signals

Extractors are specialized classes that pull non-standard, structured signals (like 'motions' or '$ amounts') from raw meeting text.

*   **File Placement:** `opencommunity/extract/extractors/yourextractor.py`
*   **Interface:** The class must expose a method: `def extract(self, text: str) -> list[dict]:`.
*   **Integration:** Once written, import the new class in `__init__.py` and wire it into the `pdf_extract.py` orchestration function.

---
***End of Document***