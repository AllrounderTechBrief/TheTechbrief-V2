import json
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import llm

ENV = {'GROQ_API_KEY': 'g', 'CF_ACCOUNT_ID': 'a', 'CF_AI_TOKEN': 'c', 'GEMINI_API_KEY': 'm', 'OPENROUTER_API_KEY': 'o'}


def ok(text):
    return 200, json.dumps({'choices': [{'message': {'content': text}}]})


class Fake:
    def __init__(self, plan):
        self.plan, self.calls = plan, []

    def __call__(self, url, headers, body, timeout):
        self.calls.append((url, json.loads(body)))
        for key, resp in self.plan.items():
            if key in url:
                return resp
        return 500, 'x'


def fresh():
    llm.USAGE = pathlib.Path(tempfile.mkdtemp()) / 'u.json'


def test_order_and_fallback():
    fresh()
    f = Fake({'groq': (429, 'limit'), 'cloudflare': ok('hello')})
    r = llm.Chain(ENV, f).chat([{'role': 'user', 'content': 'x'}])
    assert r['provider'] == 'cloudflare' and r['text'] == 'hello'
    assert any(x.startswith('groq: HTTP 429') for x in r['tried'])


def test_down_provider_skipped_for_rest_of_run():
    fresh()
    f = Fake({'groq': (429, ''), 'cloudflare': ok('a')})
    c = llm.Chain(ENV, f)
    c.chat([{'role': 'user', 'content': 'x'}])
    c.chat([{'role': 'user', 'content': 'y'}])
    assert sum('groq' in u for u, _ in f.calls) == 1


def test_missing_keys_skipped():
    fresh()
    f = Fake({'openrouter': ok('z')})
    r = llm.Chain({'OPENROUTER_API_KEY': 'o'}, f).chat([{'role': 'user', 'content': 'x'}])
    assert r['provider'] == 'openrouter' and len(f.calls) == 1


def test_daily_cap():
    fresh()
    env = dict(ENV, GROQ_DAILY_MAX='1')
    f = Fake({'groq': ok('1'), 'cloudflare': ok('2')})
    c = llm.Chain(env, f)
    assert c.chat([{'role': 'user', 'content': 'x'}])['provider'] == 'groq'
    assert c.chat([{'role': 'user', 'content': 'x'}])['provider'] == 'cloudflare'


def test_invalid_json_moves_on():
    fresh()
    f = Fake({'groq': ok('not json'), 'cloudflare': ok('{"a": 1}')})
    r = llm.Chain(ENV, f).chat([{'role': 'user', 'content': 'x'}], json_mode=True)
    assert r['provider'] == 'cloudflare' and r['data'] == {'a': 1}


def test_emails_scrubbed():
    fresh()
    f = Fake({'groq': ok('k')})
    llm.Chain(ENV, f).chat([{'role': 'user', 'content': 'contact press@gov.uk now'}])
    assert 'press@gov.uk' not in json.dumps(f.calls[0][1])


def test_paid_cloudflare_model_refused():
    names = [p['name'] for p in llm.providers(dict(ENV, CF_AI_MODEL='openai/gpt-5'))]
    assert 'cloudflare' not in names


def test_all_fail():
    fresh()
    r = llm.Chain(ENV, Fake({})).chat([{'role': 'user', 'content': 'x'}])
    assert r['text'] is None and len(r['tried']) == 4


def test_no_keys():
    fresh()
    r = llm.Chain({}, Fake({})).chat([{'role': 'user', 'content': 'x'}])
    assert r['tried'] == ['no AI provider configured']


if __name__ == '__main__':
    for n, fn in list(globals().items()):
        if n.startswith('test_'):
            fn()
            print('PASS', n)
