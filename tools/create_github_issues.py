#!/usr/bin/env python3
"""
Create research-program GitHub issues on the opencommunity-scrapers public repo.

Usage:
    GH_TOKEN=your_pat python3 tools/create_github_issues.py
    # or:
    python3 tools/create_github_issues.py --token your_pat

Requires a GitHub Personal Access Token with repo scope (Issues: write).
Get one at: https://github.com/settings/tokens/new
"""
import argparse
import json
import os
import sys
import urllib.request
import urllib.error

REPO = "debatablellc/opencommunity-scrapers"
API = f"https://api.github.com/repos/{REPO}/issues"

ISSUES = [
    {
        "title": "Research: Document Ohio data center moratorium wave — 5 priority jurisdictions",
        "body": """Ohio has 125+ active data center moratoriums as of September 2026 (Ohio Capital Journal). The GKG currently covers 2 (Jerome Township and Van Wert City). This issue tracks adding 5 priority Ohio jurisdictions to the GKG evidence base.

**Target jurisdictions:**
- Licking County Commissioners (Columbus-area, multiple hyperscale applications)
- Shalersville Township, Portage County (moratorium extended Oct 2026)
- Allen County Commissioners, Lima area (Google data center, Perry Township I-1/I-2 rezoning)
- Weathersfield Township, Trumbull County (6-month moratorium, April 2026)
- Logan-Union-Champaign Regional Planning Commission (reviewed 28 township proposals Apr–Sep 2026)

**For each jurisdiction:**
1. Add a 7-line YAML entry to `registry/oh.yaml`
2. Run `python3 run.py --registry registry/oh.yaml --segment-dir output/oh --slug SLUG`
3. Run `python -m tools.gkg_scan --segment-dir output/oh` to surface Tier 1 documents
4. Write a GKG migration to `debatable-pl/db/migrations/oc/`

See [RESEARCH.md](./RESEARCH.md) for the investigation framework and GKG migration format.

**GKG context:** The Jerome Township → Van Wert City contrast (same state, same period, opposite outcomes) is the most compelling finding in the current dataset. More Ohio jurisdictions strengthen the pattern.
""",
        "labels": ["gkg-research", "ohio", "data-center"],
    },
    {
        "title": "Research: Licking County, OH — first Columbus-area data center application decision",
        "body": """Licking County, Ohio (east of Columbus) is the highest-priority uncovered Ohio jurisdiction for the data center governance research program. The Columbus metro has multiple hyperscale applications active in 2025-2026.

**Why this matters:**
- Licking County is the most populous Ohio county with documented active data center cases
- A decision here — approval, denial, or moratorium — would be the first documented Columbus-area outcome in the GKG
- Either outcome (approval like Van Wert, moratorium like Jerome Township) adds a third data point to the Michigan/Ohio pattern

**Task:**
1. Find the Licking County Commissioners meeting records platform (likely CivicEngage or BoardDocs)
2. Add to `registry/oh.yaml` with correct platform_url
3. Scrape and run `python -m tools.gkg_scan --segment-dir output/oh --slug licking-county-oh`
4. Document any Tier 1 findings (moratorium adoption, application decision, ordinance)

**Secondary:** Newark City Council (Licking County seat) may have separate jurisdiction over the application.
""",
        "labels": ["gkg-research", "ohio", "high-priority", "data-center"],
    },
    {
        "title": "Coverage: Lowell Charter Township, MI — 237-acre hyperscale under active review",
        "body": """Lowell Charter Township (Kent County, MI) has a 237-acre hyperscale data center under active site plan review. This case is listed in `kb_jurisdiction_policy` as `application-pending` and is the most significant pending Michigan case.

**Why this is a landmark:**
- It is the first site plan review proceeding after Cascade Township adopted its draft ordinance (Dec 2026)
- The outcome will establish whether Kent County's most advanced standards (1,000-ft setback, 60 dBC) set a regional precedent
- 237 acres is larger than any approved Michigan case in the GKG

**Task:**
1. Verify the scraper is capturing all Lowell Township Planning Commission documents
2. Run `python -m tools.gkg_scan --segment-dir output/mi --slug lowell-township-mi`
3. When a site plan decision is recorded: write a GKG migration documenting the decision, vote, and any conditions

The registry entry (`lowell-township-mi`) already exists. Focus is on monitoring for a Tier 1 decision event.
""",
        "labels": ["gkg-research", "michigan", "high-priority", "data-center"],
    },
    {
        "title": "Infrastructure: Run gkg_scan Ohio multi-jurisdiction after registry expansion",
        "body": """After adding 3-4 new Ohio registry entries (see #research-ohio-moratorium-wave), run a full Ohio gkg_scan and document findings.

**Commands:**
```bash
# Scrape all Ohio registry entries
python3 run.py --registry registry/oh.yaml --segment-dir output/oh

# Scan for GKG research candidates
python -m tools.gkg_scan --segment-dir output/oh --tier 1

# JSON output for structured review
python -m tools.gkg_scan --segment-dir output/oh --format json > /tmp/oh_scan.json
```

**Deliverable:** Post a comment on this issue with:
1. How many Tier 1 candidates surfaced
2. Which documents (title, URL, body name, meeting date) are highest priority for GKG migration
3. Which jurisdictions returned 0 documents (may need platform URL correction)

This is a research-ops issue — it doesn't require writing a migration, just running the scan and documenting the results.
""",
        "labels": ["tooling", "ohio", "research-ops"],
    },
    {
        "title": "Coverage: Indiana data center regulation — Hamilton County and emerging cases",
        "body": """Indiana is the third Midwest state in coverage (15 bodies in `registry/in.yaml`) but has no documented data center regulation cases in the GKG. Hamilton County (Noblesville area, north of Indianapolis) is the highest-priority Indiana target.

**Why Hamilton County:**
- Fast-growing Indianapolis exurb with pending hyperscale proposals (similar dynamic to Licking County OH)
- Noblesville is already in the registry and verified (54 assets scraped)
- Hamilton County Commissioners would be the zoning authority for unincorporated township applications

**Task:**
1. Add Hamilton County Commissioners to `registry/in.yaml` (find their meeting records platform)
2. Run the scraper and gkg_scan
3. Document any moratorium, application, or ordinance activity

**Secondary targets:** St. Joseph County (South Bend area) if any policy activity is found in news search.

See [RESEARCH.md](./RESEARCH.md) for the GKG investigation framework.
""",
        "labels": ["gkg-research", "indiana", "data-center", "new-state"],
    },
    {
        "title": "Docs: Add Research Program section to opencommunityproject.org",
        "body": """The OpenCommunity website currently presents as a scraper project. It should also describe the data center governance research program and how coverage feeds the Governance Knowledge Graph.

**Proposed Research section copy:**

> **Civic data as research infrastructure**
>
> OpenCommunity's scrapers don't just archive meeting records. They feed the [Governance Knowledge Graph](https://debatable.world) — a structured database of transferable policy patterns and primary-source evidence extracted from local government decisions.
>
> The current research focus is AI data center siting: how are local governments across Michigan, Ohio, and Indiana responding to hyperscale data center applications? As of December 2026, the GKG has documented 30 transferable policy claims across 12 jurisdictions — from Jerome Township, Ohio's first local moratorium (September 2025) to Cascade Township, Michigan's most advanced draft ordinance (December 2026).
>
> **How to contribute:** Any government body on a supported platform can be added in a 7-line YAML entry. Priority targets are listed as [GitHub issues with the `gkg-research` label](https://github.com/debatablellc/opencommunity-scrapers/labels/gkg-research).

**Task:** Add this section to the opencommunityproject.org website (GitHub Pages) and link to RESEARCH.md in the repo.
""",
        "labels": ["docs", "website", "research"],
    },
]


