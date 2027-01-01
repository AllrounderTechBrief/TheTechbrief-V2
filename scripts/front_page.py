"""The Tech Brief front page: a daily magazine made from RSS headlines.

Rules built in (see site/legal/copyright.html):
- A story is shown as headline + source name + link. Never copied article text.
- A short summary is written in new words from the feed's own description, labelled as AI, and dropped when it fails the checks.
- Publisher photos are NOT used. A picture appears only when the source is openly licensed (NASA list below, or a
  Creative Commons / public-domain licence stated in the feed item itself). Everything else gets cover art drawn here.
- Nothing from other companies loads in the visitor's browser before consent.
Run "python scripts/front_page.py --seed data/front_seed.json" for an offline preview.
"""
import calendar, hashlib, html, io, json, os, re, sys, time
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests
import briefs
from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
OUT = os.path.join(ROOT, 'docs')
DATA = os.path.join(ROOT, 'data')
LAST, CACHE = os.path.join(DATA, 'front_last.json'), os.path.join(DATA, 'front_cache.json')
UA = {'User-Agent': 'TheTechBrief/1.0 (+https://www.thetechbrief.net/about.html)'}

SECTIONS = {  # feed category -> section on the front page
    'AI News': 'ai', 'Cybersecurity Updates': 'security', 'Mobile & Gadgets': 'gadgets', 'Consumer Tech': 'gadgets', 'Gaming': 'gaming',
    'EVs & Automotive': 'cars', 'Startups & Business': 'business', 'Enterprise Tech': 'enterprise', 'Broadcast Tech': 'broadcast'}
EXTRA = {'space': ['https://www.nasa.gov/feeds/iotd-feed/'], 'ai': ['https://blog.google/technology/ai/rss/', 'https://www.wired.com/feed/tag/ai/latest/rss', 'https://arstechnica.com/ai/feed/', 'https://www.technologyreview.com/feed/', 'https://techcrunch.com/category/artificial-intelligence/feed/'],
         'security': ['https://www.bleepingcomputer.com/feed/', 'https://krebsonsecurity.com/feed/']}
LABEL = {'ai': 'AI', 'security': 'Security', 'gadgets': 'Gadgets', 'gaming': 'Gaming', 'cars': 'Cars', 'business': 'Business',
         'enterprise': 'IT and infra', 'broadcast': 'Broadcast', 'space': 'Space', 'social': 'Social media', 'creative': 'Creative tech'}
NAMES = {'techcrunch.com': 'TechCrunch', 'wired.com': 'WIRED', 'technologyreview.com': 'MIT Technology Review', 'venturebeat.com': 'VentureBeat',
         'theverge.com': 'The Verge', 'tvbeurope.com': 'TVBEurope', 'newscaststudio.com': 'NewscastStudio', 'aws.amazon.com': 'AWS', 'zdnet.com': 'ZDNET',
         'infoworld.com': 'InfoWorld', 'theregister.com': 'The Register', 'siliconangle.com': 'SiliconANGLE', 'crn.com': 'CRN', 'csoonline.com': 'CSO',
         'darkreading.com': 'Dark Reading', 'engadget.com': 'Engadget', 'gizmodo.com': 'Gizmodo', 'androidauthority.com': 'Android Authority',
         'gsmarena.com': 'GSMArena', 'cnet.com': 'CNET', 'techradar.com': 'TechRadar', 'tomsguide.com': "Tom's Guide", 'pcmag.com': 'PCMag',
         'kotaku.com': 'Kotaku', 'eurogamer.net': 'Eurogamer', 'pcgamer.com': 'PC Gamer', 'polygon.com': 'Polygon', 'rockpapershotgun.com': 'Rock Paper Shotgun',
         'ign.com': 'IGN', 'electrek.co': 'Electrek', 'insideevs.com': 'InsideEVs', 'caranddriver.com': 'Car and Driver', 'motortrend.com': 'MotorTrend',
         'mashable.com': 'Mashable', 'fortune.com': 'Fortune', 'businessinsider.com': 'Business Insider', 'crunchbase.com': 'Crunchbase News',
         'nasa.gov': 'NASA', 'arstechnica.com': 'Ars Technica', 'bleepingcomputer.com': 'BleepingComputer', 'krebsonsecurity.com': 'Krebs on Security', 'blog.google': 'Google blog', 'nytimes.com': 'Wirecutter'}
# Publisher rules (see data/source_register.csv). BLOCKED: terms allow personal, non-commercial use only.
# HEADLINE_ONLY: feed terms forbid changing their content, so we show headline + link, no summary.
BLOCKED = {'fortune.com'}
HEADLINE_ONLY = {'techcrunch.com'}


