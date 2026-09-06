# OpenCommunity

[![CI](https://github.com/debatablellc/opencommunity-scrapers/actions/workflows/scrape.yml/badge.svg)](https://github.com/debatablellc/opencommunity-scrapers/actions)
[![Tests](https://img.shields.io/badge/tests-176%20passing-brightgreen.svg)](t/)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Collect what your local government is doing. Machine-readable, backed by primary sources.**

OpenCommunity collects meeting records from any U.S. government body and extracts
structured data from the documents: agendas, minutes, notices, votes, dollar amounts.
It is the civic-data pipeline — scrape, normalize, extract, export, alert, feed.

> The local-AI Q&A terminal (**ASK** / **BROWSE**), vector search, and the
> editorial-synthesis reports now live in the **oc-ai** repo. This repo is the
> deterministic data layer they run on top of.

---

## Quick start

```bash
git clone https://github.com/debatablellc/opencommunity-scrapers
cd opencommunity-scrapers
pip install -r requirements.txt

# Scrape a body
python run.py --slug cascade-township-mi

# Extract structured data from the PDFs
python -m opencommunity.extract.pdf_extract --segment-dir output/mi --since-days 90 --skip-existing

# Export, alert on new items, generate the upcoming-meeting calendar
python -m tools.export   --segment-dir output/mi --output output/opencommunity --format both
python -m tools.alert    --segment-dir output/mi --min-score 4
python -m tools.report_calendar --segment-dir output/mi --format ical --output output/upcoming.ics
```

---

## Add your city

Most government sites run one of ten common platforms. Adding a body is a YAML entry:

```yaml
# registry/mi.yaml
- name: "Example City Commission"
  org_slug: example-city-mi
  platform: civicengage
  platform_url: https://examplecity.gov/AgendaCenter
```

Then `python run.py --slug example-city-mi`.

**Supported platforms:** Legistar · CivicEngage · BoardDocs · CivicClerk · BoardBook · CivicWeb · PrimeGov · Foxbright · Granicus · Revize · HTML

---

## Coverage

OpenCommunity works in any US state. Registry files exist for all 50 states — add
a body with a 7-line YAML entry and it scrapes immediately.

| State | Bodies | Status |
|-------|--------|--------|
| Michigan | 202 | Active — fully verified |
| Ohio | 22 | Active |
| Indiana | 15 | Active (partial) |
| All other states | — | Registry files ready, contributions welcome |

---

## Live example

[debatable.world](https://debatable.world) — a civic intelligence platform for Cascade Township, MI, built on this pipeline.

---

[Documentation](https://opencommunityproject.org/docs) · [opencommunityproject.org](https://opencommunityproject.org) · MIT License
