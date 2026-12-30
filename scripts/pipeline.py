"""The Tech Brief — AI-assisted, human-approved article pipeline.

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
faq (list of 2-3 {q, a}). Total body 900-1300 words."""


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


def slugify(t):
    return re.sub(r'[^a-z0-9]+', '-', t.lower()).strip('-')[:70]


def render(d, it, words):
    tpl = open(TEMPLATE, encoding='utf-8').read()
    pre = tpl[:tpl.index('<title>')]
    mid = tpl[tpl.index('<link rel="icon"'):tpl.index('<main id="main-content">')]
    tail = tpl[tpl.index('</main>'):]
    e = html.escape
    today = datetime.now(timezone.utc)
    iso, nice = today.strftime('%Y-%m-%d'), today.strftime('%B %d, %Y')
    slug = slugify(d['title']); url = f'{SITE}/articles/{slug}.html'
    cat = it['cat']; host = re.sub(r'^www\.', '', requests.utils.urlparse(it['link']).netloc)
    ld = {'@context': 'https://schema.org', '@type': 'NewsArticle', 'headline': d['title'],
          'description': d['description'], 'datePublished': iso, 'dateModified': iso,
          'author': {'@type': 'Organization', 'name': 'The Streamic Publications', 'url': f'{SITE}/about.html'},
          'publisher': {'@type': 'Organization', 'name': 'The Tech Brief', 'url': SITE + '/'},
          'mainEntityOfPage': url, 'isBasedOn': it['link']}
    faq = d.get('faq') or []
    body = [f'<div class="info-box"><p><strong>The quick answer:</strong> {e(d["quick_answer"])}</p></div>']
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
    body.append(f'<h2>Sources</h2><ul><li><a href="{e(it["link"])}" rel="noopener" target="_blank">{e(it["title"])}</a> ({e(srcrec.get("publisher") or host)})</li></ul>')
    if attrib:
        body.append(f'<p class="source-attribution"><small>{e(attrib)} Licence: <a href="{e(srcrec.get("licence_url", ""))}" rel="noopener" target="_blank">{e(srcrec.get("licence_url", ""))}</a>. This is our own adapted summary; the original was changed.</small></p>')
    head = f'''<title>{e(d["title"])} | The Tech Brief</title>
  <meta name="description" content="{e(d["description"])}">
  <meta name="robots" content="index, follow">
  <meta name="tb-category" content="{cat}">
  <link rel="canonical" href="{url}">
  <meta property="og:type" content="article">
  <meta property="og:site_name" content="The Tech Brief">
  <meta property="og:title" content="{e(d["title"])}">
  <meta property="og:description" content="{e(d["description"])}">
  <meta property="og:url" content="{url}">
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
      <p style="font-size:13px;color:var(--ink-3);line-height:1.6;"><strong style="color:var(--ink);">How we wrote this:</strong> AI tools helped gather and organise the source material and prepare a first draft. Our editor checked the facts against the sources above, edited and approved this article. Spotted an error? <a href="../contact.html">Tell us</a> and we will correct it.</p>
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
        d = groq(SYSTEM, f"TITLE: {it['title']}\nURL: {it['link']}\nCATEGORY: {CAT_NAME[it['cat']]}\n\nSOURCE TEXT:\n{src}")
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
