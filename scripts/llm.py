"""Free-first AI chain for the newsroom.

Tries each configured provider in order and moves to the next when one is out of
quota, down, misconfigured or returns unusable output. Only public, licence-cleared
source text may be sent; e-mail addresses are scrubbed before any call.
Usage: python scripts/llm.py check   (tests every configured key with a tiny prompt)
"""
import datetime
import json
import os
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
USAGE = ROOT / 'data' / 'newsroom' / 'llm_usage.json'
EMAIL = re.compile(r'[\w.+-]+@[\w-]+(\.[\w-]+)+')
DEFAULT_ORDER = 'groq,cloudflare,gemini,openrouter'


def providers(env=None):
    env = os.environ if env is None else env
    p = {}
    if env.get('GROQ_API_KEY'):
        p['groq'] = dict(url='https://api.groq.com/openai/v1/chat/completions', key=env['GROQ_API_KEY'],
                         model=env.get('GROQ_MODEL_RESEARCH', 'openai/gpt-oss-120b'),
                         daily=int(env.get('GROQ_DAILY_MAX', 900)))
    if env.get('CF_ACCOUNT_ID') and env.get('CF_AI_TOKEN'):
        p['cloudflare'] = dict(url=f"https://api.cloudflare.com/client/v4/accounts/{env['CF_ACCOUNT_ID']}/ai/v1/chat/completions",
                               key=env['CF_AI_TOKEN'], model=env.get('CF_AI_MODEL', '@cf/openai/gpt-oss-120b'),
                               daily=int(env.get('CF_AI_DAILY_MAX', 40)))
    if env.get('GEMINI_API_KEY'):
        p['gemini'] = dict(url='https://generativelanguage.googleapis.com/v1beta/openai/chat/completions',
                           key=env['GEMINI_API_KEY'], model=env.get('GEMINI_MODEL', 'gemini-3.5-flash-lite'),
                           daily=int(env.get('GEMINI_DAILY_MAX', 400)))
    if env.get('OPENROUTER_API_KEY'):
        p['openrouter'] = dict(url='https://openrouter.ai/api/v1/chat/completions', key=env['OPENROUTER_API_KEY'],
                               model=env.get('OPENROUTER_MODEL', 'openrouter/free'),
                               daily=int(env.get('OPENROUTER_DAILY_MAX', 45)),
                               extra={'HTTP-Referer': 'https://thetechbrief.net', 'X-Title': 'The Tech Brief'})
    # Only Workers AI's own models are free; other models there are billed.
    if 'cloudflare' in p and not p['cloudflare']['model'].startswith('@cf/'):
        del p['cloudflare']
    order = [x.strip() for x in env.get('LLM_ORDER', DEFAULT_ORDER).split(',')]
    return [dict(name=n, **p[n]) for n in order if n in p]


def _http(url, headers, body, timeout):
    import requests  # urllib's default User-Agent is refused (HTTP 403) by some AI hosts
    try:
        r = requests.post(url, data=body, headers={'User-Agent': 'TheTechBrief/1.0 (+https://www.thetechbrief.net)', **headers}, timeout=timeout)
        return r.status_code, r.text if r.status_code == 200 else r.text[:300]
    except Exception as e:
        return 0, str(e)[:300]


def _load_usage(today):
    try:
        u = json.loads(USAGE.read_text())
        if u.get('date') == today:
            return u
    except Exception:
        pass
    return {'date': today, 'counts': {}}


def _save_usage(u):
    try:
        USAGE.parent.mkdir(parents=True, exist_ok=True)
        USAGE.write_text(json.dumps(u, indent=1))
    except Exception:
        pass


class Chain:
    def __init__(self, env=None, transport=None, timeout=90):
        self.list = providers(env)
        self.transport = transport or _http
        self.timeout = timeout
        self.wait_429 = True
        import time as _t
        self.sleep = _t.sleep
        self.down = set()
        self.today = datetime.datetime.utcnow().strftime('%Y-%m-%d')

    def chat(self, messages, json_mode=False, max_tokens=1500, temperature=0.4):
        msgs = [{'role': m['role'], 'content': EMAIL.sub('[email removed]', m['content'])} for m in messages]
        usage = _load_usage(self.today)
        tried = []
        for p in self.list:
            n = p['name']
            if n in self.down:
                continue
            if usage['counts'].get(n, 0) >= p['daily']:
                tried.append(f'{n}: daily cap reached')
                continue
            body = {'model': p['model'], 'messages': msgs, 'max_tokens': max_tokens, 'temperature': temperature}
            if json_mode:
                body['response_format'] = {'type': 'json_object'}
            if n == 'groq' and 'gpt-oss' in p['model']:
                body['reasoning_effort'] = 'low'  # keeps the model's hidden thinking short so the answer is not cut off
            headers = {'Authorization': f"Bearer {p['key']}", 'Content-Type': 'application/json', **p.get('extra', {})}
            status, text = self.transport(p['url'], headers, json.dumps(body).encode(), self.timeout)
            if status == 429 and self.wait_429:  # per-minute limit: wait as asked, then try once more
                m = re.search(r'try again in (?:(\d+)m)?([\d.]+)s', text or '')
                wait = (int(m.group(1) or 0) * 60 + float(m.group(2))) if m else 20
                if wait <= 65:
                    self.sleep(wait + 1)
                    status, text = self.transport(p['url'], headers, json.dumps(body).encode(), self.timeout)
            usage['counts'][n] = usage['counts'].get(n, 0) + 1
            _save_usage(usage)
            if status != 200:
                why = re.sub(r'\s+', ' ', re.sub(r'(gsk|sk|key)[-_][A-Za-z0-9_-]{8,}', '[key]', text or ''))[:160]
                tried.append(f'{n}: HTTP {status} {why}'.strip())
                if status in (0, 401, 403, 404, 429) or status >= 500:
                    self.down.add(n)
                continue
            try:
                content = json.loads(text)['choices'][0]['message']['content'] or ''
            except Exception:
                tried.append(f'{n}: unreadable reply')
                continue
            content = content.strip()
            if not content:
                tried.append(f'{n}: empty reply')
                continue
            if json_mode:
                try:
                    data = json.loads(re.sub(r'^```(?:json)?\s*|\s*```$', '', content))
                except Exception:
                    tried.append(f'{n}: invalid JSON')
                    continue
                return {'data': data, 'text': content, 'provider': n, 'model': p['model'], 'tried': tried}
            return {'text': content, 'provider': n, 'model': p['model'], 'tried': tried}
        if not tried:
            tried = ['all AI providers already failed in this run'] if self.list else ['no AI provider configured']
        return {'text': None, 'provider': None, 'model': None, 'tried': tried}


def check(env=None, transport=None):
    out = []
    for p in providers(env):
        c = Chain(env, transport)
        c.list = [p]
        r = c.chat([{'role': 'user', 'content': 'Reply with the single word: ready'}], max_tokens=200)
        out.append((p['name'], p['model'], 'OK' if r['provider'] else 'FAILED ' + '; '.join(r['tried'])))
    return out


if __name__ == '__main__':
    if sys.argv[1:] == ['check']:
        rows = check()
        if not rows:
            print('No AI keys found. Add GROQ_API_KEY and the optional backups as GitHub secrets.')
            sys.exit(1)
        for name, model, res in rows:
            print(f'{name:11} {model:32} {res}')
        sys.exit(0 if any(r[2] == 'OK' for r in rows) else 1)
    print(__doc__)
