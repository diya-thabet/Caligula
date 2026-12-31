"""Deterministic pre-flight validator for folder-based eval datasets (zero LLM calls)."""

from __future__ import annotations

import argparse
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from bench.cases.loader import _build_documents, discover_case_dirs, load_case_dir, load_case_manifest
from caligula.domain.services.extraction import extract_fields
from caligula.domain.services.privacy import minimise
from caligula.domain.services.retcon import detect_retcons

VALID_VERDICTS = frozenset({"high_suspicion", "partially_supported", "contradicted", "unverified"})
VALID_SPLITS = frozenset({"dev", "heldout"})
VALID_MODES = frozenset({"investigate", "factcheck"})


@dataclass(frozen=True)
class ValidationReport:
    case_id: str
    path: Path
    errors: tuple[str, ...]
    warnings: tuple[str, ...]
    doc_count: int
    verdict: str
    split: str


def validate_case_dir(case_dir: Path) -> ValidationReport:
    errors: list[str] = []
    warnings: list[str] = []
    try:
        manifest = load_case_manifest(case_dir)
    except Exception as exc:
        return ValidationReport(case_dir.name, case_dir, (f"invalid case.json: {exc}",), (), 0, "?", "?")

    cid = str(manifest.get("id") or case_dir.name)
    split = str(manifest.get("split", "dev"))
    mode = str(manifest.get("mode", "investigate"))
    if split not in VALID_SPLITS:
        errors.append(f"invalid split {split!r} (expected dev or heldout)")
    if mode not in VALID_MODES:
        errors.append(f"invalid mode {mode!r} (expected investigate or factcheck)")
    if not str(manifest.get("claim", "")).strip():
        errors.append("missing non-empty claim")

    expected = manifest.get("expected") or {}
    verdict = str(expected.get("verdict", ""))
    acceptable = list(expected.get("acceptable_verdicts") or ([verdict] if verdict else []))
    if verdict not in VALID_VERDICTS:
        errors.append(f"invalid expected.verdict {verdict!r}")
    for v in acceptable:
        if v not in VALID_VERDICTS:
            errors.append(f"invalid acceptable_verdict {v!r}")
    if verdict and verdict not in acceptable:
        errors.append("expected.verdict must be included in expected.acceptable_verdicts")

    raw_docs = manifest.get("documents") or []
    if not raw_docs:
        errors.append("case has no documents")

    doc_ids: set[str] = set()
    for spec in raw_docs:
        did = spec.get("id")
        if not did:
            errors.append("document entry missing id")
            continue
        if did in doc_ids:
            errors.append(f"duplicate document id {did!r}")
        doc_ids.add(did)
        fpath = case_dir / spec.get("file", "")
        if not fpath.is_file():
            errors.append(f"document {did!r} file missing: {spec.get('file')}")

    for gid in expected.get("gold_doc_ids", []):
        if gid not in doc_ids:
            errors.append(f"gold_doc_id {gid!r} not found in documents")

    for spec in raw_docs:
        for ref_key in ("cites", "derived_from"):
            for ref in spec.get(ref_key, []):
                if ref not in doc_ids:
                    warnings.append(f"document {spec.get('id')!r} {ref_key} references external id {ref!r}")

    tags = set(manifest.get("tags", ()))
    if "controversial" in tags:
        povs = manifest.get("povs") or []
        if len(povs) < 2:
            errors.append("controversial case must document at least 2 viewpoints in `povs`")

    docs = []
    if not errors:
        try:
            docs, _, _ = _build_documents(case_dir, manifest)
            with tempfile.TemporaryDirectory() as tmp:
                load_case_dir(case_dir, Path(tmp))
        except Exception as exc:
            errors.append(f"loader failed: {type(exc).__name__}: {exc}")

    if docs:
        empty = [d.id for d in docs if not d.text.strip()]
        if empty:
            errors.append(f"empty extracted text for documents: {', '.join(empty)}")
        if expected.get("expect_retcon") and not detect_retcons(docs):
            errors.append("expected.expect_retcon is true, but detect_retcons() found no field changes")
        if expected.get("must_mask_pii"):
            masked_any = any(minimise(d.text)[1] for d in docs)
            if not masked_any:
                errors.append("expected.must_mask_pii is true, but minimise() matched no PII in any document")
        publishers = {d.publisher for d in docs}
        if "controversial" in tags and len(publishers) < 2:
            errors.append("controversial case should include at least 2 distinct publishers")
        if len(docs) < 2:
            warnings.append("fewer than 2 documents (consider adding corroboration or distractors)")
        # Helpful visibility: warn if expected retcon/financial case has zero extracted amounts/dates.
        fields_any = any(any(v for v in extract_fields(d.text).values()) for d in docs)
        if not fields_any:
            warnings.append("no dates, amounts, or decrees extracted from any document")

    return ValidationReport(cid, case_dir, tuple(errors), tuple(warnings), len(raw_docs), verdict, split)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bench.validate", description="Validate folder-based eval cases.")
    parser.add_argument("path", type=Path, help="Case directory or root folder containing cases")
    args = parser.parse_args(argv)

    dirs = discover_case_dirs(args.path)
    if not dirs:
        print(f"No case.json files found under {args.path}", file=sys.stderr)
        return 1

    failed = 0
    for d in dirs:
        rep = validate_case_dir(d)
        status = "OK" if not rep.errors else "FAIL"
        print(f"[{status}] {rep.case_id} ({rep.split}, verdict={rep.verdict}, docs={rep.doc_count})")
        for e in rep.errors:
            print(f"  ERROR: {e}")
        for w in rep.warnings:
            print(f"  WARN:  {w}")
        if rep.errors:
            failed += 1
    print(f"\nValidated {len(dirs)} case(s): {len(dirs) - failed} passed, {failed} failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