def _takedowns():
    """data/takedowns.json: {"sites": ["example.com"], "urls": ["https://..."]} — removals asked for by rights holders."""
    try: t = json.load(open(os.path.join(DATA, 'takedowns.json'), encoding='utf-8'))
    except Exception: t = {}
    return set(t.get('sites', [])), set(t.get('urls', []))


OPEN_SOURCES = {'nasa.gov': ('Image: NASA', 'https://www.nasa.gov/nasa-brand-center/images-and-media/')}
NOT_OURS = re.compile(r'getty|shutterstock|reuters|associated press|\bAP\b|\bESA\b|courtesy|spacex|©|copyright', re.I)
SKIP = re.compile(r"\b(deals?|coupons?|promo codes?|% off|discount|on sale|gift guide|gift ideas|black friday|cyber monday|prime day|wordle|connections (hint|answer)s?|"
                  r"strands|crossword|horoscope|sponsored|how to watch|live ?stream|hints?( and answers)?|quiz|test your knowledge|lowest price|best .{0,40}(deals?|of 20\d\d)|review)\b|\$\d+ off|save \$", re.I)
SENSITIVE = re.compile(r'\b(dead|dies|died|deaths?|kill(ed|s|ing)?|murder|suicide|self-harm|rape|porn\w*|sex(ual|ually)?|nude|shooting|stabb\w+|assault|abus\w+|molest\w*)\b', re.I)
# Politics, show business, shopping and prize draws are not what readers come here for.
NOISE = re.compile(r"\b(trump|biden|epstein|senat(e|or)s?|election|republicans?|democrats?|kimmel|celebrit\w+|movies?|films?|trailer|box office|episode|season \d+|voic(es|ing)|star wars|marvel|avengers|russo|hollywood|actors?|actress|disney|netflix|anime|"
                   r"giveaway|giving away|how to enter|lifetime|ornaments?|quordle|testimony)\b|(for|under|to|at) (just )?\$\d{1,3}\b(?![.,]?\d*\s?(m|b|million|billion|k))", re.I)
GENERAL = {'mashable.com', 'gizmodo.com', 'fortune.com', 'businessinsider.com', 'polygon.com', 'cnet.com', 'zdnet.com', 'nytimes.com', 'tomsguide.com', 'techradar.com'}  # publishers that also write about other things
TECH = re.compile(r"\b(ai|a\.i\.|chatbots?|chatgpt|gpt\S*|gemini|claude|copilot|muse|apps?|software|smart\w*|i?phones?|android|ios|ipad|pixel|galaxy|laptops?|pcs?|gpus?|chips?|windows|macs?|macbook|apple|google|microsoft|"
                  r"meta|amazon|openai|anthropic|nvidia|intel|amd|samsung|sony|tesla|evs?|robots?|robotaxi|drones?|cameras?|headphones|earbuds|wi-?fi|batter(y|ies)|data|cyber\w*|hack\w*|malware|privacy|passwords?|startups?|raises|"
                  r"funding|valuation|ipo|cloud|browser|tiktok|youtube|instagram|whatsapp|reddit|video ?games?|xbox|playstation|nintendo|steam|console|satellites?|space\w*|tech\w*|digital|online|internet|algorithm|quantum|vr|ar)\b", re.I)
STOP = set('a an the and or of to in on for with from by at as is are was were be its it this that how why what when who your you our new now just after before over into more than can will has have not no up out about first all get gets'.split())


# ---------- collecting ----------
def _site(url):
    h = urlparse(url).netloc.lower().removeprefix('www.')
    return next((k for k in NAMES if h == k or h.endswith('.' + k)), h)


def _text(s):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', s or ''))).strip()


def open_licence(e):
    """(label, url) when the feed item itself states a licence that allows reuse on a site like this one, else None."""
    found = [e.get(k) or '' for k in ('license', 'rights', 'media_license', 'creativecommons_license', 'cc_license')]
    found = [f.get('href', '') if isinstance(f, dict) else str(f) for f in found] + [l.get('href', '') for l in e.get('links', []) if l.get('rel') == 'license']
    for f in found:
        m = re.search(r'creativecommons\.org/(?:licenses/(by|by-sa)/([\d.]+)|publicdomain/(zero|mark))', f)
        if m:
            return (f"CC {m[1].upper()} {m[2]}" if m[1] else 'Public domain'), m[0] if m[0].startswith('http') else 'https://' + m[0]
    return None


