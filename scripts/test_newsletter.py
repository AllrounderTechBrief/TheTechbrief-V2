import json, os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(__file__))
import newsletter as n

now = time.time()
items = [{'title': f'Story {i} about Eurostat data', 'url': f'https://ec.europa.eu/x{i}', 'ts': now - 3600, 'section': 'business',
          'name': 'Eurostat', 'score': i} for i in range(5)]
items.append({'title': 'Blocked publisher story', 'url': 'https://techcrunch.com/a', 'ts': now, 'section': 'ai', 'score': 9})
items.append({'title': 'Old story', 'url': 'https://ec.europa.eu/old', 'ts': now - 9 * 86400, 'section': 'ai', 'score': 9})
tmp = tempfile.mkdtemp()
n.fp.LAST = os.path.join(tmp, 'last.json'); json.dump({'lead': items}, open(n.fp.LAST, 'w'))
n.allowed = lambda u: 'techcrunch' not in u
n.ISSUES = tmp
os.environ.pop('BUTTONDOWN_API_KEY', None)
got = n.stories(1)
assert len(got) == 5 and all('techcrunch' not in s['url'] for s in got), got
assert len(n.stories(7)) == 5
body = n.render(got, 'Daily check', 'intro', images=False)
assert 'TL;DR' in body and 'Privacy policy' in body and 'Blocked' not in body and '<img' not in body
assert n.main(['x', 'daily', '--dry-run']) == 0 and any(f.startswith('daily-') for f in os.listdir(tmp))
sent = []
n._req = lambda *a, **k: sent.append((a, k)) or type('R', (), {'status_code': 400, 'text': 'no'})()
n.send('s', 'b', 'k', editor_only=True)
assert all('filters' in k['json'] or k['json']['status'] == 'draft' for a, k in sent if a[1] == '/emails'), sent
print('newsletter tests passed')
assert n.main(['x', 'Subscribe']) == 1  # no key: refuses, sends nothing
assert n.main(['x', 'banana']) == 1
print('mode tests passed')
