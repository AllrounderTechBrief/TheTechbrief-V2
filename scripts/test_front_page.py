"""Run: python scripts/test_front_page.py  (no internet needed)"""
import http.server, io, json, os, sys, tempfile, threading, time
from email.utils import formatdate
sys.path.insert(0, os.path.dirname(__file__))
import front_page as f
from PIL import Image

buf = io.BytesIO(); Image.new('RGB', (2400, 1500), '#1b1f5e').save(buf, 'JPEG'); JPG = buf.getvalue()
now = time.time()
def item(t, l, d='A long enough description of what happened so that a summary could be written from it today.', extra='', age=1):
    return f'<item><title>{t}</title><link>{l}</link><pubDate>{formatdate(now - age * 3600)}</pubDate><description>{d}</description>{extra}</item>'
IMG = '<enclosure url="http://127.0.0.1:8199/a.jpg" type="image/jpeg" length="1"/>'
FEED = '<?xml version="1.0"?><rss version="2.0" xmlns:creativeCommons="http://backend.userland.com/creativeCommonsRssModule"><channel><title>x</title>' + ''.join([
    item('Apple launches a folding iPhone with two screens', 'https://www.engadget.com/1', extra=IMG),
    item('Apple launches folding iPhone, its first with two screens', 'https://techcrunch.com/2', age=2),
    item('Best deals on folding phones: 40% off today', 'https://www.cnet.com/3'),
    item('Man killed while charging scooter', 'https://gizmodo.com/4'),
    item('Open maps project adds cycling routes', 'https://example.org/5', extra=IMG + '<creativeCommons:license>https://creativecommons.org/licenses/by/4.0/</creativeCommons:license>'),
    item('Old story about tablets nobody needs', 'https://www.engadget.com/6', age=400),
    item('Great egret over the space centre', 'https://www.nasa.gov/7', extra=IMG),
    item('Rocket on the pad at sunset', 'https://www.nasa.gov/8', d='A rocket stands ready on the pad. Image credit: SpaceX', extra=IMG),
]) + '</channel></rss>'
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(s):
        s.send_response(200); s.end_headers(); s.wfile.write(JPG if s.path.endswith('.jpg') else FEED.encode())
    def log_message(s, *a): pass
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 8199), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
f.EXTRA = {}
import source_rights; source_rights.sources = lambda: {}; os.environ["ALLOW_SOURCE_IMAGES"] = "1"  # fixture-only
assert not f._rights_ok({"site": "x.com", "url": "https://x.com/a"}); f._rights_ok = lambda s: True  # gate tested above; mechanics below
import feed_policy; feed_policy.allowed = lambda u: True  # test feeds are local
got = f.collect({'Mobile & Gadgets': ['http://127.0.0.1:8199/feed', 'http://127.0.0.1:1/dead']})
t = [g['title'] for g in got]
assert len(got) == 5 and not any('deals' in x or 'killed' in x or 'Old story' in x for x in t), t
by = {g['url']: g for g in got}
assert 'image_src' not in by['https://www.engadget.com/1'], 'publisher photo must not be used'
assert by['https://www.nasa.gov/7']['credit'] == 'Image: NASA' and 'image_src' not in by['https://www.nasa.gov/8']
assert 'CC BY 4.0' in by['https://example.org/5']['credit']
c = f.cluster(got); top = c[0]
assert top['also'] and len(c) == 4, 'same story from two publishers is one story'
f.OUT = tempfile.mkdtemp(); s = by['https://www.nasa.gov/7']; f.save_image(s)
im = Image.open(os.path.join(f.OUT, s['image'])); assert max(im.size) <= 1400
src = 'Acme sells 5,000 robots in Dublin. Acme said on Monday that it had sold 5,000 home robots in Dublin since the spring.'
assert f.good_summary('Acme has sold 5,000 household robots to people in Dublin since spring, the company says.', src)
assert not f.good_summary('Acme has sold 9,000 household robots to people in Dublin since spring, it says.', src), 'new number'
assert not f.good_summary('Acme said on Monday that it had sold 5,000 home robots in Dublin since the spring.', src), 'copied'
assert not f.good_summary('Robots sold.', src), 'too short'
# the AI service: answers are checked, and an outage never breaks the page
class R:
    def raise_for_status(s): pass
    def json(s): return {'choices': [{'message': {'content': json.dumps({'briefs': [{'id': 0, 'text': 'Acme has sold 5,000 household robots to people in Dublin since spring, the company says.'}, {'id': 1, 'text': 'Acme has sold 7 million robots everywhere in the world this year, it says today.'}]})}}]}
f.CACHE = os.path.join(f.OUT, 'c.json'); os.environ['GROQ_API_KEY'] = 'x'; real = f.requests.post; f.requests.post = lambda *a, **k: R(); f.time.sleep = lambda n: None
f.pick_model = lambda k: 'm'
a, b = ({'url': u, 'title': 'Acme sells robots', 'text': src} for u in 'ab'); f.summarise([a, b]); assert a['summary'] and b['summary']  # b failed first and passed on the second try
calls = []; real_ask = f.ask_ai
f.ask_ai = lambda k, m, q: calls.append(q) or {}
bad = {'url': 'never', 'title': 'Acme sells robots', 'text': src}; f.summarise([bad]); assert len(calls) == 2 and not bad['summary']  # two tries, no more
bad2 = {'url': 'never', 'title': 'Acme sells robots', 'text': src}; f.summarise([bad2]); assert len(calls) == 2 and not bad2['summary']  # and not again next time
f.ask_ai = real_ask
hit = []
def down(*a, **k): hit.append(1); raise OSError('down')
f.requests.post = down; x = {'url': 'z', 'title': 'Acme', 'text': src}; f.summarise([x]); assert hit and not x.get('summary')
assert '<script' not in f.cover({'title': '<script>Evil', 'section': 'ai'}).lower()
for bad in ('Jimmy Kimmel reacts to the new bill deadline', 'Get lifetime licenses for Office for $44', 'The Russo Brothers Are Not Mad About Avengers Reviews', 'Adam Scott Is Voicing a Key Droid in Star Wars'): assert f.NOISE.search(bad), bad
for ok in ('Cyera raises $1 billion for AI security', 'Playdate is getting a $30 price cut', 'Google settles for $1B over school tracking', 'Startup raises money at $7 billion valuation'): assert not f.NOISE.search(ok), ok
print('all front page tests passed')
