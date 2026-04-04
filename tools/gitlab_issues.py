"""
tools/gitlab_issues.py
----------------------
Creates GitLab story_seed issues in the marketing-and-creative project from
alert JSON output. Runs after the alert step in CI to close the scraper →
editorial pipeline loop automatically.

Each notable alert item (alert_score >= MIN_SCORE) becomes a GitLab issue
using the story_seed template format. Deduplication: if an issue with the same
primary source URL already exists in the project, the item is skipped.

Required env vars (set as GitHub Actions secrets):
  GITLAB_TOKEN        — GitLab personal or project access token (api scope)
  GITLAB_PROJECT_ID   — Numeric project ID for marketing-and-creative

Optional env vars:
  GITLAB_BASE_URL     — defaults to https://gitlab.com

Usage
-----
  python -m tools.gitlab_issues --alert-file output/alert_new_items.json
  python -m tools.gitlab_issues --alert-file output/alert_new_items.json --min-score 6
  python -m tools.gitlab_issues --alert-file output/alert_new_items.json --dry-run

Dependencies: stdlib only (urllib).
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

log = logging.getLogger("gitlab_issues")


# ---------------------------------------------------------------------------
# GitLab API helpers
# ---------------------------------------------------------------------------

def _api_request(
    method: str,
    url: str,
    token: str,
    data: dict | None = None,
    params: dict | None = None,
) -> dict | list:
    """Make a GitLab API request. Returns parsed JSON. Raises on HTTP errors."""
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"

    body = json.dumps(data).encode() if data else None
    headers = {
        "PRIVATE-TOKEN": token,
        "Content-Type": "application/json",
    }
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        body_text = exc.read().decode(errors="replace")
        raise RuntimeError(
            f"GitLab API {method} {url} → HTTP {exc.code}: {body_text}"
        ) from exc


def _get_existing_issue_urls(base_url: str, project_id: str, token: str) -> set[str]:
    """Return a set of all primary source URLs already present in open issues."""
    seen: set[str] = set()
    page = 1
    while True:
        issues = _api_request(
            "GET",
            f"{base_url}/api/v4/projects/{project_id}/issues",
            token,
            params={"labels": "seed", "state": "opened", "per_page": 100, "page": page},
        )
        if not issues:
            break
        for issue in issues:
            desc = issue.get("description", "") or ""
            # Look for the URL in the description (primary source URL field)
            for line in desc.splitlines():
                line = line.strip()
                if line.startswith("http") and "://" in line:
                    seen.add(line)
        if len(issues) < 100:
            break
        page += 1
    return seen


def _campaign_from_tags(tags: list[str]) -> str:
    """Map scraper tags to a Debatable campaign prefix."""
    tag_set = set(tags)
    if tag_set & {"data-center", "moratorium", "hyperscaler"}:
        return "dc"
    if tag_set & {"pfas", "contamination", "water-quality"}:
        return "pfas"
    if tag_set & {"road", "infrastructure", "millage", "transportation"}:
        return "rd"
    if tag_set & {"housing", "zoning", "affordable-housing"}:
        return "hous"
    if tag_set & {"school", "education", "millage"}:
        return "sf"
    if tag_set & {"ai", "artificial-intelligence", "surveillance"}:
        return "ai"
    return "general"


def _state_label(org_slug: str, level: str, place: str) -> str:
    """Derive a two-letter state label from org_slug or place."""
    for suffix in ["-mi", "-oh", "-in", "-wi", "-il"]:
        if org_slug.endswith(suffix):
            return suffix.lstrip("-")
    return "mi"  # default


def _account_routing(tags: list[str], state: str) -> str:
    """Suggest account routing based on tags and state."""
    national_tags = {"data-center", "pfas", "moratorium", "hyperscaler", "ai"}
    if set(tags) & national_tags:
        return "@debatable" + state + " + @debatableworld"
    return "@debatable" + state


def _time_sensitivity(item: dict) -> str:
    """Infer time sensitivity from alert score and meeting date proximity."""
    score = item.get("alert_score", 0)
    meeting_date = item.get("meeting_date", "")
    asset_type = item.get("asset_type", "")

    try:
        days_until = (date.fromisoformat(meeting_date) - date.today()).days
    except (ValueError, TypeError):
        days_until = 999

    if asset_type == "agenda" and 0 <= days_until <= 2:
        return "- [x] Breaking — publish within 2 hours"
    if asset_type == "agenda" and days_until <= 5:
        return "- [x] Time-sensitive — publish within 24–48 hours (event is upcoming)"
    if score >= 8:
        return "- [x] Time-sensitive — publish within 24–48 hours (event is upcoming)"
    return "- [x] Standard — publish within the week"


# ---------------------------------------------------------------------------
# Issue body builder
# ---------------------------------------------------------------------------

def _build_issue_body(item: dict) -> str:
    """Render a story_seed issue body from an alert item."""
    place = item.get("place", "Unknown")
    body_name = item.get("body_name", "Unknown")
    title = item.get("title", "(no title)")
    url = item.get("url", "")
    tags = item.get("tags", [])
    meeting_date = item.get("meeting_date", "")
    asset_type = item.get("asset_type", "agenda")
    alert_score = item.get("alert_score", 0)
    notable_tags = item.get("notable_tags", [])
    org_slug = item.get("org_slug", "")
    level = item.get("level", "")

    campaign = _campaign_from_tags(tags)
    state = _state_label(org_slug, level, place)
    routing = _account_routing(notable_tags or tags, state)
    time_sens = _time_sensitivity(item)

    tag_str = ", ".join(tags) if tags else "(none)"
    notable_str = ", ".join(notable_tags) if notable_tags else "(none)"

    return f"""## Story Seed

*(Auto-generated by opencommunity-scrapers CI — {date.today().isoformat()})*

