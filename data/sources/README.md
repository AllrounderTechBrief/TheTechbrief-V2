# The Tech Brief — Starter Source Pack

Files:
- `thetechbrief-starter-feeds.opml` — OPML 2.0, organised under AI, Gadgets, Security, Cars, Gaming, Business, Work tech and How-to. Feed entries repeat across categories by design.
- `thetechbrief-source-registry.json` — canonical rights-aware source registry, data portals, attribution templates, caveats and excluded/hold sources.
- `opus-5.5-implementation-prompt.md` — compact implementation prompt for Claude Opus 5.5 / Claude Code.

## Important interpretation

An OPML feed import only subscribes to an RSS/Atom endpoint. It does **not** grant rights to republish, adapt or feed the content to an AI system. The JSON registry is authoritative for drafting permissions. Several feeds are included for discovery only and must remain blocked from automatic article generation.

The clearest adaptation permissions in this pack are eligible GOV.UK items covered by OGL v3.0 and EU-owned Eurostat material covered by CC BY 4.0 / its applicable reuse notice, subject to individual item checks and exclusions. PIB's policy allows accurate reproduction of eligible PIB-owned material, but does not expressly provide a blanket AI-adaptation licence; it is therefore facts-only/editor-review by default. U.S. and Canadian government feeds are discovery-only for this Ireland-based project pending item-level/cross-border checks.

Singapore's `data.gov.sg` and India's `data.gov.in` are **dataset portals, not RSS feeds**. Use only individual datasets offered under their stated open-data licence and preserve required attribution. Singapore NEA's RSS exists but its site terms restrict reproduction; it is intentionally excluded from OPML and listed as HOLD in the registry.

The pack does not certify legality for every item. Check current licence terms and consider Irish/EU legal advice before scaling automated republication.
