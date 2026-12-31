---
name: corroborate_independent_origins
summary: Escape press echo chambers by tracing news citations back to primary official, audit, or funder documents
specialists: web_news, official, funders_audit, social, telegram
claim_types: procurement, public_funds, conflict_of_interest, financial_crime, factual_statement
---
# Playbook: Corroborating Across Independent Origins

Caligula collapses articles that cite or copy the same leak into **one origin cluster** (counted once). Finding five press rewrites does not raise confidence.

1. **Inspect citations inside secondary articles:** When `read_document` reveals an article quoting a JORT issue, Cour des comptes report, World Bank project ID, or ministry communiqué, do not stop at the article.
2. **Post a cross-specialist lead:** Call `post_lead(to="official", ...)` or `post_lead(to="funders_audit", ...)` with the exact decree number, project code, or URL so the right specialist fetches the primary record.
3. **Prefer harder-to-falsify sources:** Prioritize `audit` (0.85), `foreign_mirror` (0.80), `archive` (0.75), and `statistics`/`osint` (0.70) over `news` (0.35) or `social` (0.15).
4. **Check both sides:** If a sub-claim rests on one origin, explicitly search for independent corroboration OR exonerating/innocent explanations (emergency decree, erratum, price shock).
