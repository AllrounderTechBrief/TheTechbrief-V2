"""TL;DR newsletter: daily check email for the editor, weekly issue for subscribers (Buttondown).

python scripts/newsletter.py daily|weekly [--dry-run]
Uses headlines + links only (no publisher text or images) and our own cover art.
"""
import datetime as dt, hashlib, html, json, os, sys

sys.path.insert(0, os.path.dirname(__file__))
import front_page as fp
from feed_policy import allowed

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = 'https://thetechbrief.net'
IMG_DIR = os.path.join(ROOT, 'site', 'newsletter', 'img')
ISSUES = os.path.join(ROOT, 'site', 'newsletter')
API = 'https://api.buttondown.com/v1'
EDITOR = os.environ.get('NEWSLETTER_EDITOR', 'technodate3@gmail.com')
LABEL = {'ai': 'AI', 'gadgets': 'Gadgets', 'security': 'Security', 'space': 'Space', 'cars': 'Cars & EVs',
         'gaming': 'Gaming', 'business': 'Business', 'enterprise': 'Work tech', 'broadcast': 'Broadcast'}


def stories(days):
    d = json.load(open(fp.LAST, encoding='utf-8'))
    cut = dt.datetime.now(dt.timezone.utc).timestamp() - days * 86400
    seen, out = set(), []
    for s in d.get('lead', []) + d.get('top', []) + d.get('stream', []):
        if s.get('url') in seen or s.get('ts', 0) < cut or s.get('section') not in fp.INK:
            continue
        if s.get('ours'):
            s = {**s, 'url': 'https://www.thetechbrief.net/' + s['url']}
        elif not allowed(s.get('url', '')):
            continue
        seen.add(s['url'])
        out.append(s)
    return sorted(out, key=lambda s: -s.get('score', 0))


def cover_png(s):
    """Render our own SVG cover to PNG (email apps don't show SVG)."""
    name = hashlib.md5(s['title'].encode()).hexdigest()[:16] + '.png'
    path = os.path.join(IMG_DIR, name)
    if not os.path.exists(path):
        import cairosvg
        os.makedirs(IMG_DIR, exist_ok=True)
        svg = fp.cover(s).replace('<svg class="art"', '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="400"')
        cairosvg.svg2png(bytestring=svg.encode(), write_to=path, output_width=1200)
    return f'{SITE}/newsletter/img/{name}'


def render(items, title, intro, images=True):
    e = html.escape
    tldr = ''.join(f'<li style="margin:0 0 6px">{e(s["title"])}</li>' for s in items[:5])
    cards = []
    for s in items:
        img = f'<img src="{cover_png(s)}" width="536" alt="" style="width:100%;max-width:536px;border-radius:8px;display:block;margin:8px 0">' if images else ''
        summ = f'<p style="margin:8px 0 0">{e(s["summary"])}</p>' if s.get('summary') else ''
        cards.append(
            f'<div style="border:1px solid #222;border-radius:10px;padding:16px;margin:0 0 18px">'
            f'<div style="font-size:12px;font-weight:700;letter-spacing:.06em;text-transform:uppercase">{e(LABEL.get(s["section"], s["section"]))}</div>'
            f'<a href="{e(s["url"])}" style="font-size:20px;font-weight:800;color:#1d5cff">{e(s["title"])}</a>{img}'
            f'<p style="margin:6px 0 0;font-size:13px;color:#565b68">Source: {e(s.get("name") or s.get("site", ""))} — read the full story there.</p>{summ}</div>')
    return (f'<div style="max-width:600px;margin:0 auto;font:16px/1.5 Arial,sans-serif;color:#111318">'
            f'<div style="background:#111318;color:#fff;text-align:center;padding:18px;font-size:28px;font-weight:900">The Tech Brief</div>'
            f'<p style="text-align:center;color:#565b68;margin:8px 0 18px">{e(title)}</p>'
            f'<p><b>{e(intro)}</b></p><p style="font-weight:800;margin:16px 0 6px">TL;DR</p><ul>{tldr}</ul>'
            f'<div style="background:#111318;color:#fff;text-align:center;padding:8px;font-weight:800;margin:20px 0 14px">LATEST DEVELOPMENTS</div>'
            f'{"".join(cards)}'
            f'<p style="font-size:12px;color:#565b68"><b>AI-generated content:</b> the briefs in this email are written by AI from the linked sources and are not reviewed by a human editor. '
            f'Please check the sources before relying on them. We do not copy other publishers&#39; articles or photos. '
            f'Cover art is our own. <a href="https://thestreamic.in">The Streamic Publications</a>, Dublin - Ireland. '
            f'<a href="{SITE}/legal/privacy.html">Privacy policy</a>.</p></div>')


