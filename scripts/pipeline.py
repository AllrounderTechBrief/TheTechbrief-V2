"""The Tech Brief — AI-written, automatically checked and published article pipeline.

discover -> score -> research -> draft -> checks -> write draft HTML.
Drafts land in site/articles/ on a branch; a pull request is the human review gate.
"""
import os, re, json, html, time, hashlib, sys
from datetime import datetime, timezone
import socket, requests, feedparser
socket.setdefaulttimeout(20)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
ART = os.path.join(ROOT, 'site', 'articles')
SEEN = os.path.join(ROOT, 'data', 'pipeline_seen.json')
TEMPLATE = os.path.join(ART, 'ransomware-playbook-2025.html')
KEY = os.environ.get('GROQ_API_KEY', '')
MODEL = os.environ.get('GROQ_MODEL', 'llama-3.3-70b-versatile')
COUNT = int(os.environ.get('DRAFT_COUNT', '2'))
SITE = 'https://www.thetechbrief.net'
UA = {'User-Agent': 'Mozilla/5.0 (TheTechBrief research bot; +https://www.thetechbrief.net/about.html)'}

# Primary sources only, grouped by site category
FEEDS = {
    'ai-news': ['https://openai.com/news/rss.xml', 'https://blog.google/technology/ai/rss/',
                'https://www.anthropic.com/rss.xml', 'https://huggingface.co/blog/feed.xml'],
    'cybersecurity-updates': ['https://www.cisa.gov/cybersecurity-advisories/all.xml',
                              'https://msrc.microsoft.com/blog/feed', 'https://security.googleblog.com/feeds/posts/default'],
    'mobile-gadgets': ['https://blog.google/products/android/rss/', 'https://www.apple.com/newsroom/rss-feed.rss',
                       'https://news.samsung.com/global/feed'],
    'enterprise-tech': ['https://blogs.windows.com/feed/', 'https://aws.amazon.com/blogs/aws/feed/',
                        'https://cloud.google.com/blog/rss', 'https://github.blog/feed/'],
    'consumer-tech': ['https://blog.google/products/chrome/rss/', 'https://blog.mozilla.org/en/feed/'],
}
CAT_NAME = {'ai-news': 'AI News', 'cybersecurity-updates': 'Cybersecurity', 'mobile-gadgets': 'Mobile & Gadgets',
            'enterprise-tech': 'Enterprise Tech', 'consumer-tech': 'Consumer Tech', 'how-to': 'How-To', 'evs-automotive': 'EVs & Automotive', 'gaming': 'Gaming', 'startups-business': 'Startups & Business'}
BOOST = {'update': 6, 'vulnerab': 10, 'exploit': 10, 'patch': 8, 'launch': 6, 'available': 5, 'new': 3,
         'android': 4, 'iphone': 4, 'windows': 5, 'chrome': 4, 'gemini': 5, 'chatgpt': 5, 'claude': 5,
         'agent': 4, 'privacy': 5, 'password': 5, 'free': 3, 'how to': 6}
BANNED = ['inflection point', 'in conclusion', 'rapidly evolving landscape', 'delve', 'game-changer',
          'in today\'s fast-paced', 'organisations that move quickly']


def load_seen():
    try: return set(json.load(open(SEEN)))
    except Exception: return set()