def _image_url(e):
    if os.environ.get('ALLOW_SOURCE_IMAGES') != '1':  # publisher images, logos and thumbnails are off by default
        return None
    for k in ('media_content', 'media_thumbnail', 'enclosures'):
        for m in e.get(k, []) or []:
            u = m.get('url') or m.get('href') or ''
            if re.search(r'\.(jpe?g|png|webp)(\?|$)', u, re.I):
                return u
    return None


def collect(feeds):
    import feedparser
    items, now = [], time.time()
    jobs = [(SECTIONS[c], u) for c, us in feeds.items() if c in SECTIONS for u in us] + [(s, u) for s, us in EXTRA.items() for u in us]
    import source_rights as sr  # registry feeds: one job per unique feed URL, discovery only unless cleared
    REG = {'AI': 'ai', 'Gadgets': 'gadgets', 'Security': 'security', 'Cars': 'cars', 'Gaming': 'gaming',
           'Business': 'business', 'Work tech': 'enterprise', 'How-to': 'enterprise', 'Social': 'social', 'Creative': 'creative'}
    have = {u for _, u in jobs}
    for x in sr.sources().values():
        if x.get('rights_state') == 'HOLD' or not x.get('enabled') or x.get('feed_url') in have: continue
        if x.get('categories'):
            jobs.append((REG[x['categories'][0]] if x['categories'][0] in REG else 'enterprise', x['feed_url'])); have.add(x['feed_url'])
    bsites, burls = _takedowns()
    bsites |= BLOCKED
    from feed_policy import allowed
    reg_hosts = sr.registry_hosts()
    first = {_site(x['feed_url']) for x in sr.sources().values() if x.get('rights_status') == 'DISCOVERY_ONLY_FIRST_PARTY_NEWSROOM' and x.get('feed_url')}
    jobs = [(sec, u) for sec, u in jobs if _site(u) not in bsites and allowed(u)]
    for sec, url in jobs:
        try:
            r = requests.get(url, headers=UA, timeout=20)
            entries = feedparser.parse(r.content).entries[:15]
        except Exception as ex:
            print(f'    feed skipped {url}: {ex}')
            continue
        n0 = len(items)
        for e in entries:
            title, link = _text(e.get('title')), (e.get('link') or '').strip()
            t = e.get('published_parsed') or e.get('updated_parsed')
            ts = calendar.timegm(t) if t else 0
            desc = _text(e.get('summary') or e.get('description'))[:700]
            if not title or not link.startswith('http') or not ts or ts > now + 3600: continue
            if link in burls or _site(link) in bsites: continue
            if now - ts > (10 if sec in ('space', 'broadcast', 'ai') else 7 if _site(url) in first else 4) * 86400: continue
            if SKIP.search(title) or SENSITIVE.search(title + ' ' + desc[:200]): continue
            if NOISE.search(title) or title.startswith('The Download') or re.search(r'sponsored|in (association|partnership) with|produced by insights', desc or '', re.I) or (_site(link) in GENERAL and not TECH.search(title)): continue
            where = 'gadgets' if _site(link) == 'mashable.com' else sec
            it = {'title': title, 'url': link, 'ts': ts, 'section': where, 'site': _site(link), 'text': desc}
            lic, img = open_licence(e), _image_url(e)
            if img and it['site'] in OPEN_SOURCES and not NOT_OURS.search(desc):
                it['image_src'], it['credit'], it['credit_url'] = img, *OPEN_SOURCES[it['site']]
            elif img and lic:
                who = _text(e.get('author')) or NAMES.get(it['site'], it['site'])
                it['image_src'], it['credit'], it['credit_url'] = img, f'Image: {who}, {lic[0]}', lic[1]
            if sec != 'space' and _site(link) not in first and _site(url) not in first and any(_site(link) == h or _site(link).endswith('.' + h) for h in reg_hosts) and not briefs.is_tech(title, desc): continue  # government/registry feeds: strict tech-only filter
            if sec == 'ai' and it['site'] == 'technologyreview.com' and not re.search(r'\bAI\b|chatbot|LLM|model', title): continue
            items.append(it)
        print(f'    {len(items) - n0:>2} of {len(entries):>2} from {url}')
    return items


# ---------- ranking ----------
def _words(t):
    return {w for w in re.findall(r"[a-z0-9][a-z0-9'.+-]*", t.lower()) if w not in STOP and len(w) > 2}


