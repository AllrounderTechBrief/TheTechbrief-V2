CREATE TABLE IF NOT EXISTS sources (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, domain TEXT NOT NULL, url TEXT NOT NULL,
  method TEXT NOT NULL DEFAULT 'rss', tier TEXT NOT NULL DEFAULT 'primary', category TEXT,
  licence TEXT NOT NULL DEFAULT 'UNKNOWN_OR_RESTRICTED', licence_url TEXT, attribution TEXT,
  image_use TEXT NOT NULL DEFAULT 'none', commercial_reuse INTEGER NOT NULL DEFAULT 0,
  adaptation_allowed INTEGER NOT NULL DEFAULT 0, restrictions TEXT,
  active INTEGER NOT NULL DEFAULT 0, last_checked TEXT, created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS discovered_stories (
  id INTEGER PRIMARY KEY AUTOINCREMENT, source_id TEXT, url TEXT NOT NULL UNIQUE, norm_title TEXT,
  title TEXT, event_date TEXT, source_published TEXT, discovered_at TEXT DEFAULT (datetime('now')),
  status TEXT NOT NULL DEFAULT 'new', skip_reason TEXT, score REAL);
CREATE INDEX IF NOT EXISTS ix_stories_status ON discovered_stories(status);
CREATE INDEX IF NOT EXISTS ix_stories_norm ON discovered_stories(norm_title);
CREATE TABLE IF NOT EXISTS story_claims (
  id INTEGER PRIMARY KEY AUTOINCREMENT, story_id INTEGER NOT NULL, claim TEXT NOT NULL,
  evidence_url TEXT, publisher TEXT, published_at TEXT, note TEXT, status TEXT NOT NULL DEFAULT 'unverified');
CREATE TABLE IF NOT EXISTS generated_articles (
  id INTEGER PRIMARY KEY AUTOINCREMENT, story_id INTEGER, slug TEXT UNIQUE, headline TEXT, summary TEXT,
  body TEXT, category TEXT, tags TEXT, hero TEXT, sources_json TEXT, provenance_json TEXT, seo_json TEXT,
  verification TEXT, gate_score REAL, gate_result TEXT, published_at TEXT, updated_at TEXT, canonical TEXT,
  idem_key TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS newsletter_issues (
  id INTEGER PRIMARY KEY AUTOINCREMENT, edition_date TEXT NOT NULL, kind TEXT NOT NULL,
  idem_key TEXT NOT NULL UNIQUE, buttondown_id TEXT, status TEXT NOT NULL DEFAULT 'pending',
  error TEXT, created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS scheduler_runs (
  slot TEXT PRIMARY KEY, started_at TEXT DEFAULT (datetime('now')), finished_at TEXT,
  status TEXT NOT NULL DEFAULT 'running', detail TEXT);
CREATE TABLE IF NOT EXISTS publication_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT DEFAULT (datetime('now')), stage TEXT, level TEXT, message TEXT);
CREATE INDEX IF NOT EXISTS ix_logs_at ON publication_logs(at);
CREATE TABLE IF NOT EXISTS admin_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT DEFAULT (datetime('now')));
INSERT OR IGNORE INTO admin_settings(key,value) VALUES
 ('publish_mode','dry_run'),('newsletter_enabled','false'),('kill_switch','false'),
 ('timezone','Europe/Dublin'),('slots','07:00,13:00,19:00'),('daily_target','4-6'),
 ('model_research','openai/gpt-oss-120b'),('model_classify','openai/gpt-oss-20b'),
 ('model_safety','openai/gpt-oss-safeguard-20b'),('min_gate_score','0.75');