---

### The hook

**What happened:** {asset_type.capitalize()} posted — {title}

**When:** {meeting_date or "(date unknown)"}

**Where:** {place} — {body_name}

**Primary source URL:**
{url}

**Secondary sources (optional):**

---

### Why it matters to Debatable

**Campaign relevance:** {campaign}

**Account routing:** {routing}

**Why this audience cares:**
*(Fill in: what does this mean for a resident who is paying attention but not a policy expert?)*

**Is there a broader pattern?**
*(Fill in: is this one community doing something others are watching? A precedent? A statewide trend?)*

---

### What the story needs

**Facts that need verification before publishing:**
- [ ] Fact: — source candidate:
- [ ] Fact: — source candidate:

**People or organizations involved:**
*(Fill in: names of officials, organizations, developers — without editorial characterization)*

**Time sensitivity:**
{time_sens}
- [ ] Evergreen — no hard deadline

**Hard deadline (if any):**

---

### Scraper metadata

- **Source feed:** opencommunity-scrapers / output/mi
- **Scraped at:** {date.today().isoformat()}
- **Feed category:** local-gov
- **State:** {state.upper()}
- **Alert score:** {alert_score} / 10
- **Notable tags:** {notable_str}
- **All tags:** {tag_str}
- **Org slug:** {org_slug}

---

### Next step

If this seed looks strong:
1. Assign this issue to a writer (human or Claude Code)
2. Writer creates `campaigns/{campaign}/stories/{campaign}_N.md` with frontmatter only
3. Update this issue with the story file path and change label to `~drafting`

If this seed needs more information before a story can be written, note what's missing and leave it in `~seed` status.

---

/label ~seed ~{campaign} ~{state}
"""


def _build_issue_title(item: dict) -> str:
    place = item.get("place", "?")
    body_name = item.get("body_name", "?")
    title = item.get("title", "(no title)")
    meeting_date = item.get("meeting_date", "")
    date_suffix = f" [{meeting_date}]" if meeting_date else ""
    short_title = title[:60] + "…" if len(title) > 60 else title
    return f"{place} — {body_name}: {short_title}{date_suffix}"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create GitLab story_seed issues from alert JSON")
    parser.add_argument("--alert-file", default="output/alert_new_items.json",
                        help="Path to alert JSON file (default: output/alert_new_items.json)")
    parser.add_argument("--min-score", type=int, default=4,
                        help="Minimum alert_score to create an issue for (default: 4)")
    parser.add_argument("--max-issues", type=int, default=20,
                        help="Maximum number of issues to create in one run (default: 20)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print issues that would be created without actually creating them")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
    )

    # Read secrets
    token = os.environ.get("GITLAB_TOKEN", "")
    project_id = os.environ.get("GITLAB_PROJECT_ID", "")
    base_url = os.environ.get("GITLAB_BASE_URL", "https://gitlab.com").rstrip("/")

    if not args.dry_run and (not token or not project_id):
        log.error("GITLAB_TOKEN and GITLAB_PROJECT_ID must be set (or use --dry-run)")
        return 1

    # Load alert data
    try:
        with open(args.alert_file) as f:
            items = json.load(f)
    except FileNotFoundError:
        log.error("Alert file not found: %s", args.alert_file)
        return 1
    except json.JSONDecodeError as exc:
        log.error("Invalid JSON in %s: %s", args.alert_file, exc)
        return 1

    # Filter to notable items
    notable = [
        item for item in items
        if item.get("alert_score", 0) >= args.min_score
    ]
    notable.sort(key=lambda x: x.get("alert_score", 0), reverse=True)

    if not notable:
        log.info("No notable items (score >= %d) — nothing to do", args.min_score)
        return 0

    log.info("Found %d notable items (score >= %d) out of %d total",
             len(notable), args.min_score, len(items))

    # Deduplication: fetch existing issue URLs
    existing_urls: set[str] = set()
    if not args.dry_run:
        log.info("Fetching existing seed issues for deduplication…")
        try:
            existing_urls = _get_existing_issue_urls(base_url, project_id, token)
            log.info("Found %d URLs already in open seed issues", len(existing_urls))
        except RuntimeError as exc:
            log.warning("Could not fetch existing issues for dedup: %s", exc)

    # Create issues
    created = 0
    skipped = 0
    for item in notable[:args.max_issues]:
        url = item.get("url", "")
        if url in existing_urls:
            log.info("SKIP (duplicate): %s", url)
            skipped += 1
            continue

        issue_title = _build_issue_title(item)
        issue_body = _build_issue_body(item)
        campaign = _campaign_from_tags(item.get("tags", []))
        state = _state_label(item.get("org_slug", ""), item.get("level", ""), item.get("place", ""))
        labels = f"seed,{campaign},{state}"

        if args.dry_run:
            print(f"\n{'='*70}")
            print(f"WOULD CREATE: {issue_title}")
            print(f"Labels: {labels}")
            print(f"Score: {item.get('alert_score')}")
            print(f"URL: {url}")
            created += 1
            continue

        try:
            result = _api_request(
                "POST",
                f"{base_url}/api/v4/projects/{project_id}/issues",
                token,
                data={
                    "title": issue_title,
                    "description": issue_body,
                    "labels": labels,
                },
            )
            issue_url = result.get("web_url", "(no URL)")
            log.info("CREATED #%s: %s → %s", result.get("iid"), issue_title, issue_url)
            # Track so we don't dupe within this run
            existing_urls.add(url)
            created += 1
        except RuntimeError as exc:
            log.error("Failed to create issue for %s: %s", url, exc)

    log.info("Done: %d created, %d skipped (duplicate)", created, skipped)
    return 0


if __name__ == "__main__":
    sys.exit(main())
