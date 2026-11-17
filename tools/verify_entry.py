#!/usr/bin/env python3
"""Verify registry meeting indexes; optionally clear verified: false on OK entries.

Standalone: only httpx, PyYAML and the standard library are required. These are
endpoint/content checks, not a guarantee of scraper output or current meetings.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import os
import re
import stat
import sys
import tempfile
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

import httpx
import yaml

DEFAULT_REGISTRY = Path(__file__).resolve().parents[1] / "registry" / "mi.yaml"
MEETING_TEXT = re.compile(r"\b(?:agenda|minutes)\b", re.I)


class Page(HTMLParser):
    """Collect links, title text and table rows, including nested link text."""

    def __init__(self, html: str):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.title = ""
        self.rows = []
        self._link = None
        self._title = False
        self._row = None
        self._tables = 0
        self._ignore = 0
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"script", "style"}:
            self._ignore += 1
        if tag == "title":
            self._title = True
        if tag == "table":
            self._tables += 1
        if tag == "tr" and self._tables:
            self._row = dict(text="", hrefs=[], cells=0)
        if tag == "td" and self._row is not None:
            self._row["cells"] += 1
        if tag == "a" and attrs.get("href"):
            self._link = dict(href=attrs["href"], text="")
            self.links.append(self._link)
            if self._row is not None:
                self._row["hrefs"].append(attrs["href"])

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self._ignore = max(0, self._ignore - 1)
        if tag == "a":
            self._link = None
        if tag == "title":
            self._title = False
        if tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None
        if tag == "table":
            self._tables = max(0, self._tables - 1)

    def handle_data(self, data):
        if self._ignore:
            return
        if self._title:
            self.title += data
        if self._link is not None:
            self._link["text"] += data
        if self._row is not None:
            self._row["text"] += data + " "

    @property
    def pdf_links(self):
        return [link for link in self.links
                if urlparse(link["href"]).path.lower().endswith(".pdf")]

    @property
    def document_links(self):
        return [link for link in self.links if (
            urlparse(link["href"]).path.lower().endswith(".pdf")
            or MEETING_TEXT.search(link["text"])
            or "/agendacenter/viewfile/" in link["href"].lower()
        ) and urlparse(link["href"]).scheme.lower() in {"", "http", "https"}
            and not link["href"].startswith("#")]


class RequestDelay:
    """Space every request, including redirects and BoardDocs data requests."""

    def __init__(self, delay: float):
        self.delay = delay
        self.last = None

    def __call__(self, request):
        if self.last is not None:
            time.sleep(max(0, self.delay - (time.monotonic() - self.last)))
        self.last = time.monotonic()


def load_registry(text: str) -> list[dict]:
    entries = yaml.safe_load(text)
    if not isinstance(entries, list) or any(
        not isinstance(e, dict) or not isinstance(e.get("org_slug"), str)
        or not isinstance(e.get("platform"), str) for e in entries
    ):
        raise ValueError("registry must be a YAML list with org_slug and platform on every entry")
    slugs = [e["org_slug"] for e in entries]
    if len(slugs) != len(set(slugs)):
        raise ValueError("registry contains duplicate org_slug values")
    return entries


def verify_entry(entry: dict, client: httpx.Client) -> dict:
    result = dict(org_slug=entry["org_slug"], platform=entry["platform"],
                  url=entry.get("platform_url", ""), status="", assets=0,
                  final_url="", detail="")

    def finish(status, detail, assets=0):
        result.update(status=status, detail=detail, assets=assets)
        return result

    platform = entry["platform"]
    if platform == "direct":
        return finish("SKIP", "direct scraper — no URL to check")
    if not isinstance(result["url"], str) or not result["url"].strip():
        return finish("FAIL", "missing platform_url")
    try:
        response = client.get(result["url"])
        result["final_url"] = str(response.url)
        initial = urlparse(result["url"])
        final = urlparse(str(response.url))
        if response.history and initial.path.strip("/") and final.path.lower().rstrip("/") in {
            "", "/index.html", "/index.htm", "/index.php", "/default.aspx", "/home"
        }:
            return finish("REDIRECT", f"redirected to homepage: {response.url}")
        if response.status_code == 403 and platform in {"civicengage", "boarddocs"}:
            return finish("SKIP", f"HTTP 403 on {platform} index — expected (bot-blocked); scraper uses content endpoints")
        if response.status_code != 200:
            return finish("FAIL", f"0 assets found; got HTTP {response.status_code}")
        if not response.text.strip():
            return finish("EMPTY", "page loaded, empty response")
        page = Page(response.text)
        count = len(page.document_links)
        host = (final.hostname or "").lower()
        if platform == "civicengage":
            if "agendacenter" in str(response.url).lower() or any(
                s in response.text.lower() for s in ("civicplus", "civicengage")
            ):
                return finish("OK", f"{count} assets found; CivicEngage signature matches", count)
            return finish("FAIL", "expected CivicEngage signature is missing")
        if platform == "boarddocs":
            original = re.fullmatch(r"/([^/]+/[^/]+)/Board\.nsf(?:/.*)?", initial.path, re.I)
            current = re.fullmatch(r"/([^/]+/[^/]+)/Board\.nsf(?:/.*)?", final.path, re.I)
            if host != "go.boarddocs.com" or not original or not current or (
                original[1].lower() != current[1].lower()
            ):
                return finish("FAIL", "expected go.boarddocs.com board_code URL is missing or changed")
            # A branded HTML shell or policy library alone is not meeting data.
            data_url = f"https://go.boarddocs.com/{current[1]}/Board.nsf/BD-GETMeetingsListForSEO?open"
            data_response = client.get(data_url)
            if data_response.status_code != 200:
                return finish("FAIL", f"board data returned HTTP {data_response.status_code}")
            try:
                data = data_response.json()
            except ValueError:
                return finish("FAIL", "board data is not JSON")
            count = sum(isinstance(m, dict) and bool(m.get("Unique"))
                        for m in data) if isinstance(data, list) else 0
            if count:
                return finish("OK", f"{count} assets found (board meeting records)", count)
            return finish("EMPTY", "page loaded, 0 board meeting records")
        if platform == "boardbook":
            original = re.fullmatch(r"/Public/Organization/(\d+)/?", initial.path, re.I)
            current = re.fullmatch(r"/Public/Organization/(\d+)/?", final.path, re.I)
            if host != "meetings.boardbook.org" or not current or not original or original[1] != current[1]:
                return finish("FAIL", "expected BoardBook organization URL is missing or changed")
            if not page.title.strip() or re.search(r"not found|error|access denied", page.title, re.I):
                return finish("EMPTY", "page loaded without an organization page title")
            return finish("OK", f"{count} assets found; page title: {page.title.strip()}", count)
        if platform == "legistar":
            if not host.endswith(".legistar.com"):
                return finish("FAIL", "expected Legistar calendar host is missing")
            expected_host = (entry.get("legistar_client", "") + ".legistar.com"
                             if entry.get("legistar_client") else initial.hostname)
            if host != expected_host or not final.path.lower().endswith("calendar.aspx"):
                return finish("FAIL", "Legistar client or calendar URL changed")
            # Use centralised Legistar WebAPI — more reliable than parsing calendar HTML
            client_slug = entry.get("legistar_client") or host.split(".")[0]
            api_url = f"https://webapi.legistar.com/v1/{client_slug}/events?$top=1&$select=EventId"
            try:
                api_resp = client.get(api_url)
                if api_resp.status_code == 200:
                    return finish("OK", f"Legistar WebAPI live ({client_slug})", 1)
                if api_resp.status_code == 500:
                    return finish("FAIL", f"Legistar API disabled ({client_slug}): LegistarConnectionString not configured")
                return finish("EMPTY", f"Legistar API returned HTTP {api_resp.status_code}")
            except (httpx.HTTPError, ValueError):
                # Fall back to HTML row count if API unreachable
                rows = [row for row in page.rows if row["cells"] and (
                    any("meetingdetail.aspx" in href.lower() for href in row["hrefs"])
                    or (row["cells"] >= 2 and re.search(r"\b\d{1,2}/\d{1,2}/\d{4}\b", row["text"]))
                )]
                count = len(rows)
                return finish("OK" if count else "EMPTY", f"{count} meeting rows found (HTML fallback)", count)
        if platform in {"html_board", "foxbright"}:
            count = len(page.document_links)
            detail = f"page loaded, {len(page.pdf_links)} PDF links; {count} document links"
            return finish("OK" if count >= 1 else "EMPTY", detail, count)
        return finish("SKIP", f"manual verification required for platform: {platform}")
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
        return finish("FAIL", f"{type(exc).__name__}: {exc}")


def fix_registry(path: Path, original: str, results: list[dict]) -> int:
    """Remove only successful entries' false flags; preserve all other YAML text.

