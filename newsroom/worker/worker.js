// The Tech Brief newsroom control plane: admin dashboard, settings, scheduler (Europe/Dublin).
// Secrets: ADMIN_PASSWORD (dashboard login), GH_DISPATCH_TOKEN (optional, starts GitHub runs).
const REPO = 'AllrounderTechBrief/TheTechbrief-V2';
const SETTING_KEYS = ['publish_mode', 'newsletter_enabled', 'kill_switch', 'slots', 'daily_target',
  'model_research', 'model_classify', 'model_safety', 'min_gate_score'];
const ALLOWED = { publish_mode: ['dry_run', 'live'], newsletter_enabled: ['true', 'false'], kill_switch: ['true', 'false'] };

const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

function dublinNow(d = new Date()) {
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Dublin', year: 'numeric', month: '2-digit',
    day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }).formatToParts(d).map(x => [x.type, x.value]));
  return { date: `${p.year}-${p.month}-${p.day}`, hm: `${p.hour === '24' ? '00' : p.hour}:${p.minute}` };
}

async function settings(db) {
  const { results } = await db.prepare('SELECT key,value FROM admin_settings').all();
  return Object.fromEntries(results.map(r => [r.key, r.value]));
}

async function log(db, stage, level, message) {
  await db.prepare('INSERT INTO publication_logs(stage,level,message) VALUES (?,?,?)').bind(stage, level, String(message).slice(0, 1000)).run();
}

function timingSafeEqual(a, b) {
  const x = new TextEncoder().encode(a), y = new TextEncoder().encode(b);
  let diff = x.length ^ y.length;
  for (let i = 0; i < Math.max(x.length, y.length); i++) diff |= (x[i] || 0) ^ (y[i] || 0);
  return diff === 0;
}

function authed(req, env) {
  if (!env.ADMIN_PASSWORD) return null;
  const h = req.headers.get('Authorization') || '';
  if (!h.startsWith('Basic ')) return false;
  const [, pass] = atob(h.slice(6)).split(':');
  return timingSafeEqual(pass || '', env.ADMIN_PASSWORD);
}

async function runSlot(env, slotKey) {
  const db = env.DB;
  const lock = await db.prepare('INSERT OR IGNORE INTO scheduler_runs(slot) VALUES (?)').bind(slotKey).run();
  if (!lock.meta.changes) return 'already ran';
  const s = await settings(db);
  let status = 'ok', detail;
  if (s.kill_switch === 'true') { status = 'skipped'; detail = 'kill switch on'; }
  else if (!env.GH_DISPATCH_TOKEN) { status = 'skipped'; detail = 'Connect GitHub: GH_DISPATCH_TOKEN not set'; }
  else {
    const { results: src } = await db.prepare("SELECT id,url,licence,method FROM sources WHERE active=1").all();
    const r = await fetch(`https://api.github.com/repos/${REPO}/dispatches`, { method: 'POST',
      headers: { Authorization: `Bearer ${env.GH_DISPATCH_TOKEN}`, Accept: 'application/vnd.github+json', 'User-Agent': 'techbrief-newsroom' },
      body: JSON.stringify({ event_type: 'newsroom-slot', client_payload: { slot: slotKey, publish_mode: s.publish_mode, newsletter_enabled: s.newsletter_enabled, sources: src } }) });
    if (!r.ok) { status = 'error'; detail = `GitHub ${r.status}`; } else detail = 'pipeline started';
  }
  await db.prepare("UPDATE scheduler_runs SET finished_at=datetime('now'),status=?,detail=? WHERE slot=?").bind(status, detail, slotKey).run();
  await log(db, 'scheduler', status === 'error' ? 'error' : 'info', `${slotKey}: ${detail}`);
  return detail;
}