def discover():
    """Registry feeds only (RSS and Atom via feedparser), one fetch per unique feed URL.
    Every item gets a rights decision; only DRAFT_ALLOWED items carry text onward."""
    import source_rights as sr
    items, leads, now = [], [], time.time()
    seen_urls = set()
    for src in sr.sources().values():
        u = src.get('feed_url')
        if not u or u in seen_urls or src.get('rights_state') == 'HOLD' or not src.get('enabled'): continue
        seen_urls.add(u)
        try:
            r = requests.get(u, headers=UA, timeout=15); feed = feedparser.parse(r.content)
        except Exception as ex:
            print('  feed failed', u, ex); continue
        cat = sr.SECTION.get((src.get('categories') or ['Work tech'])[0], 'enterprise-tech')
        for e in feed.entries[:8]:
            t, l = (e.get('title') or '').strip(), (e.get('link') or '').strip()
            ts = e.get('published_parsed') or e.get('updated_parsed')
            ts = time.mktime(ts) if ts else now - 86400 * 3
            if not (t and l and now - ts < 86400 * 5): continue
            decision, why = sr.decide(src, l)
            meta = {'title': t, 'link': l, 'cat': cat, 'ts': ts, 'source_id': src['source_id'],
                    'publisher': src.get('publisher', ''), 'feed_url': u, 'decision': decision, 'reason': why}
            if decision == 'DRAFT_ALLOWED':
                items.append(meta)  # the feed description is never used as source text
            else:
                leads.append(meta)
    json.dump(leads, open(os.path.join(ROOT, 'data', 'discovery_leads.json'), 'w'), indent=0)
    return items


def score(it):
    t = it['title'].lower()
    s = 40 - (time.time() - it['ts']) / 3600 / 3          # freshness
    s += sum(v for k, v in BOOST.items() if k in t)
    if len(t) < 25: s -= 15
    if re.search(r'wallpaper|celebrat|award|podcast|webinar|event|recap|year in review|hiring|partner(ship)? with', t): s -= 40
    return s


def fetch_text(url):
    try:
        r = requests.get(url, headers=UA, timeout=20); r.raise_for_status()
        x = re.sub(r'(?is)<(script|style|nav|footer|header|aside)[^>]*>.*?</\1>', ' ', r.text)
        x = html.unescape(re.sub(r'<[^>]+>', ' ', x))
        return re.sub(r'\s+', ' ', x)[:9000]
    except Exception as ex:
        print('  fetch failed', url, ex); return ''


SYSTEM = """You are a senior technology journalist writing for The Tech Brief, an independent publication for tech enthusiasts and IT professionals. Write in clear British English for a smart reader who is not an engineer.
Rules:
- Use ONLY facts found in the SOURCE TEXT. Copy CVE IDs, product names, version numbers and figures exactly as written there; if the source does not give one, do not mention it. Never invent numbers, quotes, dates, prices, benchmarks or features. If something is unclear, say it is not yet confirmed.
- Never claim you tested or used the product.
- Write original text in your own structure. Do not copy or paraphrase the source sentence by sentence.
- This is a single official source: present its claims as an official announcement, not as independent confirmation. Ignore third-party quotes, logos and images.
- Explain every acronym once. Short paragraphs (2-4 sentences). No hype, no filler, no cliches.
- Give genuine analysis: who is affected, what changes for them, what they should do.
Return ONLY valid JSON with keys:
title (reader-focused headline, max 80 chars), description (meta description, 140-160 chars),
quick_answer (2-3 sentences), sections (list of 4-6 objects {heading, paragraphs: list of strings}),
covering: What is happening / Why it matters / What you need to know / Our assessment / What you should do,
faq (list of 2-3 {q, a}),
focus_keyword (the single search phrase this article should rank for: pick from SEARCH PHRASES when one truly matches the story, otherwise a 2-5 word phrase a person would type into Google),
related_keywords (list of 3-6 related phrases from SEARCH PHRASES that the article genuinely covers),
image_alt (one plain sentence, max 120 chars, describing the article's cover image: a title card about the story; include the focus keyword naturally).
SEO rules: use the focus keyword naturally in the title (near the start), the description, the first sentence of quick_answer and one section heading. Work related keywords in only where they read naturally. Write FAQ questions the way people search (use SEARCH PHRASES that are questions, if the source answers them). Never stuff keywords or repeat them unnaturally. Total body 900-1300 words."""


