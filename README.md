# OpenCommunity

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![CI](https://github.com/debatablellc/opencommunity-scrapers/actions/workflows/scrape.yml/badge.svg)](https://github.com/debatablellc/opencommunity-scrapers/actions)
[![Tests](https://img.shields.io/badge/tests-171%20passing-brightgreen.svg)](tests/)
[![Bodies](https://img.shields.io/badge/government%20bodies-202%20MI%20%7C%2021%20OH%20%7C%2015%20IN-green.svg)](registry/michigan.yaml)

> Civic intelligence for local government — scraping, extracting, and publishing meeting records so the public actually knows what's happening before the vote.

---

## The problem

Your local government makes the decisions that shape your life — where a warehouse gets built, whether your neighborhood gets broadband, how your tax dollars are spent. Those decisions happen in public meetings. The records are legally required to be online. Almost no one reads them.

Not because people don't care. Because tracking 84+ different bodies across 84+ different websites, each with its own format, URL pattern, and meeting schedule, is a full-time job.

In March 2026, three companies filed applications to build data centers in Cascade Township, Michigan. The township board voted on a 6-month construction moratorium. The applicants were named in the meeting packet — a 156-page PDF that received zero media coverage. OpenCommunity found it automatically, extracted the case numbers, applicant names, and vote record, and had a story brief ready within hours.

That's the retrospective story. But here's the more important one:

**The system also works before the vote.**

When Cascade Township posted the agenda for that meeting, OpenCommunity surfaced it 48 hours early: "Township Board meets Tuesday. Agenda includes data center moratorium discussion." That's the window where a resident can actually show up. Where a journalist can make calls. Where something can change.

---

## What it does

OpenCommunity scrapes every meeting agenda, packet, and minutes document from 88+ Michigan local governments — city councils, township boards, county commissions, school boards — twice daily. It extracts structured data from PDFs: case numbers, applicant names, dollar amounts, vote records, who spoke at public comment and what they said. It formats that data into social media posts, HTML newsletters, iCal feeds, and a queryable DuckDB/Parquet dataset.

**Right now in the live dataset:**

| Stat | Count |
|---|---|
| Government bodies actively scraped | 202 (Michigan) + 21 Ohio beta + 15 Indiana beta |
| Total meeting records | 14,000+ (from live dataset) |
| PDFs fully extracted (cases, votes, comments) | 801+ (from live dataset) |
| Upcoming meetings with published agendas | updated twice daily |
| States with registries | Michigan (active), Ohio (beta), Indiana (beta) |
| Counties covered | Kent, Barry, Ottawa, Grand Traverse, Muskegon, Allegan, Ionia, Newaygo, Mason, Oceana, Wexford, Mecosta, Isabella, Macomb, Wayne, Livingston, Oakland, Washtenaw, Leelanau, Benzie, Manistee, Charlevoix, Emmet, Antrim, and more |

Updated twice daily from a live deployment.

---

## Three things this enables

### 1. Know what's happening before the vote

```bash
# What's on the agenda this week?
python -m tools.report_calendar --segment-dir output/mi

# Social posts for upcoming meetings (ready to paste)
python -m tools.report_calendar --segment-dir output/mi --format social

# iCal file — subscribe in Google Calendar or Outlook
python -m tools.report_calendar --segment-dir output/mi --format ical --output upcoming.ics
```

Sample output:
```
── TOMORROW — Wednesday, April 2 ──

  CASCADE TOWNSHIP  |  Planning Commission
  Cascade Township Planning Commission Agenda 2026-04-02  [data-center, special-use]
  🔗 https://www.cascadetwp.com/...

  ADA TOWNSHIP  |  Township Board
  Ada Township Board Agenda 2026-04-02  [budget, housing]
  🔗 https://adatwpmi.documents-on-demand.com/...
```

The most effective civic posts go up 24-48 hours before a meeting — when residents can still attend, and officials can still be reached.

### 2. Search and analyze what happened

```bash
# Interactive search across all 84+ bodies
python -m tools.search --interactive --segment-dir output/mi

# Weekly story briefing (terminal)
python -m tools.digest --segment-dir output/mi --since 7

# HTML newsletter ready to send
python -m tools.digest --segment-dir output/mi --format html --output newsletter.html

# Social posts for this week's notable actions
python -m tools.digest --segment-dir output/mi --format social --since 7
```

After PDF extraction, you're searching primary sources — case numbers, applicant names, parcel addresses, vote records with mover and seconder, public comment text by named speaker. A search for "Finko" finds every document across every jurisdiction that names that applicant.

```sql
-- DuckDB: every body that discussed data centers
SELECT DISTINCT body_name, meeting_date, title
FROM dc_activity ORDER BY meeting_date DESC;

-- Bodies that haven't posted minutes in 6 months (transparency gap)
SELECT org_slug, MAX(meeting_date) last_minutes
FROM meetings WHERE list_contains(tags, 'minutes')
GROUP BY 1 HAVING last_minutes < CURRENT_DATE - INTERVAL 6 MONTHS;

-- Tag co-occurrence: what shows up alongside 'data-center'?
SELECT co_tag, COUNT(*) n
FROM (SELECT UNNEST(tags) AS co_tag FROM meetings WHERE list_contains(tags, 'data-center'))
GROUP BY 1 ORDER BY 2 DESC;
```

### 3. Distribute and monitor automatically

GitHub Actions runs the full pipeline twice daily: scrape → extract PDFs → export. The workflow produces fresh DuckDB and Parquet exports on every run and can post alerts to a webhook.

```bash
# Alert on new notable items since last run
python -m tools.alert --segment-dir output/mi --checkpoint output/alert_state.json

# FOIA tracking report
python -m tools.foia --segment-dir output/mi --format html --output reports/foia.html

# Transparency scorecard (who's posting minutes, who isn't)
python -m tools.report_transparency --segment-dir output/mi
```

---

## Stories found automatically — March 2026

| Story | What happened | Source |
|---|---|---|
| **Cascade Township data center moratorium** | 6-month halt on new construction; 3 applications pending | Board packet, Mar 11, 2026 |
| **Kent County $20M opioid settlement** | $855K to prevention programs in FY26, through 2038 | Executive Committee minutes |
| **Ada Township $215M development** | Mosaic Properties / Oxbow Ada LLC PUD approved | Planning Commission, Nov 2025 |
| **Grand Rapids solar + RNG energy deals** | City Commission approved renewable energy procurement | City Commission packet |
| **Grattan Township double meetings** | Regular + special planning meetings every month for 7+ months | CivicWeb records |
| **7 school districts: no minutes posted** | Active bodies publishing agendas but zero minutes | Cross-jurisdiction analysis |
| **Wyoming $6.5M brownfield** | Plan approved at 3738 52nd Street SE | City Council records |

None of these were reported elsewhere. All came from PDFs.

---

## Testing

```bash
pip install pytest
pytest tests/ -v
```

93 tests covering the data schema, topic tagger, HTML date parser, registry integrity
(no duplicate slugs, all platforms importable), and scraper wiring for all 11 platform
scrapers and 25 direct scrapers. Tests run in ~1 second — no network calls.

---

## Quick start

```bash
git clone https://github.com/debatablellc/opencommunity-scrapers
cd opencommunity-scrapers
pip install -r requirements.txt

# See what meetings are coming up this week
python -m tools.report_calendar --segment-dir output/mi

# Search the current dataset interactively
python -m tools.search --interactive --segment-dir output/mi

# Generate a news briefing
python -m tools.digest --segment-dir output/mi --since 7
```

To run the scrapers and build your own dataset:

```bash
# All bodies, last 30 days
python run.py --segment-dir output/mi

# Single body
python run.py --slug cascade-township-mi --segment-dir output/mi

# Then extract PDFs
python -m extract.pdf_extract --segment-dir output/mi --skip-existing
```

### Docker (zero setup)

```bash
docker build -t opencommunity-scrapers:latest .
docker run --rm -v $(pwd)/output:/output opencommunity-scrapers:latest
```

---

## Platform coverage

Any government body on these platforms can be added with a short YAML entry — no code required:

| Platform | Used by |
|---|---|
| CivicEngage | Cities and municipalities statewide |
| CivicClerk (Granicus) | Plainfield Township and many others |
| CivicWeb (iCompass) | Algoma, Cannon, Grattan, Lowell Charter townships |
| **Legistar (Granicus)** | **Detroit, Ann Arbor, Lansing, Flint (MI); Columbus (OH); Chicago, NYC, and hundreds more nationwide** |
| BoardDocs | School boards, county commissions |
| BoardBook | School boards |
| PrimeGov | Grand Rapids and larger cities |
| Ameriscan Documents-on-Demand | Townships, smaller cities |
| Revize CMS | Cities and townships |
| Foxbright CMS | Kent County school districts |
| Granicus RSS | Classic Granicus portals |

Direct scrapers (custom Python) cover another 20+ bodies that use one-off CMS platforms. The normalized `MeetingAsset` schema and PDF extractor are platform-agnostic — only the registry is state-specific.

---

## Output schema

```json
{
  "org_slug":     "cascade-township-mi",
  "body_name":    "Cascade Township Board of Trustees",
  "place":        "Cascade Township",
  "state":        "mi",
  "level":        "township",
  "asset_type":   "packet",
  "meeting_date": "2026-03-11",
  "title":        "Cascade Township Board of Trustees Packet 2026-03-11",
  "url":          "https://www.cascadetwp.com/...",
  "scraped_at":   "2026-03-11T10:00:00Z",
  "tags":         ["data-center", "moratorium", "township-board", "packet"]
}
```

After PDF extraction, records gain an `extracted` field with structured content:

```json
{
  "extracted": {
    "page_count": 156,
    "cases": [
      {
        "case_number": "25-2087",
        "applicant":   "Finko LLC",
        "address":     "...",
        "requested_action": "Special Use Permit — data center computing campus"
      }
    ],
    "vote_records": [
      { "mover": "Trustee Shipley", "result": "MOTION CARRIED UNANIMOUSLY" }
    ],
    "dollar_amounts": [
      { "amount": "$61,818.75", "context": "Local Roads Program contract..." }
    ],
    "public_comments": [
      { "name": "Jane Resident", "topic": "expressed concerns about noise and water use" }
    ]
  }
}
```

---

## Docs

| Document | Audience | Contents |
|---|---|---|
| [`docs/for-newcomers.md`](docs/for-newcomers.md) | Everyone | What OpenCommunity is, real story examples, why it matters |
| [`docs/user-guide.md`](docs/user-guide.md) | All users | Complete guide to every tool: calendar, search, digest, alerts, reports, DuckDB |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | Contributors | How to add a new body (YAML entry) or write a new scraper |
| [`ROADMAP.md`](ROADMAP.md) | Contributors | Open issues, good first PRs, near-term priorities |

Example outputs from the March 2026 dataset:

| File | What it is |
|---|---|
| [`examples/digest_newsletter.html`](examples/digest_newsletter.html) | HTML email newsletter with debatable branding |
| [`examples/digest_social.txt`](examples/digest_social.txt) | Social media posts, ready to paste |
| [`examples/digest_brief.txt`](examples/digest_brief.txt) | Internal news briefing (terminal format) |
| [`examples/newsletter.pdf`](examples/newsletter.pdf) | Story-forward PDF newsletter |

---

## Adding a body

For any supported platform, it's a YAML entry:

```yaml
- name: "Vergennes Charter Township Board"
  org_slug: "vergennes-township-mi"
  place: "Vergennes Township"
  level: township
  platform: civicengage
  platform_url: "https://www.vergennestownship.org/AgendaCenter"
  priority: 2
```

For a custom site, write a scraper in `scrapers/direct/` — the simplest example is `scrapers/direct/hastings_township.py` (static HTML, ~50 lines). See [CONTRIBUTING.md](CONTRIBUTING.md).

---

## Who uses this data

- **Local journalists** — story leads, source documents, cross-jurisdiction search, auto-generated briefs
- **Civic technologists** — DuckDB/Parquet export, open MIT license, platform scrapers reusable in any state
- **AI and data teams** — hyper-local civic data not available through any other structured feed; covers the layer below OpenStates (state legislation) and above individual government portals
- **Community members** — find out what your township or school board is voting on before it happens

---

## Multi-state expansion

The platform scrapers are state-agnostic. Adding a new state requires only a registry YAML — no code changes. Ohio and Indiana are already in the repository:

```bash
# Scrape Ohio bodies
python run.py --registry registry/ohio.yaml --segment-dir output/oh

# Scrape Indiana bodies
python run.py --registry registry/indiana.yaml --segment-dir output/in

# Or with make:
make scrape-oh
make scrape-in
make scrape-in SLUG=indianapolis-in
```

`registry/ohio.yaml` covers 21 bodies across Columbus, Cleveland, Cincinnati, Akron, and suburban metros. `registry/indiana.yaml` covers 15 bodies across Indianapolis, Fort Wayne, South Bend, and the Chicago-adjacent Lake County corridor. All are marked `# TODO verify` pending first live run.

The **Legistar scraper** (`scrapers/platforms/legistar.py`) is the key to rapid multi-state expansion. Hundreds of U.S. cities use Granicus Legistar — just point `platform_url` at `{client}.legistar.com` and the scraper handles the rest. Detroit, Ann Arbor, Columbus, Cleveland, Cincinnati, Indianapolis, South Bend, and Fort Wayne are all Legistar deployments.

The same pattern applies to Illinois (Chicago uses Legistar), Wisconsin (Milwaukee), or any other state. See [CONTRIBUTING.md](CONTRIBUTING.md) for the new-state walkthrough.

---

## Roadmap highlights

- **Ohio verification** — run `make scrape-oh` and confirm which of the 17 Ohio bodies return records; fix any that return 0
- **Vote attribution** — connect extracted vote records to named officials across time
- **Statewide Michigan expansion** — next priorities are Washtenaw and Oakland counties
- **Indiana / Illinois registries** — same scraper stack, new YAML

Full detail: [ROADMAP.md](ROADMAP.md)

---

## License

MIT. Data produced by the scrapers is sourced from public government records.

**GitHub:** [github.com/debatablellc/opencommunity-scrapers](https://github.com/debatablellc/opencommunity-scrapers)
**Website:** [opencommunityproject.org](https://opencommunityproject.org)