def cluster(items):
    """Puts the same story from several publishers together. More publishers = bigger story."""
    items = sorted(items, key=lambda i: i['ts'])
    out, seen = [], set()
    for it in items:
        if it['url'] in seen: continue
        seen.add(it['url'])
        w = _words(it['title'])
        for c in out:
            same = w & c['_w']
            if len(same) >= 3 and len(same) / max(1, min(len(w), len(c['_w']))) >= .5:
                if it['site'] != c['site'] and all(it['site'] != a['site'] for a in c['also']):
                    c['also'].append({'site': it['site'], 'name': NAMES.get(it['site'], it['site']), 'url': it['url']})
                break
        else:
            out.append({**it, 'also': [], '_w': w})
    now = max([i['ts'] for i in items] or [0])
    for c in out:
        age = (now - c['ts']) / 3600
        c['score'] = 4 * len(c['also']) + max(0, 4 - age / 9) + (1 if c['section'] in ('ai', 'gadgets', 'security') else 0)
        c['score'] += 2 if c['site'] in ('techcrunch.com', 'crunchbase.com', 'wired.com', 'theverge.com', 'technologyreview.com') else -2 if c['site'] == 'blog.google' else 0
        c['name'] = NAMES.get(c['site'], c['site'])
        del c['_w']
    return sorted(out, key=lambda c: -c['score'])


def pick(stories, sections, n, used, per_site=2):
    got, sites = [], {}
    for s in stories:
        if len(got) == n: break
        if s['url'] in used or (sections and s['section'] not in sections) or sites.get(s['site'], 0) >= per_site: continue
        got.append(s); used.add(s['url']); sites[s['site']] = sites.get(s['site'], 0) + 1
    return got


# ---------- summaries ----------
PROMPT = ("You write one-line news briefs for a technology magazine read by ordinary people. For every item you get a headline and the publisher's own short description. "
          "Write ONE plain sentence of 12 to 28 words, entirely in your own words, using only facts stated in that item. No opinion, no advice, no guesses, no quotation marks. "
          "If something is an allegation or a rumour, say so. Never repeat more than five words in a row from the item. If the description is thin, simply say the headline in other words. "
          'Answer as JSON: {"briefs": [{"id": <id>, "text": "..."}]}')


def good_summary(text, source):
    """Keeps a summary only if it is short, not copied (no 7 words in a row) and adds no number that the source does not have."""
    text = _text(text).strip('"“” ')
    w, src = text.lower().split(), ' ' + ' '.join(re.findall(r"[\w'.-]+", source.lower())) + ' '
    if not 8 <= len(w) <= 36: return None
    clean = re.findall(r"[\w'.-]+", text.lower())
    if any(' ' + ' '.join(clean[i:i + 7]) + ' ' in src for i in range(len(clean) - 6)): return None
    nums = lambda s: {n.rstrip('.,').replace(',', '') for n in re.findall(r'\d[\d,.]*', s)}
    return text if nums(text) <= nums(source) else None


def pick_model(key):
    """The AI company retires model names every few months, so the list is asked for, not assumed."""
    want = [os.environ.get('GROQ_MODEL', ''), 'openai/gpt-oss-120b', 'openai/gpt-oss-20b']
    try:
        have = [m['id'] for m in requests.get('https://api.groq.com/openai/v1/models', headers={'Authorization': f'Bearer {key}'}, timeout=30).json()['data'] if m.get('active', True)]
    except Exception: return want[1]
    found = [w for w in want if w in have] or [m for m in have if re.search(r'gpt-oss|qwen|llama-\d', m) and not re.search(r'guard|safeguard|whisper|tts', m)]
    print(f'    summaries by {found[0] if found else "nothing suitable"}')
    return found[0] if found else want[1]


def ask_ai(key, model, ask):
    body = {'model': model, 'temperature': .2, 'max_completion_tokens': 3000, 'messages': [{'role': 'system', 'content': PROMPT}, {'role': 'user', 'content': ask}]}
    if 'gpt-oss' in model: body['reasoning_effort'] = 'low'
    for attempt in range(3):
        r = requests.post('https://api.groq.com/openai/v1/chat/completions', timeout=90, headers={'Authorization': f'Bearer {key}'}, json=body)
        if getattr(r, 'status_code', 200) == 429: time.sleep(min(60, float(r.headers.get('retry-after', 30)) + 1)); continue
        break
    r.raise_for_status()
    t = r.json()['choices'][0]['message']['content']
    return {int(b['id']): str(b.get('text') or '') for b in json.loads(t[t.index('{'):t.rindex('}') + 1])['briefs']}