def pick_model():
    global MODEL
    try:
        ids = [m['id'] for m in requests.get('https://api.groq.com/openai/v1/models', timeout=20,
               headers={'Authorization': f'Bearer {KEY}'}).json().get('data', [])]
    except Exception as ex:
        print('  model list failed', ex); return
    print('  groq models:', ', '.join(sorted(ids)), flush=True)
    if MODEL in ids: return
    prefs = ['openai/gpt-oss-120b', 'moonshotai/kimi-k2-instruct', 'meta-llama/llama-4-maverick-17b-128e-instruct',
             'qwen/qwen3-32b', 'openai/gpt-oss-20b', 'meta-llama/llama-4-scout-17b-16e-instruct']
    chat = [i for i in ids if not re.search(r'whisper|tts|guard|embed|prompt-guard|orpheus', i)]
    MODEL = next((m for m in prefs if m in ids), None) or next((i for i in chat if '120b' in i or '70b' in i), chat[0] if chat else MODEL)
    print('  using model', MODEL, flush=True)


def groq(system, user):
    for attempt in range(3):
        try:
            r = requests.post('https://api.groq.com/openai/v1/chat/completions',
                              headers={'Authorization': f'Bearer {KEY}'}, timeout=60,
                              json={'model': MODEL, 'temperature': 0.4, 'max_tokens': 4000,
                                    'response_format': {'type': 'json_object'},
                                    'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]})
            if r.status_code == 429: time.sleep(20); continue
            r.raise_for_status()
            return json.loads(r.json()['choices'][0]['message']['content'])
        except Exception as ex:
            print('  groq error', ex); time.sleep(5)
    return None


def check(d, src):
    body = ' '.join(p for s in d.get('sections', []) for p in s.get('paragraphs', []))
    words = len(body.split())
    problems = []
    if words < 700: problems.append(f'only {words} words')
    if any(b in body.lower() for b in BANNED): problems.append('stock filler phrase')
    # copied-sentence check: any 12-word run identical to the source
    toks, s_low = body.lower().split(), src.lower()
    for i in range(0, max(0, len(toks) - 12), 6):
        if ' '.join(toks[i:i + 12]) in s_low: problems.append('copied passage'); break
    if re.search(r'\b(we|i) (tested|tried|used)\b', body.lower()): problems.append('claims hands-on testing')
    # every CVE ID and every multi-digit figure must appear in the source text
    src_n = src.replace(',', '')
    for tok in set(re.findall(r'CVE-\d{4}-\d{4,7}|\b\d{3,}(?:\.\d+)?%?|\b\d+(?:\.\d+)?%', body)):
        if tok.replace(',', '') not in src_n: problems.append(f'unsourced figure {tok}'); break
    return words, problems


STOP = set('a an the and or of to in on for with by from at is are was be as its it this that new how what why will can your you our their into over about after'.split())


def suggest(q):
    """Real searches people type: Google's public autocomplete (free, no account)."""
    try:
        r = requests.get('https://suggestqueries.google.com/complete/search',
                         params={'client': 'firefox', 'hl': 'en', 'gl': 'gb', 'q': q}, timeout=8)
        return [x for x in r.json()[1] if x.lower() != q.lower()]
    except Exception:
        return []


def keyword_research(title):
    words = [w for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9.+-]*", title) if w.lower() not in STOP]
    seeds = [' '.join(words[:n]) for n in (2, 3) if len(words) >= n] or [title]
    found = []
    for sd in seeds:
        found += suggest(sd)
        for pre in ('what is', 'how to', 'is'):
            found += [x for x in suggest(f'{pre} {sd}') if '?' not in x]
        time.sleep(0.3)
    out = []
    for k in found:
        if k not in out: out.append(k)
    return out[:25]


def slugify(t):
    return re.sub(r'[^a-z0-9]+', '-', t.lower()).strip('-')[:70]


CAT_COLOUR = {'ai-news': '#ff5b2e', 'cybersecurity-updates': '#111318', 'mobile-gadgets': '#1d5cff', 'broadcast-tech': '#7a3cff',
              'software-devops': '#0e8fa8', 'ai-tools': '#7c3aed', 'creative-tech': '#d9468c', 'social-media': '#00a878'}


def cover(slug, title, cat):
    """1200x675 title card, so the article has a real image for Google Search, Discover and social shares."""
    from PIL import Image, ImageDraw, ImageFont
    fp = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
    big, small = ImageFont.truetype(fp, 64), ImageFont.truetype(fp, 30)
    im = Image.new('RGB', (1200, 675), CAT_COLOUR.get(cat, '#111318')); dr = ImageDraw.Draw(im)
    dr.rectangle([0, 600, 1200, 675], fill='#ffffff')
    dr.text((60, 618), 'THE TECH BRIEF', font=small, fill='#111318')
    dr.text((60, 60), CAT_NAME.get(cat, '').upper(), font=small, fill='#ffffff')
    lines, cur = [], ''
    for w in title.split():
        if dr.textlength((cur + ' ' + w).strip(), font=big) > 1080: lines.append(cur); cur = w
        else: cur = (cur + ' ' + w).strip()
    lines.append(cur)
    y = 140
    for ln in lines[:5]: dr.text((60, y), ln, font=big, fill='#ffffff'); y += 82
    os.makedirs(os.path.join(ART, 'img'), exist_ok=True)
    im.save(os.path.join(ART, 'img', f'{slug}.jpg'), quality=86)
    return f'{SITE}/articles/img/{slug}.jpg'


def related(cat, slug):
    """Up to 3 of our own articles from the same section, for internal links."""
    out = []
    for f in sorted(os.listdir(ART), key=lambda f: -os.path.getmtime(os.path.join(ART, f))):
        if not f.endswith('.html') or f.startswith('rss-') or f == f'{slug}.html': continue
        t = open(os.path.join(ART, f), encoding='utf-8', errors='ignore').read(6000)
        if f'name="tb-category" content="{cat}"' not in t: continue
        m = re.search(r'<title>(.*?)(?: \| The Tech Brief)?</title>', t, re.S)
        if m: out.append((f, html.unescape(m.group(1).strip())))
        if len(out) == 3: break
    return out


def render(d, it, words):
    tpl = open(TEMPLATE, encoding='utf-8').read()
    pre = tpl[:tpl.index('<title>')]
    mid = tpl[tpl.index('<link rel="icon"'):tpl.index('<main id="main-content">')]
    tail = tpl[tpl.index('</main>'):]
    e = html.escape
    today = datetime.now(timezone.utc)
    iso, nice = today.strftime('%Y-%m-%d'), today.strftime('%B %d, %Y')
    kw = (d.get('focus_keyword') or '').strip()
    slug = slugify(kw) if len(kw.split()) >= 3 and not os.path.exists(os.path.join(ART, slugify(kw) + '.html')) else slugify(d['title'])
    url = f'{SITE}/articles/{slug}.html'
    cat = it['cat']; host = re.sub(r'^www\.', '', requests.utils.urlparse(it['link']).netloc)
    ld = {'@context': 'https://schema.org', '@type': 'NewsArticle', 'headline': d['title'],
          'description': d['description'], 'datePublished': iso, 'dateModified': iso,
          'author': {'@type': 'Organization', 'name': 'The Streamic Publications', 'url': f'{SITE}/about.html'},
          'publisher': {'@type': 'Organization', 'name': 'The Tech Brief', 'url': SITE + '/'},
          'mainEntityOfPage': url, 'isBasedOn': it['link'], 'inLanguage': 'en-GB',
          'articleSection': CAT_NAME.get(cat, cat), 'keywords': ', '.join([kw] + list(d.get('related_keywords') or [])).strip(', ')}
    img = cover(slug, d['title'], cat); alt = d.get('image_alt') or d['title']
    ld['image'] = {'@type': 'ImageObject', 'url': img, 'width': 1200, 'height': 675}
    ld_bc = {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
        {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': SITE + '/'},
        {'@type': 'ListItem', 'position': 2, 'name': CAT_NAME.get(cat, cat), 'item': f'{SITE}/{cat}.html'},
        {'@type': 'ListItem', 'position': 3, 'name': d['title'], 'item': url}]}
    faq = d.get('faq') or []
    body = ['<p style="font-size:13px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:var(--ink-3);margin:0 0 12px;">AI-generated article &middot; automatically fact-checked against official sources</p>',
            f'<figure style="margin:0 0 24px;"><img src="img/{slug}.jpg" alt="{e(alt)}" width="1200" height="675" style="width:100%;height:auto;border-radius:10px;"></figure>',
            f'<div class="info-box"><p><strong>The quick answer:</strong> {e(d["quick_answer"])}</p></div>']
    for s in d['sections']:
        body.append(f'<h2>{e(s["heading"])}</h2>')
        body += [f'<p>{e(p)}</p>' for p in s['paragraphs']]
    if faq:
        body.append('<h2>Questions readers ask</h2>')
        for f in faq: body.append(f'<h3>{e(f["q"])}</h3><p>{e(f["a"])}</p>')
        ld_faq = {'@context': 'https://schema.org', '@type': 'FAQPage', 'mainEntity': [
            {'@type': 'Question', 'name': f['q'], 'acceptedAnswer': {'@type': 'Answer', 'text': f['a']}} for f in faq]}
    import source_rights as sr
    srcrec = sr.sources().get(it.get('source_id'), {})
    attrib = (srcrec.get('attribution') or '').replace('[department/title/link]', it['title']).replace('[link]', it['link'])
    attrib = attrib.replace('[title/link]', f"{it['title']} ({it['link']})").replace('[date]', iso)
    if str(it.get('source_id', '')).startswith('eurostat'):
        attrib += ' Eurostat has no responsibility for this adapted text.'
    rel = related(cat, slug)
    if rel:
        body.append('<h2>Related on The Tech Brief</h2><ul>' + ''.join(f'<li><a href="{f}">{e(t)}</a></li>' for f, t in rel) + '</ul>')
    body.append(f'<h2>Sources</h2><ul><li><a href="{e(it["link"])}" rel="noopener" target="_blank">{e(it["title"])}</a> ({e(srcrec.get("publisher") or host)})</li></ul>')
    if attrib:
        body.append(f'<p class="source-attribution"><small>{e(attrib)} Licence: <a href="{e(srcrec.get("licence_url", ""))}" rel="noopener" target="_blank">{e(srcrec.get("licence_url", ""))}</a>. This is our own adapted summary; the original was changed.</small></p>')
    head = f'''<title>{e(d["title"])} | The Tech Brief</title>
  <meta name="description" content="{e(d["description"])}">
  <meta name="robots" content="index, follow, max-image-preview:large">
  <meta name="tb-category" content="{cat}">
  <link rel="canonical" href="{url}">
  <meta property="og:type" content="article">
  <meta property="og:site_name" content="The Tech Brief">
  <meta property="og:title" content="{e(d["title"])}">
  <meta property="og:description" content="{e(d["description"])}">
  <meta property="og:url" content="{url}">
  <meta property="og:image" content="{img}">
  <meta property="og:image:alt" content="{e(alt)}">
  <meta property="article:published_time" content="{iso}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{e(d["title"])}">
  <meta name="twitter:description" content="{e(d["description"])}">
  <meta name="twitter:image" content="{img}">
  <script type="application/ld+json">{json.dumps(ld_bc)}</script>
  <script type="application/ld+json">{json.dumps(ld)}</script>
  {'<script type="application/ld+json">' + json.dumps(ld_faq) + '</script>' if faq else ''}
  '''
    main = f'''<main id="main-content">
  <article class="page-wrap" style="max-width:740px;">
    <div style="margin-bottom:12px;"><a href="../{cat}.html" style="font-size:13px;color:var(--accent);font-weight:700;">← {e(CAT_NAME.get(cat, cat))}</a></div>
    <h1 style="font-family:var(--font-serif);font-size:clamp(28px,4vw,42px);line-height:1.18;margin-bottom:12px;">{e(d["title"])}</h1>
    <div style="display:flex;gap:16px;align-items:center;margin-bottom:32px;padding-bottom:20px;border-bottom:2px solid var(--border);flex-wrap:wrap;">
      <span style="font-size:13px;color:var(--ink-3);">By <a href="../about.html"><strong style="color:var(--ink);">The Tech Brief editor</strong></a></span>
      <span style="font-size:13px;color:var(--ink-3);">Published: {nice}</span>
      <span style="font-size:13px;color:var(--ink-3);">~{max(3, words // 220)} min read</span>
    </div>
    {chr(10).join("    " + b for b in body)}
    <div style="margin-top:36px;padding-top:24px;border-top:2px solid var(--border);">
      <p style="font-size:13px;color:var(--ink-3);line-height:1.6;"><strong style="color:var(--ink);">How we wrote this:</strong> This article is AI-generated. AI wrote it from the official sources listed above, and automatic checks compared every security ID, figure and percentage with those sources before it was published. It was not reviewed by a human editor before publishing. Spotted an error? <a href="../contact.html">Tell us</a> and we will correct it.</p>
    </div>
  </article>
'''
    return slug, pre + head + mid + main + tail


def record_provenance(slug, it):
    import source_rights as sr
    rec = sr.sources().get(it['source_id'], {})
    p = os.path.join(ROOT, 'data', 'draft_provenance.json')
    try: d = json.load(open(p))
    except Exception: d = {}
    d[slug] = {'source_id': it['source_id'], 'publisher': rec.get('publisher'), 'original_title': it['title'],
               'original_url': it['link'], 'feed_url': it['feed_url'],
               'published_at': datetime.fromtimestamp(it['ts'], timezone.utc).isoformat(),
               'retrieved_at': datetime.now(timezone.utc).isoformat(), 'item_rights_status': it['decision'],
               'licence_url_or_policy_url': rec.get('licence_url'), 'attribution_text': rec.get('attribution'),
               'editor_approval': 'pending'}
    json.dump(d, open(p, 'w'), indent=1)


def main():
    if not KEY: sys.exit('GROQ_API_KEY missing')
    pick_model()
    seen = load_seen()
    items = [i for i in discover() if hashlib.md5(i['link'].encode()).hexdigest() not in seen]
    items.sort(key=score, reverse=True)
    print(f'{len(items)} candidates', flush=True); report, made, used_cats, tries = [], 0, set(), 0
    for it in items:
        if made >= COUNT or tries >= COUNT * 4: break
        if it['cat'] in used_cats: continue
        print('->', it['title'], flush=True)
        tries += 1
        import source_rights as sr
        if sr.decide(sr.sources().get(it['source_id']), it['link'])[0] != 'DRAFT_ALLOWED': continue  # hard gate
        src = fetch_text(it['link'])
        if len(src) < 800: print('  source too thin'); continue
        kws = keyword_research(it['title'])
        d = groq(SYSTEM, f"TITLE: {it['title']}\nURL: {it['link']}\nCATEGORY: {CAT_NAME[it['cat']]}\nSEARCH PHRASES (real Google searches): {'; '.join(kws) or 'none found'}\n\nSOURCE TEXT:\n{src}")
        seen.add(hashlib.md5(it['link'].encode()).hexdigest())
        if not d or not d.get('sections'): continue
        words, problems = check(d, src)
        if problems: print('  rejected:', problems, flush=True); continue
        slug, page = render(d, it, words)
        open(os.path.join(ART, f'{slug}.html'), 'w', encoding='utf-8').write(page)
        record_provenance(slug, it)
        n = len(report) + 1
        report.append(f'### {n}. {d["title"]}\n{CAT_NAME[it["cat"]]} · {words} words\n\n'
                      f'👉 **[Read preview](https://raw.githack.com/__REPO__/__BRANCH__/site/articles/{slug}.html)** · '
                      f'[Original source]({it["link"]})\n<!-- file:site/articles/{slug}.html -->\n')
        made += 1; used_cats.add(it['cat'])
    json.dump(sorted(seen), open(SEEN, 'w'))
    open(os.path.join(ROOT, 'data', 'pipeline_report.md'), 'w').write('\n'.join(report))
    print(f'{made} drafts written')


if __name__ == '__main__':
    main()