def create_issue(token: str, issue: dict) -> dict:
    data = json.dumps({
        "title": issue["title"],
        "body": issue["body"],
        "labels": issue.get("labels", []),
    }).encode()
    req = urllib.request.Request(
        API,
        data=data,
        headers={
            "Authorization": f"token {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="POST",
    )
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--token", default=os.environ.get("GH_TOKEN", ""),
                        help="GitHub PAT (or set GH_TOKEN env var)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print issues without creating them")
    args = parser.parse_args()

    if args.dry_run:
        for i, issue in enumerate(ISSUES, 1):
            print(f"\n--- Issue {i}: {issue['title']}")
            print(f"Labels: {', '.join(issue['labels'])}")
        print(f"\n{len(ISSUES)} issues would be created on {REPO}")
        return

    if not args.token:
        print("Error: provide --token or set GH_TOKEN env var", file=sys.stderr)
        print("Get a token at: https://github.com/settings/tokens/new", file=sys.stderr)
        sys.exit(1)

    for i, issue in enumerate(ISSUES, 1):
        print(f"Creating issue {i}/{len(ISSUES)}: {issue['title'][:60]}...", end=" ")
        try:
            result = create_issue(args.token, issue)
            print(f"#{result['number']} {result['html_url']}")
        except urllib.error.HTTPError as e:
            print(f"FAILED: {e.code} {e.reason}")
            if e.code == 422:
                print("  (label may not exist yet — create labels first or remove them)")

    print(f"\nDone. View issues at: https://github.com/{REPO}/issues")


if __name__ == "__main__":
    main()