def _rights_ok(s):
    """Feed text goes to the AI only when the rights gate says DRAFT_ALLOWED for this item."""
    import source_rights as sr
    src = next((x for x in sr.sources().values() if _site(x.get('feed_url', '')) == s.get('site')), None)
    return sr.decide(src, s.get('url', ''))[0] == 'DRAFT_ALLOWED'


def summarise(stories):
    key = os.environ.get('GROQ_API_KEY', '')
    cache = json.load(open(CACHE, encoding='utf-8')) if os.path.exists(CACHE) else {}
    todo = []
    for s in stories:
        if s.get('summary'): continue
        if s.get('site') in HEADLINE_ONLY or not _rights_ok(s): s['summary'] = None; continue
        hit = cache.get(s['url'])
        if hit and (hit['t'] or hit.get('n', 1) > 1): s['summary'] = hit['t'] or None
        elif len(s.get('text', '')) > 60: todo.append(s)
    model = pick_model(key) if key and todo else ''
    again = set()
    while key and todo:
        part, todo = todo[:8], todo[8:]
        ask = '\n'.join(json.dumps({'id': n, 'headline': s['title'], 'description': s['text']}, ensure_ascii=False) for n, s in enumerate(part))
        try: got = ask_ai(key, model, ask)
        except Exception as ex:
            print(f'    summaries skipped: {ex}')
            break
        for n, s in enumerate(part):
            s['summary'] = good_summary(got.get(n, ''), s['title'] + ' ' + s['text'])
            cache[s['url']] = {'t': s['summary'] or '', 'ts': int(time.time()), 'n': 2}
            if not s['summary'] and s['url'] not in again:  # one more try, then it stays a plain headline
                again.add(s['url']); todo.append(s)
        time.sleep(20)  # stays inside the free plan's limit per minute
    keep = {k: v for k, v in cache.items() if time.time() - v['ts'] < 14 * 86400}
    json.dump(keep, open(CACHE, 'w', encoding='utf-8'), ensure_ascii=False)


# ---------- pictures ----------
def save_image(s):
    """Openly licensed pictures are copied to our own server, so the visitor's browser contacts nobody else."""
    if not s.get('image_src') or s.get('image'): return
    try:
        from PIL import Image
        r = requests.get(s['image_src'], headers=UA, timeout=40)
        r.raise_for_status()
        im = Image.open(io.BytesIO(r.content)).convert('RGB')
        im.thumbnail((1400, 1400))
        name = hashlib.md5(s['image_src'].encode()).hexdigest()[:14] + '.jpg'
        os.makedirs(os.path.join(OUT, 'assets', 'front'), exist_ok=True)
        im.save(os.path.join(OUT, 'assets', 'front', name), quality=80, optimize=True)
        s['image'] = 'assets/front/' + name
    except Exception as ex:
        print(f'    picture skipped: {ex}')


INK = {'ai': ('#ff5b2e', '#ffd23f', '#17110f'), 'gadgets': ('#1d5cff', '#9fd0ff', '#06163f'), 'security': ('#15171d', '#ffe14a', '#4a4f5e'),
       'cars': ('#00a878', '#d9ff5b', '#00382b'), 'gaming': ('#ff4fa0', '#ffd1e5', '#45042a'), 'business': ('#ffb703', '#fff1c2', '#3a2600'),
       'space': ('#1b1f5e', '#ffd9a0', '#6c7bff'), 'enterprise': ('#0e8fa8', '#c9f4ff', '#05303a'), 'broadcast': ('#7a3cff', '#e2d4ff', '#210a52')}
KNOWN = ['OpenAI', 'ChatGPT', 'Claude', 'Anthropic', 'Gemini', 'Google', 'Apple', 'iPhone', 'iPad', 'Vision Pro', 'Meta', 'Microsoft', 'Windows', 'Copilot', 'Nvidia', 'AMD', 'Intel',
         'Samsung', 'Galaxy', 'Pixel', 'Android', 'Tesla', 'BMW', 'Kia', 'Hyundai', 'GM', 'Ford', 'Rivian', 'BYD', 'Toyota', 'Waymo', 'Xbox', 'PlayStation', 'PS5', 'Nintendo', 'Switch', 'Steam',
         'Halo', 'Amazon', 'Alexa', 'Netflix', 'YouTube', 'TikTok', 'WhatsApp', 'Instagram', 'SpaceX', 'NASA', 'Sony', 'LG', 'NIST', 'DeepSeek', 'Mistral', 'Perplexity', 'Siri']
NOTWORD = STOP | set('Everything Why How What You Your The This These Here After Before Former First Best Top Inside Report US UK EU Operation'.lower().split())


