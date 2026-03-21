# opencommunity-scrapers

Open-source scrapers for local government meeting data in Michigan — the document discovery layer for the [debatable](https://debatable.app) civic transparency platform.

Collects agendas, minutes, and public notices from county boards, city commissions, townships, and school districts. Normalizes everything into a single JSON schema keyed by `org_slug`.

---

## Current coverage — Kent & Barry County

**23 bodies | 8,000+ meeting records | 140+ sub-bodies**

| County | Bodies | Records |
|---|---|---|
| Kent County | 15 | ~7,400 |
| Barry County | 5 active + 3 pending | ~3,000 |

Full coverage tables are in [`docs/project-overview.pdf`](docs/project-overview.pdf).

---

## Quick start

```bash
pip install httpx beautifulsoup4 pyyaml

# Run all bodies
python run.py --segment-dir /output/mi

# Run a single body
python run.py --slug grand-rapids-mi

# Date-filtered run
python run.py --place "Kent County" --start 2026-01-01 --end 2026-03-31

# Single flat JSON file
python run.py --out output.json
```

Output goes to `{segment_dir}/{level}/{org_slug}/meetings.json`.
Officials (where seed files exist) go to `{segment_dir}/{level}/{org_slug}/officials.json`.

---

## Adding a body

**If it's on a supported platform** (CivicEngage, PrimeGov, BoardDocs, BoardBook, Ameriscan DoD), add an entry to `registry/michigan.yaml`:

```yaml
- name: "City of Example Commission"
  org_slug: "example-city-mi"
  place: "Example City"
  level: city
  platform: civicengage
  platform_url: "https://www.examplecity.gov/AgendaCenter"
  priority: 2
```

**If it's a custom site**, also write a scraper in `scrapers/direct/` and register it in `DIRECT_SCRAPERS` in `run.py`. See `scrapers/direct/hastings_township.py` for the simplest example.

---

## Docs

| Document | Contents |
|---|---|
| [`docs/project-overview.pdf`](docs/project-overview.pdf) | What debatable is, V1 coverage, roadmap to statewide |
| [`docs/technical-reference.pdf`](docs/technical-reference.pdf) | Output schema, tag vocabulary, PDF extraction, platform internals, CLI reference |
| [`docs/contributor-guide.pdf`](docs/contributor-guide.pdf) | How to add a body, write a scraper, add officials data |

---

## Output schema

```json
{
  "org_slug": "ada-township-mi",
  "body_name": "Ada Township Planning Commission",
  "place": "Ada Township",
  "state": "mi",
  "asset_type": "agenda",
  "meeting_date": "2026-03-17",
  "title": "Ada Township Planning Commission Agenda — 2026-03-17",
  "url": "https://adatwpmi.documents-on-demand.com/Document/abc123/pc-agenda-03-17-2026.pdf",
  "source_url": "https://adatwpmi.documents-on-demand.com/",
  "tags": ["agenda", "planning-commission", "zoning"]
}
```

`asset_type`: `agenda` | `minutes` | `packet` | `notice` | `document`

Tags are automatically applied at scrape time. See the technical reference for the full tag vocabulary.

---

## Docker

```bash
docker build -t opencommunity-scrapers:latest .

docker run --rm \
  -v $(pwd)/output:/output \
  opencommunity-scrapers:latest

# Single body
docker run --rm \
  -v $(pwd)/output:/output \
  -e SCRAPE_SLUG=grand-rapids-mi \
  opencommunity-scrapers:latest
```

---

## License

MIT. Data produced by the scrapers is public government information.
