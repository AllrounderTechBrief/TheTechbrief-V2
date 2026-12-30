# Claude Opus 5.5 — The Tech Brief source-pack implementation

Implement the supplied source pack in the existing The Tech Brief repository. Keep this task narrow; do not redesign the website or replace its stack.

## Inputs
- `thetechbrief-starter-feeds.opml` — importable feed list grouped into the site's eight categories.
- `thetechbrief-source-registry.json` — canonical source metadata, rights statuses, licence links, exclusions, attribution text and dataset portals. **This JSON is the source of truth for rights; OPML custom attributes are advisory.**

## Goal
Integrate these sources into the existing feed ingestion and editorial workflow so The Tech Brief can create original short technology briefs only when the specific source item has a suitable reuse basis. Preserve current design, URLs, category names, article schema and working features.

## Non-negotiable rights gate
1. An RSS/Atom URL is a discovery endpoint, not a content licence. Never infer permission from feed availability, public accessibility, a government domain, or a feed description.
2. Default every unknown source/item to `DISCOVERY_ONLY`. No automatic article draft, text reuse, image reuse or publication until rights checks pass.
3. Permit an original AI-assisted draft only when the individual item is confirmed as:
   - GOV.UK content covered by OGL v3.0; or
   - EU-owned Eurostat content covered by CC BY 4.0 / its applicable reuse notice.
   Apply the correct attribution, link to the licence, identify adaptation, and exclude third-party material, logos, personal data and item-level exceptions.
4. PIB is `REPRODUCTION_PERMITTED_FACTS_ONLY_REVIEW`: its policy permits accurate reproduction of eligible government material but is not an explicit blanket AI-adaptation licence. Do not copy or closely paraphrase. Use facts only, require editor review, and do not enable automatic drafting by default.
5. NIST, FTC and NSF records are discovery-only for this Ireland-based site until item-level and cross-border rights are reviewed. U.S. public-domain status is not to be assumed to resolve worldwide rights. Never reuse their images/logos. Canada feeds are discovery-only until the specific page/item and department terms confirm an adaptation licence. JPL is discovery-only pending item rights checks.
6. Singapore NEA news is on hold: do not ingest or draft from it. Singapore and India open-data portals are dataset sources, not RSS article feeds; use only datasets whose own metadata shows the relevant open licence.
7. Never auto-publish. Generate drafts only; require an explicit human approval step.

## Implementation (minimal changes)
1. Inspect only the feed ingestion, source configuration, article draft, attribution and publishing modules needed for this task. Reuse existing architecture and database schema where possible. Do not perform a broad audit or refactor unrelated code.
2. Parse RSS **and Atom**. Import unique feeds from the OPML/registry without creating duplicate feed records when a feed appears in several category folders. Preserve category mapping.
3. Seed/update source metadata idempotently from the JSON registry: source ID, publisher, country, feed URL/format, category mappings, rights status, licence/policy URL, attribution template, drafting mode, enabled flag and last-checked timestamp. Do not overwrite user-edited settings or existing article data.
4. Implement a hard rights gate at the point where a feed item becomes an AI draft. Check source status AND item-level licence status. A category match or source-level approval alone is insufficient where the registry requires an item check. If blocked, retain only permitted discovery metadata (title, URL, source, date); do not send article text or feed description to the LLM. Even for OGL/CC BY items, send source text to an external model only after the item-level licence check and confirmation that the LLM provider's data-processing terms are acceptable; otherwise work from independently verified facts.
5. For eligible items, write a genuinely original, concise brief from verified facts. Do not copy RSS descriptions, reproduce paragraphs, or paraphrase sentence-by-sentence. Keep names, dates, numbers, technical claims and qualifications exact. Do not infer missing facts. If one primary source is the only evidence, label it as an official announcement/claim rather than independent confirmation.
6. Store provenance with every draft: source ID, original URL, publisher, original title, published/retrieved dates, item rights decision, licence/policy URL, attribution text, and editor approval state. Show visible source attribution and an original-source link on the article.
7. Disable publisher images, thumbnails, logos, seals and other media by default. Never use a source image merely because the feed contains an image URL.
8. Treat `datasetSources` separately from RSS. Do not try to import data portals into an RSS reader. For India GODL-India, Singapore ODL and eligible Eurostat/Canada datasets, require dataset-level licence metadata, capture attribution and exclude personal/third-party or otherwise excluded data. Do not build an API connector unless the repository already has a suitable data-source interface; a clear disabled/configurable registry entry is sufficient for this pass.
9. Keep Gaming honest: no dedicated game-news feed in this pack is cleared for automatic reuse. Do not fill the category with invented stories or unapproved commercial publishers. Existing FTC/NIST entries are adjacent discovery sources only.
10. Add a small admin-visible rights state (e.g. Cleared after item check / Facts-only review / Discovery only / Hold) and prevent a user from accidentally enabling drafting for a blocked source without recording the item-level evidence and approval.

## Verification
- Validate OPML XML and JSON; confirm all feed URLs are unique in storage even though OPML repeats them under categories.
- Test RSS and Atom parsing with fixtures; test duplicate handling, category assignment, attribution rendering and rights-gate decisions for every status in the registry.
- Verify no discovery-only or hold source can reach the LLM draft endpoint.
- Run the existing relevant tests/build only. Do not change unrelated files to make the build pass; report any pre-existing failure separately.
- If live endpoint checks fail from the development environment, mark them `unverified/unreachable` rather than silently replacing URLs. Provide a compact table of URLs and HTTP/parser results.

## Deliverables
Implement the data/config and code changes, add/update focused tests, and report: files changed, feed count, category counts, sources enabled for item-checked drafting, sources kept discovery-only, blockers, and test results. Do not claim legal approval; the registry is an operational rights-control list, not legal advice.

**Token discipline:** read the two supplied data files once, inspect only relevant modules, make the smallest coherent changes, avoid repeated repository summaries, avoid broad refactors, and return a concise completion report.