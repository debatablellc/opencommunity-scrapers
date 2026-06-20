#!/usr/bin/env python3
"""
oc-vectorize.py — Build/update a Qdrant vector index over OpenCommunity meeting records.

Uses fastembed (BAAI/bge-small-en-v1.5, CPU ONNX) so no Ollama or GPU needed.
Qdrant runs in local file mode — no server required.

Index lives at:  output/oc-vectors.qdrant/
Collection name: opencommunity

Each meeting is chunked into fine-grained pieces so semantic search can pinpoint
specific agenda items, alerts, and dollar amounts across all orgs and dates.

Usage:
    python3 tools/oc-vectorize.py                        # index all, skip existing
    python3 tools/oc-vectorize.py --org cascade-township-mi
    python3 tools/oc-vectorize.py --since-days 30
    python3 tools/oc-vectorize.py --force                # re-embed everything
    python3 tools/oc-vectorize.py --dry-run              # show what would be indexed
    python3 tools/oc-vectorize.py --search "data center moratorium"
    python3 tools/oc-vectorize.py --stats
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterator

COLLECTION   = "opencommunity"
EMBED_MODEL  = "BAAI/bge-small-en-v1.5"
VECTOR_SIZE  = 384
SEGMENT_DIR  = Path(__file__).resolve().parents[1] / "output"
VECTOR_DIR   = SEGMENT_DIR / "oc-vectors.qdrant"


# ── Chunking ──────────────────────────────────────────────────────────────────

def chunks_for_record(r: dict, org_slug: str) -> Iterator[dict]:
    """Yield text chunks + metadata from a single meeting record."""
    ex    = r.get("extracted") or {}
    mdate = str(r.get("meeting_date") or "")[:10]
    title = r.get("title") or r.get("asset_type") or "Meeting"
    url   = r.get("url") or ""
    body  = r.get("body_name") or ""
    base  = {"org_slug": org_slug, "meeting_date": mdate, "title": title,
             "url": url, "body_name": body, "doc_type": r.get("asset_type") or ""}

    # Summary
    summ = ex.get("summary") or ex.get("ai_gov_tag", {}).get("summary") if isinstance(ex.get("ai_gov_tag"), dict) else None
    if not summ:
        tag = ex.get("ai_gov_tag")
        if isinstance(tag, dict):
            summ = tag.get("summary") or tag.get("priority_reason") or ""
    if summ and len(summ) > 20:
        text = f"{org_slug} {mdate} {title}\nSummary: {summ}"
        yield {**base, "chunk_type": "summary", "text": text}

    # AI alerts
    alerts_md = ex.get("ai_alerts_md") or ""
    for line in alerts_md.split("\n"):
        ls = line.strip()
        if ls.startswith(("•", "-", "*", "TIER")) and len(ls) > 15:
            text = f"{org_slug} {mdate} {title}\nAlert: {ls}"
            yield {**base, "chunk_type": "alert", "text": text}

    # Agenda items
    for item in (ex.get("agenda_items") or []):
        txt = (item.get("item") or item.get("title") or
               item.get("description") or "")[:300]
        if len(txt) > 15:
            text = f"{org_slug} {mdate} {title}\nAgenda: {txt}"
            yield {**base, "chunk_type": "agenda_item", "text": text}

    # Dollar amounts
    for da in (ex.get("dollar_amounts") or []):
        amt = da.get("amount") or da.get("value") or ""
        ctx = (da.get("context") or da.get("description") or "")[:200]
        if ctx and len(ctx) > 10:
            text = f"{org_slug} {mdate} {title}\nDollar amount {amt}: {ctx}"
            yield {**base, "chunk_type": "dollar_amount", "text": text,
                   "amount": str(amt)}

    # Resolutions / motions
    for res in (ex.get("resolutions") or ex.get("motions") or []):
        txt = ((res.get("text") or res.get("description") or
                res.get("motion") or "") if isinstance(res, dict) else str(res))[:300]
        if len(txt) > 15:
            text = f"{org_slug} {mdate} {title}\nResolution/Motion: {txt}"
            yield {**base, "chunk_type": "resolution", "text": text}

    # Named individuals / attendees (good for finding specific people like "Doug Lee")
    for person in (ex.get("named_individuals") or ex.get("attendees") or []):
        name  = (person.get("name") or person.get("person") or "") if isinstance(person, dict) else str(person)
        role  = (person.get("role") or person.get("title") or "") if isinstance(person, dict) else ""
        if name and len(name) > 3:
            text = f"{org_slug} {mdate} {title}\nPerson mentioned: {name} {role}".strip()
            yield {**base, "chunk_type": "person", "text": text, "person_name": name}

    # If no structured extract, fall back to raw title as a minimal chunk
    if not ex:
        text = f"{org_slug} {mdate} {title}"
        yield {**base, "chunk_type": "title_only", "text": text}


def chunk_id(chunk: dict) -> str:
    """Stable deterministic ID for a chunk."""
    key = f"{chunk['org_slug']}|{chunk['meeting_date']}|{chunk['url']}|{chunk['chunk_type']}|{chunk['text'][:60]}"
    return hashlib.md5(key.encode()).hexdigest()


# ── Qdrant helpers ────────────────────────────────────────────────────────────

def get_client():
    from qdrant_client import QdrantClient
    VECTOR_DIR.mkdir(parents=True, exist_ok=True)
    return QdrantClient(path=str(VECTOR_DIR))


def ensure_collection(client):
    from qdrant_client.models import Distance, VectorParams
    cols = {c.name for c in client.get_collections().collections}
    if COLLECTION not in cols:
        client.create_collection(
            COLLECTION,
            vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
        )
        print(f"Created collection '{COLLECTION}'")


def get_existing_ids(client) -> set[str]:
    existing = set()
    offset = None
    while True:
        result = client.scroll(
            COLLECTION, limit=1000, offset=offset, with_payload=False, with_vectors=False
        )
        points, next_offset = result[0], result[1]
        for p in points:
            existing.add(str(p.id))
        if next_offset is None:
            break
        offset = next_offset
    return existing


# ── Embedding ─────────────────────────────────────────────────────────────────

_embed_model = None

def get_embed_model():
    global _embed_model
    if _embed_model is None:
        from fastembed import TextEmbedding
        print(f"Loading embedding model {EMBED_MODEL}…", end=" ", flush=True)
        _embed_model = TextEmbedding(EMBED_MODEL)
        print("ready")
    return _embed_model


def embed_batch(texts: list[str]) -> list[list[float]]:
    model = get_embed_model()
    return [v.tolist() for v in model.embed(texts)]


# ── Main indexer ──────────────────────────────────────────────────────────────

def find_meetings_files(org: str | None, since_days: int | None) -> list[Path]:
    cutoff = None
    if since_days:
        cutoff = (datetime.now() - timedelta(days=since_days)).strftime("%Y-%m-%d")
    files = []
    for f in sorted(SEGMENT_DIR.rglob("meetings.json")):
        slug = f.parent.name
        if org and slug != org:
            continue
        if cutoff:
            try:
                data = json.loads(f.read_text())
                if not any(str(r.get("meeting_date", ""))[:10] >= cutoff for r in data):
                    continue
            except Exception:
                continue
        files.append(f)
    return files


def run_index(org: str | None, since_days: int | None, force: bool, dry_run: bool, batch_size: int = 64):
    files = find_meetings_files(org, since_days)
    print(f"Found {len(files)} meetings.json files")

    client = get_client()
    ensure_collection(client)

    existing_ids = set() if force else get_existing_ids(client)
    print(f"Existing vectors: {len(existing_ids)}")

    pending_chunks: list[dict] = []
    skipped = total_chunks = 0

    for f in files:
        try:
            records = json.loads(f.read_text())
        except Exception as exc:
            print(f"  ✗ {f}: {exc}")
            continue

        slug = f.parent.name
        for r in records:
            for chunk in chunks_for_record(r, slug):
                cid = chunk_id(chunk)
                total_chunks += 1
                if cid in existing_ids and not force:
                    skipped += 1
                    continue
                chunk["_id"] = cid
                pending_chunks.append(chunk)

    print(f"Total chunks: {total_chunks}  |  New/updated: {len(pending_chunks)}  |  Skipped: {skipped}")

    if dry_run:
        print("[dry-run] would embed and upsert the above chunks")
        return

    if not pending_chunks:
        print("Nothing to index.")
        return

    from qdrant_client.models import PointStruct

    indexed = 0
    for i in range(0, len(pending_chunks), batch_size):
        batch = pending_chunks[i: i + batch_size]
        texts  = [c["text"] for c in batch]
        vectors = embed_batch(texts)
        points  = [
            PointStruct(
                id=c["_id"],
                vector=v,
                payload={k: val for k, val in c.items() if k != "_id"},
            )
            for c, v in zip(batch, vectors)
        ]
        client.upsert(COLLECTION, points=points)
        indexed += len(points)
        pct = int(100 * indexed / len(pending_chunks))
        print(f"\r  Indexed {indexed}/{len(pending_chunks)} ({pct}%)", end="", flush=True)

    print(f"\n✓ Done. {indexed} chunks indexed into {VECTOR_DIR}")


# ── Semantic search ───────────────────────────────────────────────────────────

def run_search(query: str, limit: int = 10, org: str | None = None):
    client = get_client()
    vec = embed_batch([query])[0]

    filt = None
    if org:
        from qdrant_client.models import Filter, FieldCondition, MatchValue
        filt = Filter(must=[FieldCondition(key="org_slug", match=MatchValue(value=org))])

    response = client.query_points(COLLECTION, query=vec, limit=limit, query_filter=filt,
                                   with_payload=True)
    results = response.points

    print(f"\nSemantic search: '{query}'\n{'─'*60}")
    for i, r in enumerate(results, 1):
        p = r.payload or {}
        print(f"\n[{i}] score={r.score:.3f}  {p.get('org_slug','')}  {p.get('meeting_date','')}  [{p.get('chunk_type','')}]")
        print(f"    {p.get('title','')}")
        if p.get("url"):
            print(f"    {p['url']}")
        print(f"    {p.get('text','')[:200]}")


def run_stats():
    client = get_client()
    info = client.get_collection(COLLECTION)
    count = client.count(COLLECTION).count
    print(f"Collection: {COLLECTION}")
    print(f"Points:     {count:,}")
    print(f"Path:       {VECTOR_DIR}")


# ── CLI ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Qdrant vector index for OpenCommunity meetings")
    ap.add_argument("--org",        help="Single org slug to index/search")
    ap.add_argument("--since-days", type=int, metavar="N", help="Only index records from last N days")
    ap.add_argument("--force",      action="store_true", help="Re-embed all, even existing")
    ap.add_argument("--dry-run",    action="store_true", help="Show what would be indexed, don't write")
    ap.add_argument("--search",     metavar="QUERY",     help="Run a semantic search and exit")
    ap.add_argument("--limit",      type=int, default=10, help="Search result count (default 10)")
    ap.add_argument("--stats",      action="store_true", help="Show collection stats")
    ap.add_argument("--batch-size", type=int, default=64)
    args = ap.parse_args()

    if args.stats:
        run_stats()
    elif args.search:
        run_search(args.search, limit=args.limit, org=args.org)
    else:
        run_index(args.org, args.since_days, args.force, args.dry_run, args.batch_size)