Compose marks locate real keys, so text in notes/comments is never mistaken for
metadata. Reparse and compare before an atomic replacement; refuse stale edits.
"""
    entries = load_registry(original)
    ok_slugs = {r["org_slug"] for r in results if r["status"] == "OK"}
    expected = copy.deepcopy(entries)
    root = yaml.compose(original)
    edits = []
    for entry, node, target in zip(entries, root.value, expected):
        if entry["org_slug"] not in ok_slugs or entry.get("verified") is not False:
            continue
        target.pop("verified")
        for index, (key, value) in enumerate(node.value):
            if key.value != "verified":
                continue
            start, end = key.start_mark.index, value.end_mark.index
            if node.flow_style:
                if index + 1 < len(node.value):
                    end = node.value[index + 1][0].start_mark.index
                elif index:
                    start = node.value[index - 1][1].end_mark.index
            else:
                line_start = original.rfind("\n", 0, start) + 1
                line_end = original.find("\n", end)
                line_end = len(original) if line_end < 0 else line_end + 1
                prefix = original[line_start:start]
                if prefix.strip() == "-":
                    # Keep the sequence item if verified is its first key.
                    newline = "\r\n" if original[line_start:line_end].endswith("\r\n") else "\n"
                    edits.append((line_start, line_end, prefix.rstrip() + newline))
                    continue
                if prefix.strip():
                    raise ValueError("cannot safely remove verified from this YAML layout")
                start, end = line_start, line_end
            edits.append((start, end, ""))
    if not edits:
        return 0
    updated = original
    for start, end, replacement in sorted(edits, reverse=True):
        updated = updated[:start] + replacement + updated[end:]
    if load_registry(updated) != expected:
        raise ValueError("refusing fix: YAML change would affect fields besides verified")
    if path.read_bytes().decode("utf-8") != original:
        raise ValueError("registry changed during verification; rerun before using --fix")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(updated.encode("utf-8"))
        temporary.chmod(stat.S_IMODE(path.stat().st_mode))
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return sum(e.get("verified") is False and e["org_slug"] in ok_slugs for e in entries)


def finite_number(value):
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise argparse.ArgumentTypeError("must be a finite nonnegative number")
    return number


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slug")
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    parser.add_argument("--all-unverified", action="store_true")
    parser.add_argument("--fix", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--timeout", type=finite_number, default=10)
    parser.add_argument("--delay", type=finite_number, default=0.5)
    args = parser.parse_args(argv)
    if args.timeout == 0:
        parser.error("--timeout must be greater than zero")
    try:
        original = args.registry.read_bytes().decode("utf-8")
        entries = load_registry(original)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        parser.error(str(exc))
    if args.slug:
        entries = [e for e in entries if e["org_slug"] == args.slug]
        if not entries:
            parser.error(f"No registry entry found for slug: {args.slug}")
    if args.all_unverified:
        entries = [e for e in entries if e.get("verified") is False]
    with httpx.Client(timeout=args.timeout, follow_redirects=True,
                      headers={"User-Agent": "OpenCommunity-entry-verifier/1.0"},
                      event_hooks={"request": [RequestDelay(args.delay)]}) as client:
        results = [verify_entry(entry, client) for entry in entries]
    if args.fix:
        try:
            count = fix_registry(args.registry, original, results)
        except (OSError, ValueError, yaml.YAMLError) as exc:
            parser.error(str(exc))
        print(f"Cleared verified: false on {count} entries in {args.registry}", file=sys.stderr)
    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    else:
        for result in results:
            print("\t".join((result["status"], result["org_slug"], result["platform"],
                             result["url"] or "—", f"({result['detail']})")))
    return int(any(r["status"] in {"FAIL", "REDIRECT", "EMPTY"} for r in results))


if __name__ == "__main__":
    sys.exit(main())
