"""Newsroom Part 2: discovery. Reads active sources (from the scheduler payload or the registry),
fetches RSS/Atom, keeps technology stories, drops duplicates and old items, and records rights handling.
No AI and no publishing here. Output: data/newsroom/last_run.json (read back by the Cloudflare dashboard).

python scripts/newsroom.py discover [--payload payload.json]
"""
import datetime as dt, hashlib, json, os, re, sys, time
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, 'data', 'newsroom')
SEEN = os.path.join(OUT_DIR, 'seen.json')
LAST = os.path.join(OUT_DIR, 'last_run.json')
MAX_AGE_DAYS = 3
ADAPTABLE = {'OGL-3.0', 'CC-BY-4.0', 'CC0'}

TECH = re.compile(r'\b(ai|artificial intelligence|machine learning|model|chip|semiconductor|processor|gpu|cpu|software|'
                  r'app|cloud|data|cyber|security|vulnerabilit|malware|ransomware|privacy|encryption|quantum|robot|'
                  r'satellite|space|rocket|telescope|5g|broadband|internet|online|digital|computer|computing|'
                  r'algorithm|open.source|developer|smartphone|device|electric vehicle|battery|autonomous|drone|'
                  r'startup|research|technology|tech|platform|network|spectrum|telecom)', re.I)
OFFTOPIC = re.compile(r'\b(court|sentenc|jail|prison|honours list|obituar|funeral|celebrity|weather warning|flood|'
                      r'recipe|football|cricket|vaccin|hospital|nhs|pension|tax credit|visa|asylum|appointment of|'
                      r'consultation outcome|statutory instrument|road closure)\b', re.I)


def norm(t):
    return re.sub(r'[^a-z0-9 ]', '', (t or '').lower()).strip()


def tech_score(title, summary=''):
    text = f'{title} {summary}'
    if OFFTOPIC.search(title):
        return 0.0
    return min(1.0, len(set(m.lower() for m in TECH.findall(text))) / 3)


def handling(licence):
    return 'article_candidate' if licence in ADAPTABLE else 'discovery_only'


def load_sources(payload_path=None):
    if payload_path and os.path.exists(payload_path):
        p = json.load(open(payload_path, encoding='utf-8'))
        if p.get('sources'):
            return p['sources']
    st = json.load(open(os.path.join(ROOT, 'data', 'sources_state.json'), encoding='utf-8'))
    srcs = st.get('sources', st)
    lic = {'OGL_V3_ITEM_CHECK': 'OGL-3.0', 'CC_BY_4_0_ITEM_CHECK': 'CC-BY-4.0'}
    return [{'id': k, 'url': v.get('feed_url'), 'licence': lic.get(v.get('rights_status'), 'UNKNOWN_OR_RESTRICTED'), 'method': 'rss'}
            for k, v in srcs.items() if isinstance(v, dict) and v.get('enabled') and v.get('feed_url')]


def safe_url(u):
    p = urlparse(u or '')
    return p.scheme == 'https' and p.hostname and not re.match(r'^(localhost|127\.|10\.|192\.168\.|169\.254\.|0\.)', p.hostname)


def fetch(src):
    import feedparser, requests
    r = requests.get(src['url'], timeout=20, headers={'User-Agent': 'TheTechBrief-newsroom/1.0 (+https://thetechbrief.net)'})
    r.raise_for_status()
    return feedparser.parse(r.content).entries[:30]


def discover(sources, fetcher=fetch, now=None, seen=None):
    now = now or time.time()
    seen = seen if seen is not None else {}
    stories, errors = [], []
    for src in sources:
        if src.get('method', 'rss') != 'rss':
            continue
        if not safe_url(src.get('url')):
            errors.append({'source': src.get('id'), 'error': 'unsafe or missing URL'}); continue
        try:
            entries = fetcher(src)
        except Exception as ex:
            errors.append({'source': src.get('id'), 'error': str(ex)[:200]}); continue
        for e in entries:
            title, link = (e.get('title') or '').strip(), e.get('link') or ''
            pub = e.get('published_parsed') or e.get('updated_parsed')
            ts = time.mktime(pub) if pub else None
            row = {'source_id': src.get('id'), 'url': link, 'title': title[:300],
                   'source_published': dt.datetime.utcfromtimestamp(ts).isoformat() + 'Z' if ts else None,
                   'licence': src.get('licence'), 'handling': handling(src.get('licence'))}
            key = hashlib.sha1(norm(title).encode()).hexdigest()
            if not title or not link.startswith('https://'):
                row.update(status='skipped', skip_reason='missing title or link')
            elif link in seen or key in seen:
                continue
            elif ts is None:
                row.update(status='skipped', skip_reason='no publication date')
            elif now - ts > MAX_AGE_DAYS * 86400:
                row.update(status='skipped', skip_reason=f'older than {MAX_AGE_DAYS} days')
            elif ts - now > 86400:
                row.update(status='skipped', skip_reason='date in the future')
            else:
                score = tech_score(title, re.sub('<[^>]+>', ' ', e.get('summary', ''))[:500])
                if score < 0.34:
                    row.update(status='skipped', skip_reason='not technology', score=score)
                else:
                    row.update(status='new', score=score)
            seen[link] = seen[key] = int(now)
            stories.append(row)
    return stories, errors


def main(argv):
    payload = argv[argv.index('--payload') + 1] if '--payload' in argv else None
    os.makedirs(OUT_DIR, exist_ok=True)
    seen = json.load(open(SEEN)) if os.path.exists(SEEN) else {}
    cutoff = time.time() - 30 * 86400
    seen = {k: v for k, v in seen.items() if v > cutoff}
    sources = load_sources(payload)
    stories, errors = discover(sources, seen=seen)
    run = {'run_at': dt.datetime.utcnow().isoformat() + 'Z', 'sources': len(sources),
           'new': sum(s['status'] == 'new' for s in stories), 'skipped': sum(s['status'] == 'skipped' for s in stories),
           'errors': errors, 'stories': stories, 'publish': 'none (Part 2: discovery only)'}
    json.dump(seen, open(SEEN, 'w'))
    json.dump(run, open(LAST, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f"{run['sources']} sources, {run['new']} new, {run['skipped']} skipped, {len(errors)} errors")
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
