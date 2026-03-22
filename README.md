# opencommunity-scrapers

The open-source local government data layer for **[debatable.world](https://debatable.world)** — a civic intelligence platform connecting local meeting records, state and federal legislation (OpenStates), and global news (GDELT) into a single view organized around where you live.

This repository covers Kent and Barry County, Michigan. It collects agendas, minutes, and public notices from county boards, city commissions, townships, and school districts — normalizes everything into a single JSON schema — and extracts structured content from PDFs including planning/zoning case details, vote records, public comments, and data center permit applications.

**The local layer is open source. The community maintains it. debatable.world runs on it.**

---

## Why this project

Local governments make consequential decisions in Planning Commission meetings that most residents never see. Data center proposals, rezonings, tax abatements, moratoriums — these are debated and voted on in public, but the records are buried across dozens of municipal websites in incompatible formats.

opencommunity-scrapers is the **local ground truth layer** of a three-layer civic intelligence stack:

| Layer | What it covers | Source |
|---|---|---|
| Global | News in 100+ languages from 65 countries; international data center debates; Capitol Hill coverage | GDELT |
| Federal & State | Bills, votes, legislators; Michigan PA 198, MEGA incentives, energy policy | OpenStates |
| **Local** | County boards, city commissions, township planning commissions, school districts | **this project** |

All three layers feed [debatable.world](https://debatable.world), personalized to any address.

The data center debate is the immediate focus — a resident of Ada Township can see the global pattern (Ireland's grid crisis, EU moratoriums), the state policy that enables local tax abatements (PA 198, MEGA credits), and the exact vote at their Planning Commission — all connected. See [`docs/data-center-context.md`](docs/data-center-context.md) for the full picture.

---

## Current coverage — Kent & Barry County

**23 bodies | 8,000+ meeting records | 140+ sub-bodies**

| County | Bodies | Records |
|---|---|---|
| Kent County | 16 (incl. Grandville) | ~7,400+ |
| Barry County | 7 | ~3,000+ |

<details>
<summary>Full body list</summary>

**Kent County**
- Kent County Board of Commissioners
- Grand Rapids City Commission (PrimeGov)
- East Grand Rapids City Commission (CivicEngage)
- City of Kentwood (Revize CMS)
- City of Wyoming — 16 sub-bodies (DNN)
- City of Grandville (Ameriscan DoD)
- City of Rockford (Revize CMS)
- City of Lowell (Revize CMS)
- Cascade Charter Township — 10 sub-bodies (MuniCMS)
- Ada Township — 6 sub-bodies (Ameriscan DoD)
- Alpine Charter Township (Revize CMS)
- Byron Township — 3 sub-bodies (Ameriscan DoD)
- Caledonia Charter Township (CivicEngage)
- Gaines Charter Township (Revize CMS)
- Grand Rapids Public Schools (BoardDocs)
- Forest Hills Public Schools (BoardBook)

**Barry County**
- Barry County Board of Commissioners — 97 sub-bodies (Revize CMS)
- Barry County Road Commission (WordPress)
- City of Hastings (WordPress)
- Hastings Charter Township (Static HTML)
- Thornapple Kellogg Schools (BoardDocs)
- Delton Kellogg Schools (BoardDocs)
- Hastings Area Schools — *pending Thrillshare scraper*

</details>

---

## Quick start

```bash
pip install httpx beautifulsoup4 pyyaml pdfplumber

# Run all bodies
python run.py --segment-dir output/mi

# Run a single county
python run.py --place "Kent County" --segment-dir output/mi
python run.py --place "Barry County" --segment-dir output/mi

# Date-filtered run
python run.py --start 2024-01-01 --segment-dir output/mi

# Extract content from accessible PDFs (vote records, case details, public comments)
python -m extract.pdf_extract --segment-dir output/mi

# Generate data center activity report
python -m tools.datacenter_report --segment-dir output/mi
```

---

## Data center tracking

The scraper pipeline has first-class support for tracking data center activity in local government records.

### What gets detected

**At scrape time** (from document titles and body names):
- `data-center` — agendas/minutes mentioning data centers, server farms, hyperscale facilities, colocation
- `moratorium` — discussions of temporary building permit pauses
- `tax-abatement` — Industrial Facilities Exemption (PA 198), MEGA credits, tax incentive requests
- `energy` — megawatt-scale discussions, substation upgrades, Consumers Energy capacity requests

**After PDF extraction** (from document text):
- Planning/zoning case numbers with applicant, address, parcel, and requested action
- Topics tagged per case: `data-center`, `moratorium`, `rezoning`, `special-use`, `site-plan`, `variance`, `energy`, `tax-abatement`
- Vote records: mover, seconder, yeas/nays, result
- Public comment records: who spoke, their address, what they said

### Running the report

```bash
# Full report across both counties
python -m tools.datacenter_report --segment-dir output/mi

# Kent County only, since 2024
python -m tools.datacenter_report --segment-dir output/mi --county kent --since 2024-01-01

# Just moratorium discussions
python -m tools.datacenter_report --segment-dir output/mi --tag moratorium

# Machine-readable JSON (for further analysis or visualization)
python -m tools.datacenter_report --segment-dir output/mi --format json
```

### Background and community context

See [`docs/data-center-context.md`](docs/data-center-context.md) for:
- What's happening in West Michigan right now
- Questions every community should be asking (costs, benefits, process)
- The spectrum of community responses (moratoriums, zoning standards, conditions)
- Energy and water impact analysis
- How to engage at Planning Commission meetings

---

## Adding a body

**If it's on a supported platform** (CivicEngage, PrimeGov, BoardDocs, BoardBook, Ameriscan DoD), add an entry to `registry/michigan.yaml`:

```yaml
- name: "Vergennes Township Board"
  org_slug: "vergennes-township-mi"
  place: "Vergennes Township"
  level: township
  platform: civicengage
  platform_url: "https://www.vergennestownship.org/AgendaCenter"
  priority: 2
```

**If it's a custom site**, also write a scraper in `scrapers/direct/` and register it in `DIRECT_SCRAPERS` in `run.py`. See `scrapers/direct/hastings_township.py` for the simplest example, `scrapers/direct/ada_township.py` for the Ameriscan DoD pattern.

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for the full guide.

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
  "tags": ["agenda", "planning-commission", "zoning", "data-center"]
}
```

After PDF extraction, records may also contain an `extracted` field:

```json
{
  "extracted": {
    "page_count": 14,
    "cases": [
      {
        "case_number": "26-0042",
        "applicant": "Example Data Center LLC",
        "address": "7200 Cascade Rd SE",
        "parcel": "41-18-28-200-001",
        "requested_action": "Special Use Permit for data center computing campus",
        "topics": ["data-center", "special-use"]
      }
    ],
    "vote_records": [
      { "mover": "Smith", "seconder": "Jones", "yeas": 4, "nays": 2, "result": "MOTION CARRIED" }
    ],
    "public_comments": [
      { "name": "Jane Resident", "address": "123 Main St", "topic": "expressed concerns about noise and water use" }
    ]
  }
}
```

`asset_type`: `agenda` | `minutes` | `packet` | `notice` | `document`

Tags: see `normalize/tagger.py` for the full vocabulary, including body-type tags (`planning-commission`, `zba`, `township-board`, etc.) and topic tags (`data-center`, `moratorium`, `zoning`, `tax-abatement`, `energy`, etc.).

---

## Docs

| Document | Contents |
|---|---|
| [`docs/data-center-context.md`](docs/data-center-context.md) | West Michigan AI data center debate: costs, benefits, community responses, how to engage |
| [`docs/project-overview.pdf`](docs/project-overview.pdf) | Project overview, V1 coverage, roadmap |
| [`docs/technical-reference.pdf`](docs/technical-reference.pdf) | Output schema, tag vocabulary, PDF extraction, platform internals, CLI reference |
| [`docs/contributor-guide.pdf`](docs/contributor-guide.pdf) | How to add a body, write a scraper, add officials data |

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

---

## Contributing

opencommunity-scrapers grows by community contribution. Every township Planning Commission added is civic infrastructure for the people who live there. Every scraper written by someone who cares about their community is a multiplier for everyone who follows.

We especially want help with:
- Adding Kent and Barry County townships not yet covered (Vergennes, Solon, Oakfield, Sparta, Nelson, Byron, Assyria, etc.)
- Improving keyword detection for data center and moratorium language specific to West Michigan permit applications
- Building the Thrillshare platform scraper (needed for Hastings Area Schools)
- Connecting vote records to the officials seed layer so votes can be attributed to named commissioners by name over time

See [`CONTRIBUTING.md`](CONTRIBUTING.md). **GitHub:** [github.com/debatablellc/opencommunity-scrapers](https://github.com/debatablellc/opencommunity-scrapers)
