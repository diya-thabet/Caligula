---
name: hunt_missing_register_record
summary: Pivot French and Arabic queries and capture empty search pages before recording an absence on an official register
specialists: official, funders_audit
claim_types: procurement, public_funds, conflict_of_interest
---
# Playbook: Verifying an Expected Record Before Recording an Absence

An absence ("nothing published in TUNEPS / JORT / RNE") carries real scoring weight only when searched thoroughly and backed by a captured result.

1. **Run at least 3 distinct searches** tied to the task (`task_id`) before closing `not_found`:
   - Query 1: Exact reference number (e.g. market `2026-017` or decree `2026-0412`).
   - Query 2: Buyer acronym + project capacity/location in French (e.g. `STEG extension centrale 450 MW`).
   - Query 3: Supplier name or Arabic equivalent keywords + year.
2. **Capture the empty search result page:** Use `ingest_url` on the register's empty-results page and pass that `doc_id` first in `complete_task(..., outcome="not_found", doc_ids=[capture_id])`. Without a capture, the absence weight is cut in half.
3. **Check the date window:** Ensure your capture/search date is on or after `window_end`; a search predating the window end is rejected by validation.
4. **If the register is unreachable or gated:** Close the task as `blocked`, never `not_found`.