def cover_word(t):
    for k in KNOWN:
        if re.search(rf'(?<![\w]){re.escape(k)}(?![\w])', t): return k
    caps = [w for w in re.findall(r"[A-Z][\w-]{2,11}", t) if w.lower() not in NOTWORD]
    return caps[0] if caps else ''


def cover(s, wide=640):
    """Our own cover art: one flat colour per subject, a pattern chosen by the headline, and the name the story is about."""
    bg, a, b = INK[s['section']]
    h = int(hashlib.md5(s['title'].encode()).hexdigest(), 16)
    r = lambda n, k: (h >> (k * 7)) % n
    kind, p = r(6, 1), []
    if kind == 0:
        cx, cy = (640, 0) if r(2, 2) else (0, 400)
        p = [f'<circle cx="{cx}" cy="{cy}" r="{430 - i * 62}" fill="{(a, bg, b)[i % 3]}"/>' for i in range(7)]
    elif kind == 1:
        p = [f'<path d="M{-200 + i * 110} 400 L{60 + i * 110} 0 h46 L{-154 + i * 110} 400z" fill="{a if (i + r(3, 3)) % 3 else b}"/>' for i in range(8)]
    elif kind == 2:
        p = [f'<circle cx="{40 + x * 62}" cy="{36 + y * 62}" r="{4 + ((x * 3 + y * 5 + r(9, 3)) % 7) * 3.6:.0f}" fill="{a if (x + y) % 4 else b}"/>' for x in range(10) for y in range(6)]
    elif kind == 3:
        p = [f'<rect x="{30 + i * 78}" y="{330 - ((i * 47 + r(90, 4)) % 270)}" width="52" height="420" rx="26" fill="{(a, b)[i % 2]}"/>' for i in range(8)]
    elif kind == 4:
        p = [f'<path d="M-20 {70 + i * 62} q80 {-74 if i % 2 else 74} 160 0 t160 0 t160 0 t160 0 t160 0" fill="none" stroke="{(a, b)[i % 2]}" stroke-width="26"/>' for i in range(6)]
    else:
        for x in range(5):
            for y in range(4):
                q = (x * 7 + y * 3 + r(11, 5)) % 4
                X, Y = x * 128, y * 128 - 40
                sx, sy = [(X, Y), (X + 128, Y), (X + 128, Y + 128), (X, Y + 128)][q]
                e1, e2 = [((X + 128, Y), (X, Y + 128)), ((X + 128, Y + 128), (X, Y)), ((X, Y + 128), (X + 128, Y)), ((X, Y), (X + 128, Y + 128))][q]
                p.append(f'<path d="M{sx} {sy} L{e1[0]} {e1[1]} A128 128 0 0 1 {e2[0]} {e2[1]}z" fill="{(a, b, a)[(x + y) % 3]}"/>')
    w = s.get('word') or cover_word(s['title'])
    size = min(190, int(wide * (1.56 if wide > 500 else 1.42) / max(5, len(w)))) if w else 0
    light = s['section'] in ('business',)
    plate = f'<rect y="{400 - size * 1.02:.0f}" width="640" height="{size * 1.1:.0f}" fill="{bg}"/><text x="26" y="{400 - size * .23:.0f}" font-size="{size}" fill="{b if light else "#fff"}">{html.escape(w)}</text>' if w else ''
    return f'<svg class="art" viewBox="0 0 {wide} 400" preserveAspectRatio="xMidYMax slice" aria-hidden="true"><rect width="640" height="400" fill="{bg}"/>{"".join(p)}{plate}</svg>'


