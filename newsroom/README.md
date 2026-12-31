# Newsroom control plane (Cloudflare)

- Worker: `techbrief-newsroom` (https://techbrief-newsroom.itabmum.workers.dev)
- Database: D1 `techbrief-newsroom` (id 975e50ed-d5cd-497a-a52b-e10429177951), schema in `migrations/`
- Cron: every 15 minutes; runs each slot in `admin_settings.slots` once, on Europe/Dublin time (summer time handled). A slot is locked in `scheduler_runs`, so it never runs twice.
- Admin: `/admin` (login needed). Health: `/health`.

Defaults: publish_mode=dry_run, newsletter_enabled=false, kill switch off. Unknown-licence sources are discovery only.

Secrets (set in Cloudflare, never in the repo):
- `ADMIN_PASSWORD` — dashboard login.
- `GH_DISPATCH_TOKEN` — added in Part 2; lets each slot start the GitHub pipeline.

Tests: `node newsroom/worker/test_worker.mjs`

## AI providers (free-first fallback)
`scripts/llm.py` tries, in order: Groq → Cloudflare Workers AI (`@cf/openai/gpt-oss-120b`, 10,000 free neurons/day, capped at 40 calls) → Gemini (`gemini-3.5-flash-lite`) → OpenRouter (`openrouter/free`, 50 free requests/day). A provider that is out of quota or down is skipped for the rest of the run. Only public, licence-cleared source text is sent; e-mail addresses are removed first. Gemini's free tier and some OpenRouter free models may use prompts to improve their models, which is acceptable only because nothing private is ever sent. Check keys any time: GitHub → Actions → "AI keys check" → Run workflow.

## AI disclosure (legal requirement)
Articles are written by AI without human review, so EU AI Act Art. 50(4) (in force since 2 Aug 2026) requires each article to say it was AI-generated. Do not remove the label.

## Original briefs (scripts/briefs.py)
Runs inside every site build. Publishers (9to5Mac, The Verge, Hacker News …) are discovery only: their titles rank stories and their links appear as "Also covered by"; their text is never shown or sent to AI. Facts come from primary sources (company feeds; GOV.UK, EU, NIST, arXiv pages under their licences). Two AI stages: facts with exact quotes (unverified facts dropped), then an original headline, brief and "Why it matters". Failures are skipped and logged in `data/briefs_log.json` (also shows each feed's health). Pages go to `docs/news/`. Remove a story: add its primary URL to `data/takedowns.json` → `urls`.
