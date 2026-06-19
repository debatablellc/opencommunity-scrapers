"""
youtube_scraper — fetch meeting transcripts from a government body's YouTube channel.

Requires: yt-dlp (already installed), youtube-transcript-api

IMPORTANT — YouTube blocks transcript requests from server IPs.
You need a cookies.txt file from a browser logged into YouTube:

  1. On your LOCAL machine, install the "Get cookies.txt LOCALLY" Chrome extension
     (or "cookies.txt" for Firefox)
  2. Go to https://www.youtube.com while signed into Google
  3. Click the extension → export cookies for youtube.com → save as cookies.txt
  4. Upload to server:
       scp cookies.txt m7:~/.config/opencommunity/youtube-cookies.txt
  5. Run:
       python -m tools.youtube_scraper --slug cascade-township-mi

The scraper looks for cookies at ~/.config/opencommunity/youtube-cookies.txt by
default. Override with --cookies /path/to/cookies.txt.

The youtube_channel field in registry/{state}.yaml controls which channel is scraped.
Transcripts are saved to output/{state}/{level}/{slug}/youtube/{video_id}.json
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

_ROOT        = Path(__file__).resolve().parents[1]
_DEFAULT_COOKIES = Path.home() / ".config" / "opencommunity" / "youtube-cookies.txt"

# Month names + common abbreviations → month number
_MONTHS: dict[str, int] = {
    "january":1, "jan":1, "february":2, "feb":2, "march":3, "mar":3,
    "april":4,   "apr":4, "may":5,      "june":6, "jun":6,
    "july":7,    "jul":7, "august":8,   "aug":8,
    "september":9, "sept":9, "sep":9,
    "october":10, "oct":10, "november":11, "nov":11, "december":12, "dec":12,
}


def parse_date_from_title(title: str) -> Optional[date]:
    """
    Extract a meeting date from a video title.
    Handles: "June 10, 2026", "Sept. 27, 2023", "06-09-26", "06-02-2026"
    """
    # "Month [abbrev.] D, YYYY" or "Month D YYYY"
    m = re.search(
        r'\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|'
        r'jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|'
        r'nov(?:ember)?|dec(?:ember)?)[. ]*\s*(\d{1,2}),?\s+(\d{4})\b',
        title, re.I,
    )
    if m:
        mo = _MONTHS.get(m.group(1).lower().rstrip("."), 0)
        try: return date(int(m.group(3)), mo, int(m.group(2)))
        except ValueError: pass

    # "MM-DD-YY" or "MM-DD-YYYY" (Kent County style: "06-09-26")
    m = re.search(r'\b(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\b', title)
    if m:
        yr = int(m.group(3))
        if yr < 100: yr += 2000
        try: return date(yr, int(m.group(1)), int(m.group(2)))
        except ValueError: pass

    # "Month YYYY" only (use day=1)
    m = re.search(
        r'\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|'
        r'jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|'
        r'nov(?:ember)?|dec(?:ember)?)[. ]*\s+(\d{4})\b',
        title, re.I,
    )
    if m:
        mo = _MONTHS.get(m.group(1).lower().rstrip("."), 0)
        try: return date(int(m.group(2)), mo, 1)
        except ValueError: pass

    return None


def _load_session(cookies_path: Optional[Path]) -> Optional[object]:
    """Build a requests.Session with cookies loaded from a Netscape cookies.txt file."""
    path = cookies_path or _DEFAULT_COOKIES
    if not (path and path.exists()):
        return None
    try:
        import requests
        from http.cookiejar import MozillaCookieJar
        session = requests.Session()
        jar = MozillaCookieJar(str(path))
        jar.load(ignore_discard=True, ignore_expires=True)
        session.cookies = jar
        session.headers["User-Agent"] = (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
        )
        return session
    except Exception:
        return None


def list_channel_videos(
    channel_url: str,
    since: Optional[date] = None,
    cookies_path: Optional[Path] = None,
) -> list[dict]:
    """
    Return videos from a YouTube channel as list of dicts.
    Skips videos with meeting_date < since if since is set.
    """
    cmd = ["yt-dlp", "--flat-playlist",
           "--print", "%(id)s\t%(title)s\t%(upload_date)s"]
    ck = cookies_path or _DEFAULT_COOKIES
    if ck and ck.exists():
        cmd += ["--cookies", str(ck)]
    cmd.append(f"{channel_url.rstrip('/')}/videos")

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    if result.returncode != 0:
        print(f"yt-dlp error: {result.stderr[:200]}", file=sys.stderr)
        return []

    videos = []
    for line in result.stdout.strip().split("\n"):
        parts = line.split("\t")
        if not parts or not parts[0].strip():
            continue
        vid_id    = parts[0].strip()
        title     = parts[1].strip() if len(parts) > 1 else ""
        upload_raw = parts[2].strip() if len(parts) > 2 else ""

        # Parse upload_date (YYYYMMDD from yt-dlp, or "NA")
        upload_dt = None
        if len(upload_raw) == 8 and upload_raw.isdigit():
            try:
                upload_dt = date(int(upload_raw[:4]), int(upload_raw[4:6]), int(upload_raw[6:8]))
            except ValueError:
                pass

        title_dt     = parse_date_from_title(title)
        meeting_date = title_dt or upload_dt

        if since and meeting_date and meeting_date < since:
            continue

        videos.append({
            "video_id":    vid_id,
            "title":       title,
            "meeting_date": str(meeting_date) if meeting_date else None,
        })
    return videos


class _IpBlocked(Exception):
    """Raised when YouTube blocks this IP — caller should abort the whole run."""


def fetch_transcript(
    video_id: str,
    cookies_path: Optional[Path] = None,
) -> Optional[list[dict]]:
    """Fetch auto-generated or manual captions. Returns list of segment dicts or None.
    Raises _IpBlocked if YouTube rejects the server IP — caller must abort."""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
        session = _load_session(cookies_path)
        api = YouTubeTranscriptApi(http_client=session) if session else YouTubeTranscriptApi()
        t = api.fetch(video_id)
        return [{"start": round(s.start, 2), "duration": round(s.duration, 2), "text": s.text}
                for s in t.snippets]
    except Exception as exc:
        msg = str(exc)
        if "IpBlocked" in type(exc).__name__ or "IpBlocked" in msg or (
            ("ip" in msg.lower() or "blocked" in msg.lower()) and "403" in msg
        ):
            raise _IpBlocked(msg) from exc
        print(f"    ⚠  {exc}", file=sys.stderr)
        return None


def scrape_youtube(
    org_slug: str,
    channel_url: str,
    body_dir: Path,
    since_days: int = 90,
    skip_existing: bool = True,
    verbose: bool = True,
    cookies_path: Optional[Path] = None,
) -> int:
    """
    Scrape transcripts from channel_url into body_dir/youtube/.
    Returns count of newly saved transcripts.
    """
    since   = date.today() - timedelta(days=since_days)
    yt_dir  = body_dir / "youtube"
    yt_dir.mkdir(exist_ok=True)

    ck = cookies_path or (_DEFAULT_COOKIES if _DEFAULT_COOKIES.exists() else None)
    if verbose:
        ck_status = f"cookies: {ck}" if ck else "no cookies (may be IP-blocked)"
        print(f"Listing videos from {channel_url}")
        print(f"  Window: last {since_days} days (since {since})  [{ck_status}]")
    videos = list_channel_videos(channel_url, since=since, cookies_path=ck)
    if verbose:
        print(f"Found {len(videos)} videos in window")

    saved = skipped = no_transcript = 0
    for v in videos:
        vid_id   = v["video_id"]
        out_path = yt_dir / f"{vid_id}.json"

        if skip_existing and out_path.exists():
            skipped += 1
            continue

        if verbose:
            print(f"  {v['meeting_date'] or '?':10}  {v['title'][:60]}")

        try:
            segments = fetch_transcript(vid_id, cookies_path=ck)
        except _IpBlocked:
            print(
                "\n✗  IP blocked by YouTube — aborting.\n"
                "   Fix:\n"
                "   1. On your LOCAL machine: install 'Get cookies.txt LOCALLY' Chrome extension\n"
                "   2. Visit youtube.com while signed into Google\n"
                "   3. Export cookies → save as cookies.txt\n"
                "   4. scp cookies.txt m7:~/.config/opencommunity/youtube-cookies.txt\n"
                "   5. Re-run — [y] in TUI or: python -m tools.youtube_scraper --slug SLUG",
                file=sys.stderr,
            )
            break
        if segments is None:
            no_transcript += 1
            continue

        full_text  = " ".join(s["text"] for s in segments)
        word_count = len(full_text.split())

        record = {
            "org_slug":    org_slug,
            "video_id":    vid_id,
            "title":       v["title"],
            "meeting_date": v["meeting_date"],
            "channel_url": channel_url,
            "scraped_at":  datetime.utcnow().isoformat() + "Z",
            "word_count":  word_count,
            "transcript_segments": segments,
            "full_text":   full_text,
        }
        out_path.write_text(json.dumps(record, ensure_ascii=False))
        if verbose:
            print(f"    → {word_count:,} words  {out_path.name}")
        saved += 1

    if verbose:
        print(f"\n✓  {saved} saved   {skipped} already cached   {no_transcript} no transcript")
    return saved


def find_channel_in_registry(slug: str) -> Optional[str]:
    try:
        import yaml
    except ImportError:
        return None
    for yf in (_ROOT / "registry").glob("*.yaml"):
        try:
            entries = yaml.safe_load(yf.read_text()) or []
            for e in entries:
                if isinstance(e, dict) and e.get("org_slug") == slug:
                    return e.get("youtube_channel")
        except Exception:
            pass
    return None


def find_body_dir(slug: str, segment_dir: Path) -> Optional[Path]:
    for p in segment_dir.rglob(f"{slug}/meetings.json"):
        return p.parent
    return None


def count_transcripts(body_dir: Path) -> int:
    yt_dir = body_dir / "youtube"
    if not yt_dir.exists():
        return 0
    return len(list(yt_dir.glob("*.json")))


def main():
    p = argparse.ArgumentParser(description="Scrape YouTube transcripts for a government body")
    p.add_argument("--slug",        required=True, help="org_slug from registry")
    p.add_argument("--channel",     help="YouTube channel URL (overrides registry)")
    p.add_argument("--since-days",  type=int, default=90, dest="since_days",
                   help="Fetch videos from last N days (default: 90)")
    p.add_argument("--segment-dir", default="output/mi", dest="segment_dir",
                   help="Root output directory")
    p.add_argument("--no-skip",  action="store_true", dest="no_skip",
                   help="Re-fetch even if already saved")
    p.add_argument("--cookies",  default=None,
                   help=f"Path to Netscape cookies.txt (default: {_DEFAULT_COOKIES})")
    args = p.parse_args()

    # Resolve channel
    channel = args.channel or find_channel_in_registry(args.slug)
    if not channel:
        print(f"✗  No youtube_channel configured for {args.slug}")
        print(f"   Add to registry:  youtube_channel: https://www.youtube.com/@channelname")
        sys.exit(1)

    # Resolve body directory
    seg_dir  = _ROOT / args.segment_dir
    body_dir = find_body_dir(args.slug, seg_dir)
    if not body_dir:
        print(f"✗  No scraped data for {args.slug}")
        print(f"   Run first:  python run.py --slug {args.slug}")
        sys.exit(1)

    cookies_path = Path(args.cookies) if args.cookies else None

    # Early check: warn if IP block is likely
    if not (cookies_path or _DEFAULT_COOKIES.exists()):
        print("⚠  No cookies.txt found — transcript fetching may be IP-blocked by YouTube")
        print(f"   Default location: {_DEFAULT_COOKIES}")
        print("   See module docstring for setup instructions (python -m tools.youtube_scraper --help)")
        print()

    scrape_youtube(
        args.slug, channel, body_dir,
        since_days=args.since_days,
        skip_existing=not args.no_skip,
        cookies_path=cookies_path,
    )


if __name__ == "__main__":
    main()
