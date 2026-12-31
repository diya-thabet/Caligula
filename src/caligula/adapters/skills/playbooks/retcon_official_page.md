---
name: retcon_official_page
summary: Cross-check an official live page against Wayback archives to detect silent after-the-fact edits
specialists: official, web_news, social
claim_types: procurement, public_funds, record_tampering, factual_statement
---
# Playbook: Checking Official Pages for Silent Rewrites (Retcons)

Use this procedure whenever an official live page (`official_live`: JORT, ministry communiqué, public-body announcement) states a key amount, date, or decree number.

1. **Ingest the current live page** with `ingest_url` (keep its exact `canonical_url`).
2. **Query the archive** with `find_archived_captures(url=canonical_url)` covering the period before the controversy or outage.
3. **Ingest the earliest relevant capture** with `ingest_archived_capture` using the same `canonical_url`.
4. **Diff the versions** with `compare_versions(canonical_url)`.
5. **Record evidence carefully:**
   - Record `record_amount` from the **earliest attested archive capture**, not only the rewritten live version.
   - If the live page changed an amount, date, or decree number, note the divergence in your task report and post a lead to `reviewer`.
6. **Watch out for OCR:** If either version was extracted via OCR, flag the exact figures for human verification against the scan.