// Read the latest pipeline results from the repo and store them in D1 (once per run).
async function ingest(env) {
  if (!env.GH_DISPATCH_TOKEN) return;
  const db = env.DB;
  const r = await fetch(`https://api.github.com/repos/${REPO}/contents/data/newsroom/last_run.json?ref=main`, {
    headers: { Authorization: `Bearer ${env.GH_DISPATCH_TOKEN}`, Accept: 'application/vnd.github.raw+json', 'User-Agent': 'techbrief-newsroom' } });
  if (!r.ok) return;
  const run = await r.json();
  const done = await db.prepare("SELECT value FROM admin_settings WHERE key='last_ingested'").first();
  if (done && done.value === run.run_at) return;
  for (const st of (run.stories || []).slice(0, 300)) {
    await db.prepare('INSERT OR IGNORE INTO discovered_stories(source_id,url,norm_title,title,source_published,status,skip_reason,score) VALUES (?,?,?,?,?,?,?,?)')
      .bind(st.source_id, st.url, (st.title || '').toLowerCase(), st.title, st.source_published, st.status === 'new' ? `new (${st.handling})` : st.status, st.skip_reason || null, st.score ?? null).run();
  }
  for (const e of run.errors || []) await log(db, 'discovery', 'warn', `${e.source}: ${e.error}`);
  await log(db, 'discovery', 'info', `${run.run_at}: ${run.sources} sources, ${run.new} new, ${run.skipped} skipped`);
  await db.prepare("INSERT INTO admin_settings(key,value) VALUES ('last_ingested',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value").bind(run.run_at).run();
}

