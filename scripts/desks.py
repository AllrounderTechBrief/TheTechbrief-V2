"""The seven desks of The Tech Brief, in fixed priority order.

Builds: one page per desk, one page per desk story (data/desk_articles.json), and small
redirect pages for the old section URLs so existing links and search results keep working.
Desk stories are written by AI from one official source each; every page says so.
"""
import html, json, os, re, time
from datetime import datetime, timezone
from jinja2 import Environment, FileSystemLoader, select_autoescape

import front_page

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
OUT = os.path.join(ROOT, 'docs')
DATA = os.path.join(ROOT, 'data')
SITE = 'https://www.thetechbrief.net'

# Fixed priority order. Never sort these.
DESKS = [
    dict(key='ai', slug='ai-news', short='AI', name='AI & Emerging Intelligence', cover='ai',
         title='AI News: New Models, Research and AI Labs | The Tech Brief',
         description='Latest AI news: new AI models, research breakthroughs, AI agents and announcements from the major AI labs, in short sourced briefs.',
         intro='New AI models, research and the companies building them. Short, sourced stories written by AI from official announcements, each linked to its source.'),
    dict(key='security', slug='cybersecurity-updates', short='Security & Privacy', name='Cybersecurity & Privacy', cover='security',
         title='Cybersecurity News: Exploited Vulnerabilities and Security Updates | The Tech Brief',
         description='Cybersecurity news from official advisories: actively exploited vulnerabilities, security updates, data protection and privacy changes.',
         intro='Actively exploited vulnerabilities, security advisories and privacy changes, taken from official bulletins such as CISA and vendor notices.'),
    dict(key='tools', slug='ai-tools', short='AI Tools', name='AI Tools & Apps', cover='gaming',
         title='New AI Tools and Apps: Launches and Updates | The Tech Brief',
         description='New AI tools and app updates you can use today: AI image, video, writing and productivity apps, with what changed and who can get it.',
         intro='Real AI apps and features you can use: what launched, what changed, which platforms and plans get it. No invented features, no guessed prices.'),
    dict(key='software', slug='software-developer', short='Software', name='Software & Developer Technology', cover='enterprise',
         title='Software and Developer Tools News | The Tech Brief',
         description='Software and developer news: new developer tools, AI coding assistants, API changes, open source and platform updates.',
         intro='Developer tools, coding assistants, APIs, operating systems and software releases, from the makers\u2019 own changelogs and release notes.'),
    dict(key='hardware', slug='hardware-infrastructure', short='Hardware', name='IT, Hardware & Infrastructure', cover='gadgets',
         title='Hardware News: GPUs, CPUs, PCs and Data Centres | The Tech Brief',
         description='Computer hardware news: GPUs, CPUs, workstations, servers, storage, networking and data centre infrastructure.',
         intro='GPUs, CPUs, PCs, servers, storage and the data centres behind AI, from manufacturers\u2019 own announcements.'),
    dict(key='creative', slug='creative-media', short='Creative & Media', name='Creative, Design & Media Technology', cover='broadcast',
         title='Creative Tech News: Video Editing, Design and Broadcast Tools | The Tech Brief',
         description='Creative technology news: video editing software, design and photo tools, AI video editing and broadcast technology updates.',
         intro='Video editing, design, photography, audio and broadcast technology, and the creator tools built on them.'),
    dict(key='social', slug='social-platforms', short='Social', name='Social Platforms & Digital Technology', cover='cars',
         title='Social Media News: YouTube, Instagram and Platform Updates | The Tech Brief',
         description='Social platform news for creators: YouTube, Instagram, TikTok and LinkedIn updates, creator economy and digital publishing changes.',
         intro='Changes on YouTube, Instagram, TikTok, LinkedIn and other platforms that affect creators and the people who follow them.'),
]
BY_KEY = {d['key']: d for d in DESKS}

# Old section URLs -> closest desk. The old pages become redirect pages (no URL is lost).
REDIRECTS = {'mobile-gadgets': 'hardware-infrastructure', 'consumer-tech': 'hardware-infrastructure', 'evs-automotive': 'hardware-infrastructure',
             'gaming': 'hardware-infrastructure', 'enterprise-tech': 'software-developer', 'broadcast-tech': 'creative-media',
             'startups-business': 'ai-news'}