def _req(method, path, key, **kw):
    import requests
    r = requests.request(method, API + path, headers={'Authorization': f'Token {key}', 'X-Buttondown-Live-Dangerously': 'true'}, timeout=30, **kw)
    return r


def send(subject, body, key, editor_only):
    payload = {'subject': subject, 'body': body, 'status': 'about_to_send'}
    if editor_only:
        _req('POST', '/subscribers', key, json={'email_address': EDITOR, 'tags': ['editor']})
        payload['filters'] = {'filters': [{'field': 'subscriber.tags', 'operator': 'contains', 'value': 'editor'}],
                              'groups': [], 'predicate': 'and'}
    r = _req('POST', '/emails', key, json=payload)
    if r.status_code >= 300 and editor_only:
        # never fall back to emailing everyone: keep it as a draft instead
        payload.pop('filters'); payload['status'] = 'draft'
        r = _req('POST', '/emails', key, json=payload)
    print('Buttondown:', r.status_code, r.text[:300])
    return r.status_code < 300


def subscribe_page(key):
    """Put the Buttondown username into the subscribe form (site/ and docs/)."""
    try:
        user = _req('GET', '/newsletters', key).json()['results'][0]['username']
    except Exception as ex:
        print('Could not read Buttondown username:', ex); return 1
    for d in ('site', 'docs'):
        p = os.path.join(ROOT, d, 'subscribe.html')
        if os.path.exists(p):
            t = open(p, encoding='utf-8').read().replace('__BUTTONDOWN_USER__', user)
            open(p, 'w', encoding='utf-8').write(t)
    return 0


def main(argv):
    mode = (argv[1] if len(argv) > 1 else 'daily').strip().lower()
    if mode not in ('daily', 'weekly', 'subscribe'):
        print('Unknown mode:', mode, '(use daily, weekly or subscribe)'); return 1
    if mode == 'subscribe':
        key = os.environ.get('BUTTONDOWN_API_KEY')
        return subscribe_page(key) if key else 1
    dry = '--dry-run' in argv
    days = 1 if mode == 'daily' else 7
    items = stories(days)[:12 if mode == 'daily' else 10]
    if len(items) < 3:
        print('Too few stories; nothing sent.')
        return 0
    today = dt.date.today().isoformat()
    title = f'{"Daily check" if mode == "daily" else "Weekly brief"} — {today}'
    intro = ('Your daily check copy: everything that went on the site in the last 24 hours.' if mode == 'daily'
             else 'The week in tech, in five minutes.')
    body = render(items, title, intro, images=not dry)
    os.makedirs(ISSUES, exist_ok=True)
    out = os.path.join(ISSUES, f'{mode}-{today}.html')
    open(out, 'w', encoding='utf-8').write(f'<!doctype html><meta charset="utf-8"><meta name="robots" content="noindex"><title>{html.escape(title)}</title>{body}')
    print('Wrote', out, len(items), 'stories')
    key = os.environ.get('BUTTONDOWN_API_KEY')
    if dry or not key:
        print('Dry run or no key: not sent.')
        return 0
    return 0 if send(f'The Tech Brief — {title}', body, key, editor_only=(mode == 'daily')) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
