"""Source registry + rights gate.

data/sources/thetechbrief-source-registry.json is the rights authority (OPML attributes are advisory).
`python scripts/source_rights.py sync`   seeds/updates data/sources_state.json (idempotent, keeps editor edits)
`python scripts/source_rights.py status` prints the rights table and writes data/RIGHTS_STATUS.md
`python scripts/source_rights.py clear <item_url> --source ID --licence-url URL --by NAME`
    records item-level licence evidence (only accepted for sources whose status allows drafting).
This is an operational rights-control list, not legal advice.
"""
import json, os, sys, time
import xml.etree.ElementTree as ET
from urllib.parse import urlparse

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
SRC = os.path.join(ROOT, 'data', 'sources')
REGISTRY = os.path.join(SRC, 'thetechbrief-source-registry.json')
OPML = os.path.join(SRC, 'thetechbrief-starter-feeds.opml')
STATE = os.path.join(ROOT, 'data', 'sources_state.json')
EVIDENCE = os.path.join(ROOT, 'data', 'item_rights.json')
CONFIG = os.path.join(ROOT, 'data', 'rights_config.json')

DRAFTABLE = {'OGL_V3_ITEM_CHECK', 'CC_BY_4_0_ITEM_CHECK'}
FACTS_ONLY = {'REPRODUCTION_PERMITTED_FACTS_ONLY_REVIEW'}
# registry category -> site section slug used by pipeline/front page
SECTION = {'AI': 'ai-news', 'Gadgets': 'mobile-gadgets', 'Security': 'cybersecurity-updates', 'Cars': 'evs-automotive',
           'Gaming': 'gaming', 'Business': 'startups-business', 'Work tech': 'enterprise-tech', 'How-to': 'how-to'}
LABEL = {'CLEARED_AFTER_ITEM_CHECK': 'Cleared after item check', 'FACTS_ONLY_REVIEW': 'Facts-only review',
         'DISCOVERY_ONLY': 'Discovery only', 'HOLD': 'Hold'}
EDITOR_KEYS = ('enabled', 'drafting_mode', 'notes')  # never overwritten by sync


def _load(p, default):
    try: return json.load(open(p, encoding='utf-8'))
    except Exception: return default


def _save(p, d):
    json.dump(d, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, sort_keys=True)


def rights_state(status):
    if status in DRAFTABLE: return 'CLEARED_AFTER_ITEM_CHECK'
    if status in FACTS_ONLY: return 'FACTS_ONLY_REVIEW'
    if status.startswith('HOLD') or status.startswith('REMOVED'): return 'HOLD'
    return 'DISCOVERY_ONLY'


def opml_feeds(path=OPML):
    """{xmlUrl: set(categories)} from the top-level category folders; duplicates collapse."""
    out = {}
    for cat in ET.parse(path).getroot().find('body'):
        for o in cat.iter('outline'):
            u = o.get('xmlUrl')
            if u: out.setdefault(u, set()).add(cat.get('text'))
    return out


def sync(now=None):
    reg = _load(REGISTRY, None)
    if not reg: raise SystemExit('registry missing: ' + REGISTRY)
    cats = opml_feeds()
    state = _load(STATE, {'sources': {}, 'datasets': {}})
    ts = now or time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    by_url = {}
    for sid, f in reg['feeds'].items():
        url = f['xmlUrl']
        if url in by_url: continue  # one record per feed URL
        by_url[url] = sid
        old = state['sources'].get(sid, {})
        rec = {'source_id': sid, 'publisher': f['publisher'], 'title': f['title'], 'country': f['country'],
               'feed_url': url, 'format': f['format'], 'rights_status': f['rightsStatus'],
               'rights_state': rights_state(f['rightsStatus']), 'licence_url': f.get('licenseUrl', ''),
               'attribution': f.get('attribution', ''), 'requires_item_check': True,
               'categories': sorted(set(f.get('categories', [])) | cats.get(url, set())), 'last_checked': ts,
               'enabled': True, 'notes': '',
               'drafting_mode': 'item_checked_draft' if f['rightsStatus'] in DRAFTABLE else
                                ('facts_only_review' if f['rightsStatus'] in FACTS_ONLY else 'discovery_only')}
        for k in EDITOR_KEYS:
            if k in old: rec[k] = old[k]
        if rec['rights_state'] != 'CLEARED_AFTER_ITEM_CHECK' and rec['drafting_mode'] == 'item_checked_draft':
            rec['drafting_mode'] = 'discovery_only'  # a blocked source can never be switched to drafting here
        state['sources'][sid] = rec
    for x in reg.get('excludedOrHold', []):
        state['sources'][x['id']] = {**state['sources'].get(x['id'], {}), 'source_id': x['id'], 'title': x['title'],
                                     'feed_url': x.get('url', ''), 'rights_status': x['rightsStatus'],
                                     'rights_state': 'HOLD', 'enabled': False, 'drafting_mode': 'none',
                                     'categories': [], 'last_checked': ts}
    for x in reg.get('datasetSources', []):  # datasets are not RSS: registry entry only, disabled
        old = state['datasets'].get(x['id'], {})
        state['datasets'][x['id']] = {'id': x['id'], 'title': x['title'], 'url': x['url'], 'country': x.get('country'),
                                      'licence_url': x.get('licenseUrl', ''), 'rights_status': x['rightsStatus'],
                                      'requires_dataset_level_licence': True, 'attribution': x.get('attribution', ''),
                                      'enabled': old.get('enabled', False), 'last_checked': ts}
    _save(STATE, state)
    return state


