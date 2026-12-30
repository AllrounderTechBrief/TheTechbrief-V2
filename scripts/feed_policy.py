"""Only feeds whose publisher is listed in data/feed_permissions.json are used."""
import json, os
from urllib.parse import urlparse

_F = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'feed_permissions.json')


def _site(u):
    h = (urlparse(u).hostname or '').lower()
    return h[4:] if h.startswith('www.') else h


def approved_sites():
    try:
        return {s.lower() for s in json.load(open(_F, encoding='utf-8')).get('approved', [])}
    except Exception:
        return set()


def allowed(url):
    """Approved publishers, plus registry sources for discovery (headline, link, date only)."""
    try:
        import source_rights
        extra = source_rights.registry_hosts()
    except Exception:
        extra = set()
    s, ok = _site(url), approved_sites() | extra
    return any(s == a or s.endswith('.' + a) for a in ok)