# ---------- pages ----------
def build_data(feeds=None, seed=None):
    ours = []
    if not seed:  # original AI-written stories from primary sources (see scripts/briefs.py)
        try:
            all_ours = briefs.run()
            briefs.render_pages(all_ours)
            ours = sorted(briefs.as_cards(all_ours), key=lambda s: -s['score'])
        except Exception as ex:
            print(f'  briefs skipped: {ex}')
    items = json.load(open(seed, encoding='utf-8')) if seed else collect(feeds)
    print(f'  front page: {len(items)} usable headlines, {len(ours)} original briefs')
    if len(items) + len(ours) < 8 and os.path.exists(LAST):
        print('  too few, keeping the last good set (approved publishers only)')
        from feed_policy import allowed
        d = json.load(open(LAST, encoding='utf-8'))
        ok = lambda l: [x for x in l if x.get('ours') or (allowed(x.get('url', '')) and (x.get('section') == 'space' or briefs.is_tech(x.get('title', ''))))]
        return {k: ({kk: ok(vv) for kk, vv in v.items()} if isinstance(v, dict) else ok(v)) for k, v in d.items()}
    now = time.time()
    def rank(s):  # fresher first: our own briefs get a head start, but it fades with age
        age = max(0, (now - s['ts']) / 3600)
        base = min(s.get('score', 0) - 100, 8) if s.get('ours') else s.get('score', 0)
        return base - age / 2
    stories = sorted(ours + cluster(items), key=lambda s: -rank(s))
    used, d = set(), {}
    fresh = [x for x in stories if now - x['ts'] < 18 * 3600 and x['section'] != 'space']
    HERO = {'ai', 'security', 'enterprise', 'social', 'creative'}  # top of the page: AI, security, IT and infra, social media, creative tech only
    LEADF = os.path.join(DATA, 'front_lead.json')  # each story may be the lead for 12 hours in total, never again after that
    seen = json.load(open(LEADF, encoding='utf-8')) if os.path.exists(LEADF) else {}
    seen = {u: t for u, t in seen.items() if isinstance(t, (int, float)) and now - t < 7 * 86400}
    tired = {u for u, t in seen.items() if now - t > 12 * 3600}
    d['lead'] = pick([x for x in fresh if x['section'] in HERO and x['url'] not in tired] or [x for x in stories if x['url'] not in tired] or stories, HERO, 1, used)
    if d['lead']: seen.setdefault(d['lead'][0]['url'], now)
    json.dump(seen, open(LEADF, 'w', encoding='utf-8'))
    d['top'] = pick(stories, HERO, 3, used, 1)
    d['ai'] = pick(stories, {'ai'}, 8, used, 3)
    d['gadgets'] = pick(stories, {'gadgets'}, 8, used, 2)
    d['security'] = pick(stories, {'security'}, 5, used, 2)
    d['space'] = pick(stories, {'space'}, 2, used, 2)
    for k in ('cars', 'gaming', 'business'): d[k] = pick(stories, {k}, 4, used, 2)
    d['enterprise'] = pick(stories, {'enterprise', 'broadcast'}, 4, used, 2)
    up = {s['url'] for s in d['lead'] + d['top']}
    d['stream'] = sorted([s for s in stories if s['url'] not in up], key=lambda s: -s['ts'])[:7]
    d['by_section'] = {k: sorted([s for s in stories if s['section'] == k], key=lambda s: -s['ts'])[:14] for k in LABEL}
    shown = [s for k, v in d.items() if k not in ('by_section', 'stream') for s in v]
    summarise(shown)
    if not seed:
        for s in d['space'] + shown: save_image(s)
    os.makedirs(DATA, exist_ok=True)
    for v in d.values():  # the publishers' own text is never stored
        for s in (x for l in (v.values() if isinstance(v, dict) else [v]) for x in l): s.pop('text', None)
    json.dump(d, open(LAST, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    return d


def ago(ts):
    m = (time.time() - ts) / 60
    return f'{max(1, int(m))} min ago' if m < 60 else f'{int(m // 60)} h ago' if m < 1440 else 'Yesterday' if m < 2880 else datetime.fromtimestamp(ts, timezone.utc).strftime('%d %b').lstrip('0')


def render_home(d, editorial, desk_items=()):
    env = Environment(loader=FileSystemLoader(os.path.join(ROOT, 'site')), autoescape=select_autoescape(['html']))
    now = datetime.now(timezone.utc)
    day = now.toordinal()
    tips, apps = (json.load(open(os.path.join(DATA, f), encoding='utf-8')) for f in ('tips.json', 'apps.json'))
    apps = [a for a in apps if not a.get('hidden')]
    videos = json.load(open(os.path.join(DATA, 'videos.json'), encoding='utf-8')) if os.path.exists(os.path.join(DATA, 'videos.json')) else []
    turn = lambda l: l[day % len(l):] + l[:day % len(l)]
    page = env.get_template('template_front.html').render(
        desks=__import__('desks').DESKS, desk_items=desk_items, desk_art=lambda i, w=440: __import__('desks')._art(i, w), root='', current='',
        d=d, tips=turn(tips)[:3], apps=turn(apps), videos=videos, label=LABEL, cover=cover, ago=ago, editorial=editorial[:6], iso=lambda t: datetime.fromtimestamp(t, timezone.utc).strftime('%Y-%m-%dT%H:%MZ'),
        today=now.strftime('%A %d %B %Y').replace(' 0', ' '), built=now.strftime('%H:%M UTC'), year=now.year,
        count=len({s['site'] for v in d['by_section'].values() for s in v}))
    open(os.path.join(OUT, 'index.html'), 'w', encoding='utf-8').write(page)
    print('  ✓ index.html (magazine front page)')


def headlines_html(d, section_keys):
    """A plain list of linked headlines for a category page."""
    rows = sorted([s for k in section_keys for s in d['by_section'].get(k, [])], key=lambda s: -s['ts'])[:18]
    return [{'title': s['title'], 'url': s['url'], 'name': s['name'], 'when': ago(s['ts'])} for s in rows]


def own_copy(url, folder):
    """Stock photos (Unsplash, Pexels: free licence) are served from our own site, so the visitor's browser contacts nobody else."""
    name = 'assets/ext/' + hashlib.md5(url.encode()).hexdigest()[:14] + '.jpg'
    path = os.path.join(folder, name)
    if not os.path.exists(path):
        try:
            r = requests.get(html.unescape(url), headers=UA, timeout=30)
            r.raise_for_status()
            from PIL import Image
            im = Image.open(io.BytesIO(r.content)).convert('RGB'); im.thumbnail((1200, 1200))
            os.makedirs(os.path.dirname(path), exist_ok=True); im.save(path, quality=80, optimize=True)
        except Exception as ex:
            print(f'    stock photo skipped: {ex}'[:120])
            return '/assets/fallback.jpg'
    return '/' + name


def privacy_pass(folder):
    """Every page: no Google tag and no Google Fonts before consent, one consent box, fonts from our own server."""
    n = 0
    for base, _, files in os.walk(folder):
        for f in files:
            if not f.endswith(('.html', '.js', '.css')): continue
            p = os.path.join(base, f)
            s = t = open(p, encoding='utf-8').read()
            t = re.sub(r'https://images\.(?:unsplash|pexels)\.com/[^"\'\s)<>]+', lambda m: own_copy(m[0], folder), t)
            t = re.sub(r'@import\s+url\([^)]*fonts\.googleapis[^)]*\)\s*;?', '', t)
            if not f.endswith('.html'):
                if t != s: open(p, 'w', encoding='utf-8').write(t); n += 1
                continue
            t = t.replace('https://www.thetechbrief.net//assets', 'https://www.thetechbrief.net/assets')
            t = re.sub(r'<!-- Google (?:Consent|tag)[^>]*-->\s*', '', t)
            t = re.sub(r'<script[^>]*googletagmanager[^>]*></script>\s*', '', t)
            t = re.sub(r"<script>(?:(?!</script>).)*?gtag\('(?:js|config)'(?:(?!</script>).)*?</script>\s*", '', t, flags=re.S)
            t = re.sub(r"<script>\s*window\.dataLayer(?:(?!</script>).)*?</script>\s*", '', t, flags=re.S)
            t = re.sub(r'<link[^>]*fonts\.(?:googleapis|gstatic)\.com[^>]*>\s*', '', t)
            t = re.sub(r'<div class="cookie-banner".*?</div>\s*</div>\s*', '', t, flags=re.S)
            t = re.sub(r'(?://[^\n]*[Cc]ookie[^\n]*\n)?\(function\s*\(\)\s*\{(?:(?!\}\)\(\);).)*?cookieBanner(?:(?!\}\)\(\);).)*?\}\)\(\);', '', t, flags=re.S)
            t = re.sub(r'<script[^>]*cookie-consent\.js[^>]*></script>\s*', '', t)
            t = re.sub(r'<!--[^>]*(?:AdSense|adsbygoogle|AD SLOT)(?:(?!-->).)*-->\s*', '', t, flags=re.S | re.I)
            if 'consent.js' not in t:
                t = t.replace('</head>', '  <link rel="stylesheet" href="/assets/fonts/fonts.css">\n  <script src="/assets/consent.js" defer></script>\n</head>', 1)
            if 'count.js' not in t and f != 'stats.html':
                t = t.replace('</head>', '  <script src="/assets/count.js" defer></script>\n</head>', 1)
            if t != s:
                open(p, 'w', encoding='utf-8').write(t); n += 1
    print(f'  ✓ privacy pass: {n} pages')


if __name__ == '__main__':
    seed = sys.argv[sys.argv.index('--seed') + 1] if '--seed' in sys.argv else None
    sys.path.insert(0, os.path.dirname(__file__))
    feeds = json.load(open(os.path.join(DATA, 'feeds.json'), encoding='utf-8'))
    render_home(build_data(feeds, seed), [])
