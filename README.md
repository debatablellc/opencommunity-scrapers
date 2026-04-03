# OpenCommunity

[![CI](https://github.com/debatablellc/opencommunity-scrapers/actions/workflows/scrape.yml/badge.svg)](https://github.com/debatablellc/opencommunity-scrapers/actions)
[![Tests](https://img.shields.io/badge/tests-176%20passing-brightgreen.svg)](tests/)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> Every day, your local government votes on things that affect your life. The records are public. Almost no one reads them. This tool reads them automatically.

---

## What this does

OpenCommunity scrapes meeting agendas, packets, and minutes from 200+ Michigan local government websites — townships, counties, school boards, city councils — twice a day. It reads the PDFs, extracts case numbers, vote results, applicant names, and dollar amounts, and makes it all searchable.

The result: we know a township is voting on a data center moratorium **5 days before the vote**, from the agenda. Not from the news. Not from meeting minutes published 2 weeks after. From the agenda, before anyone else is paying attention.

**Right now in the live dataset:**
- 14,000+ meeting records across Michigan, Ohio, and Indiana
- 800+ PDFs fully extracted (votes, case numbers, public comment text)
- Runs twice daily via GitHub Actions — [check the CI status here](https://github.com/debatablellc/opencommunity-scrapers/actions)

---

## Start here — what can I do right now?

### I don't write code — what can I do?

**Add a government body (no code required).**

Every government body we track is a 7-line YAML entry. If there's a township, school board, or city council that isn't in the list, you can add it yourself:

```yaml
- name: "Vergennes Charter Township Board"
  org_slug: "vergennes-township-mi"
  place: "Vergennes Township"
  level: township
  platform: civicengage
  platform_url: "https://www.vergennestownship.org/AgendaCenter"
  priority: 2
```

Open `registry/michigan.yaml`, add the entry, open a pull request. That's it. See [CONTRIBUTING.md](CONTRIBUTING.md) for the walkthrough — it's genuinely just YAML.

**Verify a scraper is working.**

Go to [GitHub Actions](https://github.com/debatablellc/opencommunity-scrapers/actions). If a job is red, something broke. Click it, look at the logs, open an issue describing what you see. You don't need to fix it — just report it clearly.

**Check that a body's data looks right.**

Open `output/mi/{level}/{org-slug}/meetings.json`. Does the data look reasonable — dates, titles, URLs? If something looks wrong (all dates are the same, titles are garbled, the list is empty when it shouldn't be), open an issue.

---

### I write code — where do I start?

**Quick start:**
```bash
git clone https://github.com/debatablellc/opencommunity-scrapers
cd opencommunity-scrapers
pip install -r requirements.txt

# See what's in the current dataset
python -m tools.report_calendar --segment-dir output/mi

# Search everything interactively
python -m tools.search --interactive --segment-dir output/mi

# Generate a news briefing
python -m tools.digest --segment-dir output/mi --since 7
```

**The best first contributions are in [ROADMAP.md](ROADMAP.md).** The section "Good first issues" lists specific, scoped tasks with clear acceptance criteria.

**Run tests before submitting anything:**
```bash
pytest tests/ -v
```
176 tests, runs in ~2 seconds, no network calls. If tests pass, the schema and registry are intact.

---

## How to know if things are working (observability)

**CI badge** at the top of this file — green means the last scrape completed. Red means something broke. Click it to see which step failed.

**The dashboard** shows everything the system found, in one HTML file:
```bash
python -m tools.dashboard --segment-dir output/mi --output reports/dashboard.html
```
Open `reports/dashboard.html`. If meetings are showing up, bodies are active, and the coverage date range is recent — it's working. If something looks stale or empty, the data has a problem.

**Quality signals to look for in the dashboard:**
- Transparency grades — bodies with Grade F have agendas but no minutes. That's either a scraper problem or a real transparency problem worth investigating.
- "Gone quiet" story leads — if a body suddenly has no new records for 60+ days, the scraper may be broken or the government stopped publishing.
- Upcoming meetings with TONIGHT/TOMORROW tags — if you know about a meeting that isn't showing up, the scraper may have missed something.

---

## What this found automatically — March 2026

Every story below came from a PDF that received zero media coverage:

| Story | What happened | Source |
|---|---|---|
| **Cascade Township data center moratorium** | 6-month halt on new permits; 3 applications pending | Board packet, Mar 11, 2026 |
| **Kent County $20M opioid settlement** | $855K to prevention programs in FY26, through 2038 | Executive Committee minutes |
| **Ada Township $215M development** | Mosaic Properties PUD approved | Planning Commission, Nov 2025 |
| **Grand Rapids solar + RNG energy deals** | City Commission approved renewable energy procurement | City Commission packet |
| **7 school districts: no minutes posted** | Active bodies publishing agendas but zero minutes | Cross-jurisdiction analysis |
| **Wyoming $6.5M brownfield** | Plan approved at 3738 52nd Street SE | City Council records |

---

## Three things the tools do

### 1. See what's happening before the vote

```bash
# Meetings this week with notable tags
python -m tools.report_calendar --segment-dir output/mi

# Social media posts for upcoming meetings, ready to paste
python -m tools.report_calendar --segment-dir output/mi --format social
```

### 2. Search and analyze

```bash
# Interactive search across all bodies
python -m tools.search --interactive --segment-dir output/mi

# News briefing for the last 7 days
python -m tools.digest --segment-dir output/mi --since 7 --format html --output briefing.html
```

The search is across primary sources — case numbers, applicant names, dollar amounts, vote text, public comment names. After PDF extraction, a search for "Finko" finds every document across every jurisdiction that names that applicant.

### 3. Alert on new items

```bash
# Output new notable items since last run
python -m tools.alert --segment-dir output/mi --checkpoint output/alert_state.json
```

The CI runs this on every scrape. When `DEBATABLE_WEBHOOK_URL` is set in GitHub Actions secrets, it POSTs alerts to the editorial repo automatically and creates story leads as GitLab issues.

---

## DuckDB — for analysis

The full dataset is in `output/opencommunity.duckdb`. Query it directly:

```bash
duckdb output/opencommunity.duckdb

# Every body that discussed data centers
SELECT DISTINCT place, body_name, meeting_date FROM dc_activity ORDER BY meeting_date DESC;

# Bodies that haven't posted minutes in 6 months
SELECT org_slug, MAX(meeting_date) last_seen
FROM meetings WHERE asset_type = 'minutes'
GROUP BY 1 HAVING last_seen < CURRENT_DATE - INTERVAL 6 MONTHS;
```

Pre-built views: `dc_activity`, `planning_records`, `extracted_records`, `virtual_meetings`.

---

## Adding a body

For any supported platform — just a YAML entry in `registry/michigan.yaml`:

```yaml
- name: "Vergennes Charter Township Board"
  org_slug: "vergennes-township-mi"
  place: "Vergennes Township"
  level: township
  platform: civicengage
  platform_url: "https://www.vergennestownship.org/AgendaCenter"
  priority: 2
```

For a custom site, write a scraper in `scrapers/direct/` — the simplest example is `scrapers/direct/hastings_township.py` (~50 lines of straightforward HTML parsing). See [CONTRIBUTING.md](CONTRIBUTING.md).

**Supported platforms** (any body on these platforms = YAML only, no code):

| Platform | Used by |
|---|---|
| CivicEngage | Cities and municipalities statewide |
| CivicClerk / Granicus | Plainfield Township and many others |
| CivicWeb (iCompass) | Townships and smaller cities |
| Legistar (Granicus) | Detroit, Ann Arbor, Grand Rapids, Columbus, and hundreds of large cities nationally |
| BoardDocs | School boards, county commissions |
| PrimeGov | Grand Rapids and larger cities |
| Ameriscan Documents-on-Demand | Townships, smaller cities |
| Revize / Foxbright | Kent County cities and school districts |

---

## Multi-state expansion

The scrapers are state-agnostic. Ohio and Indiana are already in the repo:

```bash
python run.py --registry registry/ohio.yaml --segment-dir output/oh
python run.py --registry registry/indiana.yaml --segment-dir output/in
```

Adding a new state = writing a registry YAML. No code changes to the scrapers.

---

## Docs

| Document | What's in it |
|---|---|
| [CONTRIBUTING.md](CONTRIBUTING.md) | How to add a body or write a new scraper — step by step |
| [ROADMAP.md](ROADMAP.md) | What needs doing, what's good for first contributions |
| [docs/user-guide.md](docs/user-guide.md) | Every tool explained, with examples |
| [docs/for-newcomers.md](docs/for-newcomers.md) | What OpenCommunity is, why it matters, real story examples |

---

## License

MIT. Data is sourced from public government records.

**GitHub:** [github.com/debatablellc/opencommunity-scrapers](https://github.com/debatablellc/opencommunity-scrapers)
