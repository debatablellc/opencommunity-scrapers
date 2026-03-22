# Contributing to OpenCommunity

**Website:** [opencommunityproject.org](https://opencommunityproject.org)
**GitHub:** [github.com/debatablellc/opencommunity-scrapers](https://github.com/debatablellc/opencommunity-scrapers)

Thanks for helping build a unified, normalized data feed for local government records.

---

## Ways to contribute

### 1. Add a missing government body

The biggest gap is townships with active Planning Commissions that aren't yet covered. If your township has a data center application pending or a moratorium under discussion, that's a priority.

Check `registry/michigan.yaml` to see what's already covered. To add a body:

**Step 1 — Identify the platform.** Most Michigan municipal sites use one of:
- **CivicEngage** — URL has `/AgendaCenter`
- **PrimeGov** — URL has `primegov.com`
- **BoardDocs** — URL has `go.boarddocs.com`
- **BoardBook** — URL has `meetings.boardbook.org`
- **Ameriscan DoD** — URL has `documents-on-demand.com`
- **Revize CMS** — URL has `/document_center/` or `cms[N].revize.com`
- **Direct** — everything else

**Step 2 — Add to registry.** For a supported platform:

```yaml
- name: "Vergennes Charter Township Board"
  org_slug: "vergennes-township-mi"
  place: "Vergennes Township"
  level: township          # county | city | township | school
  platform: civicengage
  platform_url: "https://www.vergennestownship.org/AgendaCenter"
  priority: 2             # 1=high traffic, 2=medium, 3=rural/low volume
  notes: >
    CivicEngage AgendaCenter. Township Board and Planning Commission.
```

**Step 3 — For direct/custom sites**, write a scraper in `scrapers/direct/` and register it in `DIRECT_SCRAPERS` in `run.py`.

The simplest template is `scrapers/direct/hastings_township.py` (static HTML with PDF links).
For Ameriscan DoD sites, copy `scrapers/direct/ada_township.py` and update the subdomain and body map.

**Step 4 — Test it:**
```bash
python run.py --slug vergennes-township-mi
```

### 2. Improve data center keyword detection

If you encounter data center-related language in local government documents that isn't being caught, add patterns to:

- `normalize/tagger.py` — for title/body-name level detection (runs at scrape time, no PDFs needed)
- `extract/pdf_extract.py` — `extract_cases()` function for PDF text detection

Common patterns to watch for:
- Applicant-specific language (e.g., "NextEra Energy," "Iron Mountain," "Switch," "QTS")
- Michigan-specific zoning terms (e.g., "Light Industrial Special Use," "Technology Campus Overlay")
- Community benefits agreement language
- PA 198 Industrial Facilities Exemption requests

### 3. Build the Thrillshare platform scraper

Hastings Area Schools uses Apptegy/Thrillshare for document management. The API is:

```
https://thrillshare-cmsv2.services.thrillshare.com/api/v2/s/465756/documents
```

A Thrillshare platform scraper would follow the same pattern as `scrapers/platforms/boardbook.py` — a generic class parameterized by org_id/site_id that other Thrillshare schools can reuse.

### 4. Add officials data

Officials seed files live in `officials/mi/`. They link elected officials (name, role, term dates) to `org_slug`. Once the officials layer is connected to vote records from PDF extraction, you'll be able to see how each commissioner voted on data center applications by name.

### 5. Report broken scrapers or bad data

If a scraper is returning 0 results, returning the wrong documents, or a government site has changed its structure, open an issue with:
- The `org_slug`
- What you expected vs. what you got
- The current URL of the meeting records page

---

## Development setup

```bash
git clone https://github.com/debatablellc/opencommunity-scrapers
cd opencommunity-scrapers
pip install httpx beautifulsoup4 pyyaml lxml pdfplumber duckdb pyarrow

# Run a single scraper to test
python run.py --slug ada-township-mi

# Test PDF extraction on a single URL
python -m extract.pdf_extract --url https://example.com/minutes.pdf --asset-type minutes

# Run the data center report
python -m tools.datacenter_report --segment-dir output/mi
```

---

## Code conventions

- Scrapers return `list[MeetingAsset]` from a `.scrape()` method
- All dates are `datetime.date` objects internally, ISO strings in JSON output
- Tag all assets at scrape time via `normalize/tagger.py` — don't hardcode tags in scrapers
- Log at `INFO` level for each page fetched and asset count
- Use `httpx` for HTTP (not `requests`)
- Use `BeautifulSoup` with `html.parser` for HTML parsing

---

## Data license

All data produced by these scrapers is sourced from public government records. The scraper code is MIT licensed. The data itself is public government information and carries no additional license restriction.

When using this data, please credit the originating government body and link to the source URL included in each record.
