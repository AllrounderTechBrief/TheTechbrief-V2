"""Tests for the source registry and rights gate. Run: python scripts/test_source_rights.py"""
import json, os, sys, tempfile, xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(__file__))
import feedparser
import source_rights as sr

reg = json.load(open(sr.REGISTRY, encoding='utf-8'))
ET.parse(sr.OPML)  # valid XML
op = sr.opml_feeds()
assert len(op) == len(reg['feeds']) == 23, len(op)

tmp = tempfile.mkdtemp()
sr.STATE, sr.EVIDENCE, sr.CONFIG = (os.path.join(tmp, n) for n in ('state.json', 'ev.json', 'cfg.json'))
st = sr.sync('2026-12-30T00:00:00Z')
urls = [s['feed_url'] for s in st['sources'].values() if s.get('categories')]
assert len(urls) == len(set(urls)) == 23, 'feed URLs must be unique in storage'
st2 = sr.sync()  # idempotent
assert set(st2['sources']) == set(st['sources'])

# editor edits survive, but a blocked source cannot be switched to drafting
d = json.load(open(sr.STATE)); d['sources']['nist_news']['drafting_mode'] = 'item_checked_draft'
d['sources']['govuk_government']['notes'] = 'kept'; json.dump(d, open(sr.STATE, 'w'))
st3 = sr.sync()
assert st3['sources']['govuk_government']['notes'] == 'kept'
assert st3['sources']['nist_news']['drafting_mode'] == 'discovery_only'

# category assignment from OPML folders
assert 'Cars' in st3['sources']['eurostat_transport']['categories']
assert set(st3['sources']['pib_press_releases']['categories']) >= {'AI', 'Security', 'How-to'}

S = sr.sources()
# every status in the registry gets the right decision, with no evidence
expect = {'CLEARED_AFTER_ITEM_CHECK': 'DISCOVERY_ONLY', 'FACTS_ONLY_REVIEW': 'FACTS_ONLY',
          'DISCOVERY_ONLY': 'DISCOVERY_ONLY', 'HOLD': 'HOLD'}
for sid, s in S.items():
    assert sr.decide(s, 'https://x/item')[0] == expect[s['rights_state']], sid
for status in reg['rightsStatuses']:
    assert any(s['rights_status'] == status for s in S.values()), status
assert sr.decide(None, 'https://x')[0] == 'DISCOVERY_ONLY'

# item evidence alone is not enough without accepted LLM terms; then it is
gov = 'https://www.gov.uk/government/news/example'
sr.clear_item(gov, 'govuk_government', 'https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/', 'editor')
assert sr.decide(S['govuk_government'], gov)[0] == 'DISCOVERY_ONLY'
json.dump({'llm_provider_terms_accepted': True}, open(sr.CONFIG, 'w'))
assert sr.decide(S['govuk_government'], gov)[0] == 'DRAFT_ALLOWED'
assert sr.decide(S['govuk_government'], gov + '-other')[0] == 'DISCOVERY_ONLY'  # other items still need a check
# evidence recorded for one source does not clear the same URL for another
assert sr.decide(S['eurostat_transport'], gov)[0] == 'DISCOVERY_ONLY'
# no discovery-only / hold / facts-only source can reach the LLM even with evidence and terms accepted
for sid in ('nist_news', 'ftc_consumer', 'jpl_news', 'canada_cse', 'pib_press_releases', 'nea_singapore_news'):
    ev = {gov: {'source_id': sid, 'licence_confirmed': True, 'third_party_excluded': True, 'checked_by': 'x'}}
    assert sr.decide(S[sid], gov, ev)[0] != 'DRAFT_ALLOWED', sid
    try: sr.clear_item(gov, sid, 'x', 'x'); raise AssertionError('clear should refuse ' + sid)
    except SystemExit: pass

# RSS and Atom fixtures parse
rss = '<rss version="2.0"><channel><item><title>R1</title><link>https://a/1</link><pubDate>Wed, 30 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>'
atom = '<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>A1</title><link href="https://b/1"/><updated>2026-12-30T10:00:00Z</updated></entry></feed>'
for x, t, l in ((rss, 'R1', 'https://a/1'), (atom, 'A1', 'https://b/1')):
    e = feedparser.parse(x).entries[0]
    assert e.title == t and e.link == l and e.get('published_parsed') or e.get('updated_parsed')

# datasets are kept apart from RSS and disabled
assert len(st3['datasets']) == 4 and not any(v['enabled'] for v in st3['datasets'].values())
# attribution template present for cleared sources
assert 'Open Government Licence' in S['govuk_government']['attribution']
print('all source rights tests passed')
