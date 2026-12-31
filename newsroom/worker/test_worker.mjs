import w from './worker.js';
import assert from 'node:assert';
// minimal in-memory D1 fake
function fakeDB(settings) {
  const runs = new Set(), logs = [];
  return { runs, logs, prepare(sql) { let args = []; const st = {
    bind(...a) { args = a; return st; },
    async all() { if (sql.startsWith('SELECT key,value')) return { results: Object.entries(settings).map(([key, value]) => ({ key, value })) }; return { results: [] }; },
    async run() { if (sql.includes('INSERT OR IGNORE INTO scheduler_runs')) { const had = runs.has(args[0]); runs.add(args[0]); return { meta: { changes: had ? 0 : 1 } }; }
      if (sql.includes('publication_logs')) logs.push(args); return { meta: { changes: 1 } }; },
    async first() { return null; } }; return st; } };
}
const tasks = []; const ctx = { waitUntil: p => tasks.push(p) };
const db = fakeDB({ slots: '07:00,13:00,19:00', kill_switch: 'false' });
// 07:00 Dublin in winter = 07:00 UTC; in summer = 06:00 UTC
await w.scheduled({ scheduledTime: Date.parse('2026-12-31T07:00:00Z') }, { DB: db }, ctx);
await w.scheduled({ scheduledTime: Date.parse('2026-12-31T07:05:00Z') }, { DB: db }, ctx);
await Promise.all(tasks);
assert.equal(db.runs.size, 1, 'one run per slot, no duplicates');
assert.match(db.logs[0][2], /GH_DISPATCH_TOKEN not set/);
await w.scheduled({ scheduledTime: Date.parse('2027-07-01T06:00:00Z') }, { DB: db }, ctx); await Promise.all(tasks);
assert.ok(db.runs.has('2027-07-01 07:00'), 'summer time handled');
await w.scheduled({ scheduledTime: Date.parse('2026-12-31T09:00:00Z') }, { DB: db }, ctx); await Promise.all(tasks);
assert.equal(db.runs.size, 2, 'no run outside slots');
const kdb = fakeDB({ slots: '07:00', kill_switch: 'true' }); tasks.length = 0;
await w.scheduled({ scheduledTime: Date.parse('2026-12-31T07:00:00Z') }, { DB: kdb, GH_DISPATCH_TOKEN: 'x' }, ctx); await Promise.all(tasks);
assert.match(kdb.logs[0][2], /kill switch on/);
// admin auth
let r = await w.fetch(new Request('https://x/admin'), { DB: db }); assert.equal(r.status, 503);
r = await w.fetch(new Request('https://x/admin'), { DB: db, ADMIN_PASSWORD: 'pw' }); assert.equal(r.status, 401);
r = await w.fetch(new Request('https://x/admin', { headers: { Authorization: 'Basic ' + btoa('a:wrong') } }), { DB: db, ADMIN_PASSWORD: 'pw' }); assert.equal(r.status, 401);
r = await w.fetch(new Request('https://x/nope'), { DB: db }); assert.equal(r.status, 404);
console.log('worker tests passed');