async function dashboard(env) {
  const db = env.DB, s = await settings(db);
  const q = sql => db.prepare(sql).all().then(r => r.results);
  const [sources, runs, logs, stories, arts, issues] = await Promise.all([
    q('SELECT id,name,category,licence,active FROM sources ORDER BY active DESC, licence, name'),
    q('SELECT * FROM scheduler_runs ORDER BY started_at DESC LIMIT 10'),
    q("SELECT * FROM publication_logs ORDER BY id DESC LIMIT 25"),
    q("SELECT title,status,skip_reason,discovered_at FROM discovered_stories ORDER BY id DESC LIMIT 25"),
    q('SELECT headline,slug,published_at,gate_result FROM generated_articles ORDER BY id DESC LIMIT 15'),
    q('SELECT edition_date,kind,status,buttondown_id,error FROM newsletter_issues ORDER BY id DESC LIMIT 10')]);
  const table = (rows, cols) => rows.length ? `<table><tr>${cols.map(c => `<th>${c}</th>`).join('')}</tr>${rows.map(r => `<tr>${cols.map(c => `<td>${esc(r[c])}</td>`).join('')}</tr>`).join('')}</table>` : '<p class="muted">Nothing yet.</p>';
  const sel = (k, opts) => `<label>${k}<select name="${k}">${opts.map(o => `<option ${s[k] === o ? 'selected' : ''}>${o}</option>`).join('')}</select></label>`;
  const txt = k => `<label>${k}<input name="${k}" value="${esc(s[k])}"></label>`;
  const srcRows = sources.map(r => `<tr><td>${esc(r.name)}</td><td>${esc(r.category)}</td><td>${esc(r.licence)}</td><td><form method="post" action="/admin/source"><input type="hidden" name="id" value="${esc(r.id)}"><button name="active" value="${r.active ? 0 : 1}">${r.active ? 'On — turn off' : 'Off — turn on'}</button></form></td></tr>`).join('');
  return `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>Newsroom admin — The Tech Brief</title><style>body{font:15px/1.45 system-ui,sans-serif;color:#0b1f3a;margin:0;background:#f5f8fc}header{background:#0b1f3a;color:#fff;padding:16px 24px}main{padding:20px 24px;max-width:1200px}h2{margin-top:28px}table{border-collapse:collapse;width:100%;background:#fff}td,th{border:1px solid #d7e0ec;padding:6px 8px;text-align:left;font-size:13px}label{display:inline-block;margin:6px 14px 6px 0}input,select{display:block;padding:6px}button{padding:6px 10px;cursor:pointer}.kill{background:${s.kill_switch === 'true' ? '#c62828' : '#0e8fa8'};color:#fff;border:0;padding:10px 16px;font-weight:700}.muted{color:#5b6b80}</style>
<header><b>The Tech Brief</b> — newsroom admin · Dublin time ${esc(dublinNow().date + ' ' + dublinNow().hm)}</header><main>
<form method="post" action="/admin/settings"><input type="hidden" name="kill_switch" value="${s.kill_switch === 'true' ? 'false' : 'true'}"><button class="kill">${s.kill_switch === 'true' ? 'Kill switch ON — publishing stopped. Click to resume' : 'Emergency stop: turn kill switch on'}</button></form>
<form method="post" action="/admin/run-now" style="margin-top:10px"><button>Run now (finds stories; results show here in about 15 minutes)</button></form>
<h2>Settings</h2><form method="post" action="/admin/settings">${sel('publish_mode', ALLOWED.publish_mode)}${sel('newsletter_enabled', ALLOWED.newsletter_enabled)}${txt('slots')}${txt('daily_target')}${txt('model_research')}${txt('model_classify')}${txt('model_safety')}${txt('min_gate_score')}<button>Save</button></form>
<h2>Scheduler</h2>${table(runs, ['slot', 'status', 'detail', 'finished_at'])}
<h2>Discovered and skipped stories</h2>${table(stories, ['title', 'status', 'skip_reason', 'discovered_at'])}
<h2>Published articles</h2>${table(arts, ['headline', 'slug', 'published_at', 'gate_result'])}
<h2>Newsletters</h2>${table(issues, ['edition_date', 'kind', 'status', 'buttondown_id', 'error'])}
<h2>Sources and rights</h2><table><tr><th>Source</th><th>Category</th><th>Licence</th><th>Status</th></tr>${srcRows}</table>
<h2>Log</h2>${table(logs, ['at', 'stage', 'level', 'message'])}</main>`;
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (url.pathname === '/health') {
      const last = await env.DB.prepare('SELECT slot,status,finished_at FROM scheduler_runs ORDER BY started_at DESC LIMIT 1').first();
      return Response.json({ ok: true, last_run: last || null });
    }
    if (!url.pathname.startsWith('/admin')) return new Response('Not found', { status: 404 });
    const a = authed(req, env);
    if (a === null) return new Response('Admin login not set up yet: add the ADMIN_PASSWORD secret to this Worker.', { status: 503 });
    if (!a) return new Response('Login required', { status: 401, headers: { 'WWW-Authenticate': 'Basic realm="Tech Brief admin"' } });
    if (req.method === 'POST') {
      if (req.headers.get('Origin') && new URL(req.headers.get('Origin')).host !== url.host) return new Response('Bad origin', { status: 403 });
      const f = await req.formData();
      if (url.pathname === '/admin/settings') {
        for (const [k, v] of f) {
          if (!SETTING_KEYS.includes(k)) continue;
          if (ALLOWED[k] && !ALLOWED[k].includes(v)) continue;
          await env.DB.prepare("INSERT INTO admin_settings(key,value,updated_at) VALUES (?,?,datetime('now')) ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at").bind(k, String(v).slice(0, 200)).run();
          await log(env.DB, 'admin', 'info', `setting ${k} = ${v}`);
        }
      } else if (url.pathname === '/admin/run-now') {
        const n = dublinNow();
        const r = await runSlot(env, `manual ${n.date} ${n.hm}`);
        await log(env.DB, 'admin', 'info', `run now: ${r}`);
      } else if (url.pathname === '/admin/source') {
        await env.DB.prepare('UPDATE sources SET active=? WHERE id=?').bind(f.get('active') === '1' ? 1 : 0, f.get('id')).run();
        await log(env.DB, 'admin', 'info', `source ${f.get('id')} active=${f.get('active')}`);
      }
      return Response.redirect(new URL('/admin', url).toString(), 303);
    }
    return new Response(await dashboard(env), { headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' } });
  },
  async scheduled(event, env, ctx) {
    const now = dublinNow(new Date(event.scheduledTime));
    const s = await settings(env.DB);
    const slots = (s.slots || '').split(',').map(x => x.trim());
    // cron fires every 15 min; a slot runs in the 15-minute window that starts at its Dublin time
    const [h, m] = now.hm.split(':').map(Number);
    const due = slots.find(t => { const [sh, sm] = t.split(':').map(Number); const d = (h * 60 + m) - (sh * 60 + sm); return d >= 0 && d < 15; });
    if (due) ctx.waitUntil(runSlot(env, `${now.date} ${due}`));
    ctx.waitUntil(ingest(env).catch(e => log(env.DB, 'discovery', 'error', 'ingest failed: ' + e.message)));
  },
};
