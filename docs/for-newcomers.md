# Welcome to OpenCommunity

**Your local government makes decisions that directly affect your life — where warehouses get built, whether your neighborhood gets broadband, how your tax dollars are spent, who gets a special deal. Those decisions happen in public meetings. The records are legally required to be posted online. Almost nobody reads them.**

OpenCommunity changes that.

---

## A real example

In March 2026, three companies applied for permits to build data centers in Cascade Township, Michigan. The township board voted on a 6-month moratorium halting all new data center construction. Two of the three applications were already in the pipeline when the vote happened.

Nobody covered this. It wasn't in any newspaper. The applicants were named in the meeting packet — a 40-page PDF posted to the township website that received zero media attention.

OpenCommunity found it automatically. The data center moratorium, the applicant names, the vote record, the public comments — all extracted from the packet and surfaced within hours of the document going live.

That's what this project does.

---

## What OpenCommunity collects

Meeting records from Michigan local governments:

- **County boards** — Kent County, Barry County, Berrien County
- **City commissions** — Grand Rapids, Kentwood, Wyoming, Grandville, Rockford, Lowell, East Grand Rapids, Hastings
- **Township boards** — Cascade, Ada, Alpine, Byron, Caledonia, Gaines, Grattan, Algoma, Cannon, Lowell Charter, Plainfield, and more
- **School boards** — Forest Hills, Byron Center, Cedar Springs, East Grand Rapids, and others statewide

For each, we collect every **agenda**, **meeting packet**, and **minutes document** — and for many of them, we extract the full text: case numbers, applicant names, dollar amounts, vote records, who spoke at public comment and what they said.

Currently: **2,600+ records across 50 jurisdictions**, updated twice daily.

---

## Why it matters

Local government is where the real decisions get made — not in Washington, not in Lansing. It's where:

- A warehouse developer files for a special use permit on land next to your neighborhood
- A township votes to ban a type of business before any residents know it's coming
- A school board approves a budget that cuts programs
- A county commission gives a tax break worth millions to a corporation

These are public records. They are supposed to be accessible. In practice, tracking 50 different bodies across 50 different websites — each with a different format, different URL pattern, different meeting schedule — is a full-time job. Nobody has time for it.

OpenCommunity automates the watching so humans can do the thinking.

---

## What you can do with this

### For community members
- Search for anything happening in your township or city: `python3 -m tools.search --interactive --segment-dir output/mi`
- Get a weekly briefing of notable actions: see the [examples folder](../examples/)
- Find out if your local government is actually posting its meeting minutes

### For journalists and reporters
- Run a search for any topic across all 50 jurisdictions at once
- Get notified automatically when something notable appears (data center, tax abatement, moratorium, zoning change)
- Pull a story brief with source documents already linked

### For civic technologists and developers
- Add your community in 6 lines of YAML — no code required for 90% of Michigan municipalities
- Build on top of the DuckDB or Parquet export
- The full pipeline is open source (MIT license)

---

## The three paths forward

### 1. Just use the data
Download the latest export, open it in DuckDB or Excel, and start asking questions. See [User Guide](user-guide.md) for how.

### 2. Add your community
If your township or city isn't covered, adding it takes about 5 minutes. Most Michigan municipalities use one of eight platforms we already support. See [Contributing](../CONTRIBUTING.md) → Path A.

### 3. Help us grow the story
We're a local news brand called **debatable** using this data to cover West Michigan civic issues. If you're a journalist, researcher, or community organizer who wants to use this data, reach out.

---

## What's in the data right now

Some stories the data surfaced automatically in the last 90 days:

| Story | What happened | Source |
|---|---|---|
| **Cascade Township data center moratorium** | 6-month construction halt, 3 pending applications | Board packet, Mar 11, 2026 |
| **Kent County $20M opioid settlement** | $855K to prevention programs in FY26, through 2038 | Executive Committee minutes |
| **Ada Township $215M development** | Mosaic Properties / Oxbow Ada LLC PUD approved | Planning Commission, Nov 2025 |
| **Grand Rapids solar + RNG energy deals** | City Commission approved renewable energy procurement | City Commission packet |
| **Grattan Township double meetings** | Both regular and special planning meetings every month for 7+ months | CivicWeb records |
| **7 school districts: no minutes** | Active bodies publishing agendas but zero minutes | Cross-jurisdiction analysis |
| **Wyoming $6.5M brownfield** | Plan approved at 3738 52nd Street SE | City Council records |

These were not reported anywhere else. They came from PDFs.

---

## Frequently asked questions

**Is this legal?** Yes. All records collected are public government documents legally required to be posted online under the Michigan Open Meetings Act.

**Who runs this?** OpenCommunity is a project of [debatable](https://opencommunityproject.org), a West Michigan local news brand focused on civic data journalism.

**How current is the data?** The scrapers run twice daily. Documents typically appear within hours of being posted to the government's website.

**Is this only Michigan?** For now, yes. The platform scrapers (which cover 90% of bodies) work for any state — only the registry is Michigan-specific. Expansion to other states is on the roadmap.

**Can I use this for my own project?** Yes. MIT license. The data comes from public records.

**My city isn't covered. What do I do?** See [CONTRIBUTING.md](../CONTRIBUTING.md). If your city uses CivicEngage, CivicClerk, CivicWeb, PrimeGov, BoardDocs, BoardBook, Revize, Ameriscan, or MuniCMS, you can add it yourself in 5 minutes.

---

## Get started

```bash
# Clone and install
git clone https://github.com/debatablellc/opencommunity-scrapers
cd opencommunity-scrapers
pip install -r requirements.txt

# Search what's in the current dataset (interactive mode)
python3 -m tools.search --interactive --segment-dir output/mi

# Generate a news briefing
python3 -m tools.digest --segment-dir output/mi --since 14

# See example outputs
open examples/newsletter.pdf         # PDF newsletter
open examples/digest_newsletter.html # HTML email newsletter
cat examples/digest_social.txt       # Social media posts
```

See the full [User Guide](user-guide.md) for everything the tools can do.
