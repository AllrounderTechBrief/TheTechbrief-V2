"""One place that picks a Groq model that is still offered, so retired model names cannot break the builds again."""
import os

import requests

PREFS = ['openai/gpt-oss-120b', 'llama-3.3-70b-versatile', 'openai/gpt-oss-20b']
_picked = None


def model():
    global _picked
    if _picked:
        return _picked
    want, key = os.environ.get('GROQ_MODEL', ''), os.environ.get('GROQ_API_KEY', '')
    ids = set()
    if key:
        try:
            r = requests.get('https://api.groq.com/openai/v1/models', headers={'Authorization': f'Bearer {key}', 'User-Agent': 'TheTechBrief/1.0'}, timeout=20)
            ids = {m['id'] for m in r.json().get('data', []) if m.get('active', True)}
        except Exception:
            pass
    _picked = next((m for m in [want] + PREFS if m and (not ids or m in ids)), PREFS[0])
    print(f'  Groq model: {_picked}')
    return _picked


def tokens(n):
    """gpt-oss models think before answering; give them room and keep the thinking short."""
    return {'max_tokens': n + 1500, 'reasoning_effort': 'low'} if 'gpt-oss' in model() else {'max_tokens': n}