# Explainer articles (scripts/generate_articles.py) by their old category slug.
OLD_TO_DESK = {'ai-news': 'ai', 'cybersecurity-updates': 'security', 'enterprise-tech': 'software', 'mobile-gadgets': 'hardware',
               'consumer-tech': 'hardware', 'evs-automotive': 'hardware', 'gaming': 'hardware', 'broadcast-tech': 'creative', 'startups-business': 'ai'}

RULES = [  # checked in order; first match wins (used for automatic briefs)
    ('security', r'vulnerab|exploit|cve-|malware|ransomware|breach|phishing|cyber|encryption|cryptograph|privacy|patch|security'),
    ('social', r'youtube|instagram|tiktok|linkedin|threads|facebook|snapchat|\bx\b.*post|creator|influencer|social'),
    ('creative', r'adobe|photoshop|premiere|davinci|resolve|figma|video edit|photo edit|camera|broadcast|audio|music product|design tool'),
    ('tools', r'\bapp\b|apps\b|assistant|chatbot|image (model|generator)|video generator|plugin|extension|feature|rolls? out|available (now|today)'),
    ('software', r'developer|sdk|\bapi\b|github|open.source|programming|compiler|ide\b|linux|windows \d|macos|ios \d|android \d|release notes|changelog'),
    ('hardware', r'gpu|cpu|chip|semiconductor|processor|server|data cent|storage|ssd|laptop|\bpc\b|monitor|smartphone|phone|device|network|5g|6g|satellite'),
    ('ai', r'\bai\b|model|llm|agent|robot|machine learning|neural|openai|anthropic|deepmind|gemini|claude|gpt'),
]


def classify(text, fallback='ai'):
    t = (text or '').lower()
    for key, pat in RULES:
        if re.search(pat, t):
            return key
    return fallback


def _iso(date):
    return f'{date}T09:00:00Z' if len(date) == 10 else date


def _long(date):
    return datetime.strptime(date[:10], '%Y-%m-%d').strftime('%d %B %Y').lstrip('0')


def load_stories():
    """Desk stories plus automatic briefs, newest first, each tagged with a desk."""
    items = []
    try:
        for s in json.load(open(os.path.join(DATA, 'desk_articles.json'), encoding='utf-8'))['stories']:
            items.append(dict(s, kind='article', url=f'news/{s["slug"]}.html', ts=datetime.strptime(s['date'], '%Y-%m-%d').replace(tzinfo=timezone.utc).timestamp()))
    except Exception as ex:
        print(f'  ! desk_articles.json not read: {ex}')
    try:
        for b in json.load(open(os.path.join(DATA, 'briefs.json'), encoding='utf-8'))['stories']:
            text = f"{b.get('headline', '')} {b.get('brief', '')}"
            desk = 'security' if b.get('section') == 'security' else classify(text)
            items.append(dict(slug=b['slug'], desk=desk, kind='brief', title=b['headline'], dek=b['brief'][:240].rsplit(' ', 1)[0] + '…' if len(b['brief']) > 240 else b['brief'],
                              source={'name': b['primary']['name'], 'url': b['primary']['url']}, url=f'news/{b["slug"]}.html', ts=float(b['ts']),
                              date=time.strftime('%Y-%m-%d', time.gmtime(float(b['ts'])))))
    except Exception as ex:
        print(f'  ! briefs.json not read: {ex}')
    items.sort(key=lambda s: -s['ts'])
    return items


def _env():
    return Environment(loader=FileSystemLoader(os.path.join(ROOT, 'site')), autoescape=select_autoescape(['html']))


def _common(root):
    now = datetime.now(timezone.utc)
    return dict(desks=DESKS, root=root, year=now.year, today=now.strftime('%A %d %B %Y').replace(' 0', ' '), built=now.strftime('%H:%M UTC'))


def _art(s, wide=640):
    d = BY_KEY[s['desk']]
    return front_page.cover({'section': d['cover'], 'title': s['title'], 'word': s.get('cover_word', '')}, wide)


def _meta_desc(s):
    t = s['dek']
    return t if len(t) <= 160 else t[:157].rsplit(' ', 1)[0] + '…'


