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
