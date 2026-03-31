# OpenCommunity — Start Here

You don't need to know how to code to understand what this project does or why it matters. Start here.

---

## The short version

Every city council, township board, county commission, and school board in Michigan is legally required to post their meeting agendas and minutes online. Most of them do. Almost no one reads them — because tracking dozens of different websites, each with a different format and schedule, is a full-time job that nobody has.

OpenCommunity does that job automatically. It reads the documents, extracts what matters, and makes it searchable — so a journalist, a resident, or a researcher can find out what's happening in their community without spending hours hunting through government websites.

---

## A real story

In March 2026, three companies filed applications to build data centers in Cascade Township, Michigan — a suburb of Grand Rapids. The township board voted to halt all new data center construction for six months while they figured out what to do.

This vote happened. It was a real decision that affected real people and real businesses. The applicants' names were in the meeting packet — a 156-page PDF that the township posted to their website.

Nobody covered it. It wasn't in the newspaper, wasn't on TV, wasn't anywhere.

OpenCommunity found it automatically. Within hours of that PDF going live, the system had extracted the case numbers, the applicant names, the vote record ("moved by Trustee Shipley — motion carried unanimously"), and formatted it into a story brief.

That's useful. But here's what's more useful:

**The system also caught the agenda before the meeting happened.**

Forty-eight hours before that vote, the township posted their agenda. OpenCommunity surfaced it: "Township Board meets Tuesday — data center moratorium discussion on the agenda." That's the window where a resident can show up. Where a journalist can make calls. Where something can actually change.

That's what this project is built for.

---

## What it finds — recent examples

These were surfaced automatically in the last 90 days. None were reported elsewhere.

| What happened | Where | When |
|---|---|---|
| 6-month construction halt on data centers; 3 pending applications | Cascade Township Board | March 2026 |
| $215 million mixed-use development approved | Ada Township Planning Commission | November 2025 |
| $20 million opioid settlement — $855K allocated to county prevention programs | Kent County Executive Committee | February 2026 |
| City Commission approved major solar and renewable natural gas deals | Grand Rapids City Commission | January 2026 |
| Township held both a regular and special planning meeting every single month for 7+ months | Grattan Township | Aug 2025–Mar 2026 |
| 7 school districts: actively posting agendas but no meeting minutes for months | Cross-jurisdiction analysis | — |
| $6.5 million brownfield redevelopment approved | Wyoming City Council | March 2026 |

All of these came from PDFs. Most of them came from documents that were publicly posted and never read.

---

## What it does with the documents

When the system finds a PDF, it doesn't just save a link to it. It reads the document and pulls out:

- **Case numbers and applicant names** — so you can search for "Finko LLC" and find every document across every jurisdiction that mentions that applicant
- **Dollar amounts with context** — "$61,818.75 for the Local Roads Program contract"
- **Vote records** — who moved, who seconded, how many yeas and nays, whether it carried
- **Public comment** — who spoke, whether they were in favor or opposed, what they said

This is the difference between knowing "a meeting happened" and knowing "a 4-2 vote approved a $215 million development, 11 residents spoke in opposition, and the attorney for the applicant was present."

---

## What it does before the meeting

Meeting agendas typically get posted 48-72 hours before the meeting. The system catches them as soon as they appear and can:

- Send a "Meeting Alert" post for Facebook or NextDoor: *"Ada Township Board meets Thursday. Agenda includes budget amendment and rezoning request. Link →"*
- Generate an iCal file so residents can subscribe to upcoming meeting dates in their calendar app
- Surface Zoom or Teams links when they appear in agenda documents

The goal is simple: give people enough notice to actually attend. Most public meetings are sparsely attended not because people don't care but because they didn't know.

---

## Who this is for

### Community members
You want to know what your township board is voting on before it happens. You want to know if your school board is actually posting its meeting minutes. You want to search for anything that mentions your neighborhood, your street, or a company you've heard about.

### Journalists and local reporters
You want to cover 43 jurisdictions without 43 tabs open. You want story leads that come to you, already sourced, with the primary document linked. You want to run a search for "tax abatement" across all of Kent County at once and see every result from the last two years.

### Civic technologists and developers
The full pipeline is open source (MIT license). The platform scrapers work for any state. The data exports to DuckDB or Parquet. Adding a new community is 6 lines of YAML if they're on a supported platform. See [CONTRIBUTING.md](../CONTRIBUTING.md).

### AI and data teams
Local civic data at this granularity — structured, normalized, linked to primary sources — is not available through any other feed. This covers the layer that sits below state legislation (OpenStates) and above individual unstructured government portals. 2,374 records, 801 PDFs fully extracted, updated twice daily.

---

## What's in the dataset right now

**43 government bodies** across Michigan, including:

- Kent County Board of Commissioners and its committees
- 8 cities: Grand Rapids, Kentwood, Wyoming, Grandville, Rockford, Lowell, East Grand Rapids, Hastings
- 15 townships: Cascade, Ada, Alpine, Byron, Caledonia, Gaines, Grattan, Algoma, Cannon, and more
- 12 school districts: Forest Hills, Byron Center, Cedar Springs, Grand Rapids Public Schools, and others
- 12 counties statewide: Barry, Ottawa, Grand Traverse, Muskegon, Monroe, Montcalm, Berrien, and more

**2,374 meeting records** — agendas, packets, and minutes going back several years.

**801 PDFs fully extracted** — case numbers, applicants, dollar amounts, vote records, public comment text.

---

## Current limitations

This is an honest assessment of where the project stands today:

- **Coverage is concentrated in Kent and Barry County.** Statewide bodies (Ottawa, Muskegon, Grand Traverse) are in the dataset but less thoroughly scraped.
- **BoardDocs school districts require authentication** for PDF download — those records are collected but not extracted.
- **Virtual attendance links** (Zoom, Teams) are not yet automatically extracted from agenda documents. This is the next major feature.
- **Vote attribution** (connecting vote records to named officials over time) is built but not yet connected to a public-facing view.
- **Michigan only** for now. The platform scrapers work in any state; only the registry is Michigan-specific.

---

## Get started

```bash
git clone https://github.com/debatablellc/opencommunity-scrapers
cd opencommunity-scrapers
pip install -r requirements.txt

# See upcoming meetings this week
python -m tools.report_calendar --segment-dir output/mi

# Search the current dataset
python -m tools.search --interactive --segment-dir output/mi

# Generate a news briefing
python -m tools.digest --segment-dir output/mi --since 7
```

For the full tool reference — search, alerts, newsletters, reports, DuckDB queries — see the [User Guide](user-guide.md).

To add your community to the dataset, see [CONTRIBUTING.md](../CONTRIBUTING.md). If your municipality uses CivicEngage, CivicClerk, CivicWeb, BoardDocs, BoardBook, PrimeGov, Revize, Ameriscan, or Foxbright, you can add it in about 5 minutes with no code.

---

**Questions?** Open an issue on GitHub. Coverage requests, broken scrapers, and story tips welcome.

**Website:** [opencommunityproject.org](https://opencommunityproject.org)
