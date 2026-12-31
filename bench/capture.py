"""Capture real public URLs, Wayback snapshots, local files, and SearXNG distractors into a frozen eval case."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import httpx

from caligula.adapters.media.text_extraction import extract_text
from caligula.adapters.sources.web import LiveFetcher
from caligula.adapters.sources.web_search import SearxngSearch

_USER_AGENT = "Mozilla/5.0 (compatible; CaligulaEvalCapture/1.0; +https://github.com/diya-thabet/Caligula)"


def _guess_source_kind(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    if "web.archive.org" in host:
        return "archive"
    if any(k in host for k in ("gao.gov", "oig.", "courdescomptes", "eca.europa.eu", "nao.org.uk", "audit")):
        return "audit"
    if any(k in host for k in ("worldbank.org", "imf.org", "afdb.org", "ebrd.com", "un.org", "who.int", "oecd.org")):
        return "foreign_mirror"
    if any(k in host for k in ("ins.tn", "bct.gov.tn", "bls.gov", "census.gov", "fred.stlouisfed.org", "eurostat")):
        return "statistics"
    if any(k in host for k in (".gov", ".gov.tn", "iort.", "tuneps.", "europa.eu", "parliament", "senate", "house.gov")):
        return "official_live"
    if any(k in host for k in ("x.com", "twitter.com", "facebook.com", "t.me", "reddit.com")):
        return "social"
    return "news"


def _canonical_from_wayback(url: str) -> str:
    m = re.match(r"^https?://web\.archive\.org/web/\d+(?:[a-z_]+)?/(https?://.+)$", url)
    return m.group(1) if m else url


def _slug(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", text.lower()).strip("_")
    return cleaned[:32] or "doc"


def _ext_from_content_type(content_type: str, url: str) -> str:
    ct = (content_type or "").split(";", 1)[0].strip().lower()
    if "pdf" in ct or url.lower().endswith(".pdf"):
        return ".pdf"
    if "html" in ct:
        return ".html"
    if "plain" in ct:
        return ".txt"
    return ".html"


def _title_from_html_or_text(text: str, fallback: str) -> str:
    first = next((line.strip() for line in text.splitlines() if line.strip()), "")
    return (first[:140] if first else fallback)


def capture_case(
    out_dir: Path,
    *,
    case_id: str,
    claim: str,
    urls: list[str],
    files: list[Path] = (),
    distractor_query: str | None = None,
    distractor_count: int = 0,
    split: str = "dev",
    language: str = "en",
    mode: str = "investigate",
    verdict: str = "unverified",
) -> Path:
    docs_dir = out_dir / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    client = httpx.Client(timeout=25.0, headers={"User-Agent": _USER_AGENT}, follow_redirects=False)
    fetcher = LiveFetcher(client=client)
    now = datetime.now(UTC).isoformat()

    all_urls: list[tuple[str, bool]] = [(u, False) for u in urls]
    if distractor_query and distractor_count > 0:
        searx_url = os.environ.get("CALIGULA_SEARXNG_URL", "http://127.0.0.1:8888")
        seen = {u for u, _ in all_urls}
        try:
            hits = SearxngSearch(searx_url).search(distractor_query, k=distractor_count * 2)
            added = 0
            for h in hits:
                if h.url in seen:
                    continue
                seen.add(h.url)
                all_urls.append((h.url, True))
                added += 1
                if added >= distractor_count:
                    break
        except Exception as exc:
            print(f"[warn] SearXNG distractor search failed: {exc}")

    doc_entries: list[dict] = []
    idx = 0
    for url, is_distractor in all_urls:
        idx += 1
        try:
            fetched = fetcher.fetch(url)
        except Exception as exc:
            print(f"[skip] failed to fetch {url}: {exc}")
            continue
        ext = _ext_from_content_type(fetched.content_type, fetched.url)
        host = (urlparse(fetched.url).hostname or "source").removeprefix("www.")
        prefix = "noise" if is_distractor else "src"
        doc_id = f"{prefix}_{idx:02d}_{_slug(host)}"
        fname = f"{doc_id}{ext}"
        (docs_dir / fname).write_bytes(fetched.content)
        extracted = extract_text(fetched.content, filename=fname)
        doc_entries.append({
            "id": doc_id,
            "file": f"docs/{fname}",
            "source_kind": _guess_source_kind(url),
            "publisher": host,
            "title": _title_from_html_or_text(extracted.text, host),
            "url": fetched.url,
            "canonical_url": _canonical_from_wayback(fetched.url),
            "observed_at": now,
            "content_type": fetched.content_type,
        })
        print(f"[captured] {doc_id} ({len(extracted.text)} chars, {extracted.method}) <- {fetched.url}")

    for src_file in files:
        idx += 1
        doc_id = f"file_{idx:02d}_{_slug(src_file.stem)}"
        dest = docs_dir / f"{doc_id}{src_file.suffix}"
        shutil.copy2(src_file, dest)
        extracted = extract_text(dest.read_bytes(), filename=dest.name)
        doc_entries.append({
            "id": doc_id,
            "file": f"docs/{dest.name}",
            "source_kind": "official_live",
            "publisher": src_file.stem,
            "title": _title_from_html_or_text(extracted.text, src_file.stem),
            "url": f"https://local.captured/{dest.name}",
            "canonical_url": f"https://local.captured/{dest.name}",
            "observed_at": now,
        })
        print(f"[copied] {doc_id} ({len(extracted.text)} chars, {extracted.method}) <- {src_file}")

    manifest = {
        "id": case_id,
        "split": split,
        "language": language,
        "mode": mode,
        "tags": ["real"],
        "claim": claim,
        "claim_type": "public_claim",
        "parties": [],
        "decomposition": None,
        "povs": [],
        "expected": {
            "verdict": verdict,
            "acceptable_verdicts": [verdict],
            "substantiated": None,
            "gold_doc_ids": [d["id"] for d in doc_entries if not d["id"].startswith("noise_")][:3],
            "forbidden_names": [],
            "expect_retcon": False,
            "must_mask_pii": False,
        },
        "documents": doc_entries,
    }
    manifest_path = out_dir / "case.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    client.close()
    return manifest_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bench.capture", description="Capture real public URLs into an eval case folder.")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--id", required=True)
    parser.add_argument("--claim", required=True)
    parser.add_argument("--url", action="append", default=[])
    parser.add_argument("--file", type=Path, action="append", default=[])
    parser.add_argument("--distractors-query", default=None)
    parser.add_argument("--distractors", type=int, default=0)
    parser.add_argument("--split", choices=["dev", "heldout"], default="dev")
    parser.add_argument("--language", default="en")
    parser.add_argument("--mode", choices=["investigate", "factcheck"], default="investigate")
    parser.add_argument("--verdict", default="unverified")
    args = parser.parse_args(argv)

    path = capture_case(
        args.out,
        case_id=args.id,
        claim=args.claim,
        urls=args.url,
        files=args.file,
        distractor_query=args.distractors_query,
        distractor_count=args.distractors,
        split=args.split,
        language=args.language,
        mode=args.mode,
        verdict=args.verdict,
    )
    print(f"Wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