def sources():
    return _load(STATE, {'sources': {}})['sources']


def source_for_url(feed_url):
    for s in sources().values():
        if s.get('feed_url') == feed_url: return s
    return None


def registry_hosts():
    """Hosts of non-HOLD registry feeds: allowed for discovery (title/link/date only)."""
    out = set()
    for s in sources().values():
        if s.get('rights_state') != 'HOLD' and s.get('enabled') and s.get('feed_url'):
            h = (urlparse(s['feed_url']).hostname or '').lower()
            out.add(h[4:] if h.startswith('www.') else h)
    return out


def llm_terms_ok():
    return bool(_load(CONFIG, {}).get('llm_provider_terms_accepted'))


def decide(source, item_url, evidence=None):
    """Rights decision for one feed item. Returns (decision, reason).
    DRAFT_ALLOWED  -> source text may go to the drafting LLM
    FACTS_ONLY     -> editor writes from verified facts; nothing goes to the LLM
    DISCOVERY_ONLY -> keep title, url, source, date only
    HOLD           -> do not ingest"""
    if not source: return 'DISCOVERY_ONLY', 'unknown source'
    st = source.get('rights_state')
    if st == 'HOLD' or not source.get('enabled'): return 'HOLD', 'source on hold or disabled'
    if st == 'FACTS_ONLY_REVIEW': return 'FACTS_ONLY', 'facts-only, editor review'
    if st != 'CLEARED_AFTER_ITEM_CHECK' or source.get('drafting_mode') != 'item_checked_draft':
        return 'DISCOVERY_ONLY', source.get('rights_status', 'not cleared')
    ev = (evidence if evidence is not None else _load(EVIDENCE, {})).get(item_url)
    if not ev or ev.get('source_id') != source['source_id'] or not ev.get('licence_confirmed') \
            or not ev.get('third_party_excluded') or not ev.get('checked_by'):
        return 'DISCOVERY_ONLY', 'item licence not yet checked'
    if not llm_terms_ok(): return 'DISCOVERY_ONLY', 'LLM provider terms not accepted in data/rights_config.json'
    return 'DRAFT_ALLOWED', 'item licence evidence recorded'


def clear_item(item_url, source_id, licence_url, by):
    s = sources().get(source_id)
    if not s or s.get('rights_state') != 'CLEARED_AFTER_ITEM_CHECK':
        raise SystemExit(f'refused: {source_id} is not a licence-based source ({s and s.get("rights_status")})')
    ev = _load(EVIDENCE, {})
    ev[item_url] = {'source_id': source_id, 'licence_confirmed': True, 'third_party_excluded': True,
                    'licence_url': licence_url, 'checked_by': by,
                    'checked_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    _save(EVIDENCE, ev)


def status_table():
    rows = ['| Source | Rights state | Status | Drafting | Categories |', '|---|---|---|---|---|']
    for s in sorted(sources().values(), key=lambda s: (s.get('rights_state', ''), s['source_id'])):
        rows.append(f"| {s['source_id']} | {LABEL.get(s.get('rights_state'), '?')} | {s.get('rights_status')} | "
                    f"{s.get('drafting_mode')} | {', '.join(s.get('categories', []))} |")
    t = '# Source rights status (generated)\n\nOperational control list, not legal advice.\n\n' + '\n'.join(rows) + '\n'
    open(os.path.join(ROOT, 'data', 'RIGHTS_STATUS.md'), 'w', encoding='utf-8').write(t)
    return t


if __name__ == '__main__':
    a = sys.argv[1:]
    if not a or a[0] == 'sync': sync(); print(status_table())
    elif a[0] == 'status': print(status_table())
    elif a[0] == 'clear':
        g = lambda k: a[a.index(k) + 1]
        clear_item(a[1], g('--source'), g('--licence-url'), g('--by')); print('recorded')