def render_articles(items, out=OUT):
    env = _env()
    tpl = env.get_template('template_article.html')
    os.makedirs(os.path.join(out, 'news'), exist_ok=True)
    n = 0
    for s in [i for i in items if i['kind'] == 'article']:
        d = BY_KEY[s['desk']]
        canon = f'{SITE}/news/{s["slug"]}.html'
        ld = [{'@context': 'https://schema.org', '@type': 'NewsArticle', 'headline': s['title'][:110], 'description': _meta_desc(s),
               'datePublished': _iso(s['date']), 'dateModified': _iso(s.get('checked', s['date'])), 'mainEntityOfPage': canon,
               'articleSection': d['name'], 'keywords': ', '.join(s['keywords']), 'isBasedOn': s['source']['url'],
               'author': {'@type': 'Organization', 'name': 'The Tech Brief'},
               'publisher': {'@type': 'Organization', 'name': 'The Streamic Publications', 'url': SITE + '/'}, 'creativeWorkStatus': 'AI-generated'},
              {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
                  {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': SITE + '/'},
                  {'@type': 'ListItem', 'position': 2, 'name': d['name'], 'item': f'{SITE}/{d["slug"]}.html'},
                  {'@type': 'ListItem', 'position': 3, 'name': s['title'], 'item': canon}]}]
        title = s['title'] if len(s['title']) <= 60 else s['title'][:57].rsplit(' ', 1)[0] + '…'
        page = dict(s, canonical=canon, meta=_meta_desc(s), iso=_iso(s['date']), date_long=_long(s['date']), art=_art(s), seo_title=f'{title} | The Tech Brief')
        related = [i for i in items if i['desk'] == s['desk'] and i['slug'] != s['slug']][:4]
        html_ = tpl.render(s=page, d=d, related=related, current=d['key'],
                           ld=json.dumps(ld, ensure_ascii=False).replace('</', '<\\/'), **_common('../'))
        open(os.path.join(out, 'news', s['slug'] + '.html'), 'w', encoding='utf-8').write(html_)
        n += 1
    return n


def render_desks(items, editorial, out=OUT):
    env = _env()
    tpl = env.get_template('template_desk.html')
    for d in DESKS:
        mine = [dict(i, art=_art(i, 640 if k == 0 else 440), iso=_iso(i['date']), when=_long(i['date'])) for k, i in enumerate([i for i in items if i['desk'] == d['key']][:12])]
        expl = [a for a in editorial if OLD_TO_DESK.get(a.get('cat_slug')) == d['key']][:6]
        ld = [{'@context': 'https://schema.org', '@type': 'CollectionPage', 'name': d['name'], 'url': f'{SITE}/{d["slug"]}.html', 'description': d['description'],
               'isPartOf': {'@type': 'WebSite', 'name': 'The Tech Brief', 'url': SITE + '/'},
               'mainEntity': {'@type': 'ItemList', 'itemListElement': [{'@type': 'ListItem', 'position': n + 1, 'url': f'{SITE}/{i["url"]}'} for n, i in enumerate(mine)]}},
              {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
                  {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': SITE + '/'},
                  {'@type': 'ListItem', 'position': 2, 'name': d['name'], 'item': f'{SITE}/{d["slug"]}.html'}]}]
        page = tpl.render(d=d, items=mine, explainers=expl, current=d['key'], ld=json.dumps(ld, ensure_ascii=False).replace('</', '<\\/'), **_common(''))
        open(os.path.join(out, d['slug'] + '.html'), 'w', encoding='utf-8').write(page)
        print(f'  ✓ {d["slug"]}.html — {len(mine)} stories, {len(expl)} explainers')


REDIRECT_PAGE = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Moved: {name} | The Tech Brief</title>
<meta name="robots" content="noindex, follow"><link rel="canonical" href="{site}/{to}.html">
<meta http-equiv="refresh" content="0; url={to}.html"><script>location.replace('{to}.html'+location.hash)</script></head>
<body><p>This section has moved to <a href="{to}.html">{name}</a>.</p></body></html>'''


def render_redirects(out=OUT):
    for old, new in REDIRECTS.items():
        name = next(d['name'] for d in DESKS if d['slug'] == new)
        open(os.path.join(out, old + '.html'), 'w', encoding='utf-8').write(REDIRECT_PAGE.format(name=html.escape(name), to=new, site=SITE))


def sitemap_urls(items):
    """(path, lastmod) for desks and desk articles."""
    today = time.strftime('%Y-%m-%d')
    urls = [(f'{d["slug"]}.html', today) for d in DESKS]
    urls += [(i['url'], i.get('checked', i['date'])) for i in items if i['kind'] == 'article']
    return urls


def build(editorial, out=OUT):
    items = load_stories()
    n = render_articles(items, out)
    render_desks(items, editorial, out)
    render_redirects(out)
    print(f'  ✓ {n} desk articles, {len(REDIRECTS)} redirect pages')
    return items
