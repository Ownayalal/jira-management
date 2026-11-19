"""Regression coverage for zero-result recovery without live Jira traffic."""
import copy
import json
from pathlib import Path
import subprocess
import urllib.parse

import pytest
import requests
from fastapi.testclient import TestClient

from app import jira_client as jc, rendering
from app.main import app
from app.search import generated_clause, rank_candidates, recovery_query, search_issues, text_tokens
from tests.test_smoke import SEARCH_RESULT, fake_api_get, _clear_caches

QUERY = 'WhatsApp agent cannot save content plans to Marketing Calendar'
TITLE = 'Saving WhatsApp content plans to Marketing Calendar requires manual entry'


def query(raw=QUERY, filters='', description=False):
    return 'project = YOBO' + filters + ' AND ' + generated_clause(raw, description) + ' ORDER BY updated DESC'


def issue(key='YOBO-4065', title=TITLE, description=''):
    result = copy.deepcopy(SEARCH_RESULT['issues'][0])
    result['key'] = key
    result['fields'].update(summary=title, description=description)
    return result


@pytest.fixture
def jira(monkeypatch):
    calls = []

    def get(path):
        if path.startswith('/rest/api/2/search?'):
            params = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query)
            calls.append(params)
            return {'issues': [issue()], 'total': 1}
        return fake_api_get(path)

    monkeypatch.setattr(jc, 'api_get', get)
    monkeypatch.setattr(jc, 'jira_search', lambda *args, **kwargs: {'issues': [], 'total': 0})
    monkeypatch.setattr(requests.sessions.Session, 'request', lambda *args, **kwargs: pytest.fail('Unexpected external HTTP'))
    _clear_caches(jc)
    yield calls
    _clear_caches(jc)


def test_original_report_recovers_current_title_with_one_bounded_read(jira):
    result = search_issues(query(), 100, QUERY)
    assert [(r['key'], r['fields']['summary']) for r in result['issues']] == [('YOBO-4065', TITLE)]
    assert result['recovery']['used']
    assert len(jira) == 1
    assert jira[0]['maxResults'] == ['200']
    assert 'description' not in jira[0]['fields'][0].split(',')


def test_strict_results_and_order_win_without_extra_reads(monkeypatch, jira):
    expected = {'total': 2, 'issues': [issue('YOBO-8'), issue('YOBO-4')]}
    monkeypatch.setattr(jc, 'jira_search', lambda *args, **kwargs: expected)
    assert search_issues(query(), 100, QUERY) is expected
    assert jira == []


@pytest.mark.parametrize('filters', [
    ' AND fixVersion = "Web App 2.0"',
    ' AND assignee is EMPTY AND status in ("In Progress", "New")',
    ' AND assignee = "alice" AND status not in ("Done", "Cancelled")',
    ' AND issuetype in ("Story") AND component in ("API", "UI")',
    ' AND (component is EMPTY OR component in ("A AND B", "C (D)"))',
    ' AND fixVersion is EMPTY AND component is EMPTY',
    ' AND component in ("A \\"quoted\\" component")',
])
def test_generated_filter_prefix_is_preserved_verbatim(filters):
    result = recovery_query(query(filters=filters), QUERY)
    assert result[0].startswith('project = YOBO' + filters + ' AND (summary ~ ')


@pytest.mark.parametrize('raw,jql', [
    ('YOBO-4065', 'project = YOBO AND key = "YOBO-4065" ORDER BY updated DESC'),
    ('4065', query('4065')),
    ('4065*', query('4065*')),
    ('Calendar', query('Calendar')),
    ('and the', query('and the')),
    (None, query()),
    (QUERY, 'project = YOBO AND summary ~ "Calendar" ORDER BY updated DESC'),
    (QUERY, query().replace('ORDER BY updated DESC', 'ORDER BY key ASC')),
    (QUERY, 'project = YMS AND ' + generated_clause(QUERY) + ' ORDER BY updated DESC'),
    (QUERY, query() + ' OR project = YMS'),
    (QUERY, query(filters=' AND status = "New" OR project = YMS')),
    (QUERY, query(filters=' AND reporter = currentUser()')),
])
def test_keys_short_searches_and_unsupported_jql_never_broaden(raw, jql, jira):
    assert search_issues(jql, 100, raw)['issues'] == []
    assert jira == []


def test_unrelated_or_single_word_candidates_are_rejected():
    candidates = [issue('YOBO-1', 'WhatsApp login crashes'), issue('YOBO-2', 'Marketing home page'),
                  issue('YOBO-3', TITLE)]
    tokens = list(dict.fromkeys(w.casefold() for w in text_tokens(QUERY)))
    assert [r['key'] for r in rank_candidates(candidates, QUERY, tokens)] == ['YOBO-3']


def test_ranking_prefers_title_matches_and_deduplicates():
    tokens = [w.casefold() for w in text_tokens(QUERY)]
    candidates = [issue('YOBO-1', 'Daily brief', TITLE), issue('YOBO-2'), issue('YOBO-2')]
    assert [r['key'] for r in rank_candidates(candidates, QUERY, tokens, True)] == ['YOBO-2', 'YOBO-1']
    assert [r['key'] for r in rank_candidates(candidates, QUERY, tokens, False)] == ['YOBO-2']


def test_description_fetch_requires_explicit_matching_clause(jira):
    result = search_issues(query(description=True), 100, QUERY)
    assert result['recovery']['includeDescription']
    assert 'description' in jira[0]['fields'][0].split(',')
    assert ' OR description ~ "whatsapp*"' in jira[0]['jql'][0]


def test_description_mismatch_does_not_broaden(jira):
    assert search_issues(query(description=True), 100, 'Different words')['issues'] == []
    assert jira == []


def test_service_failures_propagate_and_are_not_empty_results(monkeypatch, jira):
    monkeypatch.setattr(jc, 'api_get', lambda *args, **kwargs: (_ for _ in ()).throw(requests.Timeout('Jira read timed out')))
    with pytest.raises(requests.Timeout):
        search_issues(query(), 100, QUERY)


def test_strict_failure_does_not_trigger_fallback(monkeypatch, jira):
    def failed(*args, **kwargs):
        raise requests.Timeout('Strict read timed out')
    monkeypatch.setattr(jc, 'jira_search', failed)
    with pytest.raises(requests.Timeout):
        search_issues(query(), 100, QUERY)
    assert jira == []


def test_candidate_cap_and_display_limit_are_reported(monkeypatch, jira):
    monkeypatch.setattr(jc, 'api_get', lambda *args, **kwargs: {
        'total': 250, 'issues': [issue('YOBO-' + str(i)) for i in range(200)]})
    result = search_issues(query(), 10, QUERY)
    assert len(result['issues']) == 10 and result['total'] == 200
    assert result['recovery']['candidateCapped']


@pytest.mark.parametrize('raw', ['Calendar "plans" AND WhatsApp', 'WhatsApp / Calendar (content)', 'CRM café notes'])
def test_query_normalization_matches_actual_frontend_generator(raw):
    source = Path('static/js/app.js').read_text()
    functions = source[source.index('function _q('):source.index('function initMultiFilter(')]
    script = functions + '\nconst term=_textSearchTerm(' + json.dumps(raw) + ');const wild=_textSearchWildcardTerm(term);let p=[_textSearchClause("summary",term)];if(wild&&wild!==term)p.push(\'summary ~ "\'+wild+\'"\');process.stdout.write(p.length>1?"("+p.join(" OR ")+")":p[0]);'
    actual = subprocess.check_output(['node', '-e', script], text=True)
    assert generated_clause(raw) == actual


def test_route_renders_current_result_and_labels_approximation(jira):
    response = TestClient(app).get('/', params={'jql': query(), 'search': QUERY})
    assert response.status_code == 200
    assert TITLE in response.text and 'YOBO-4065' in response.text
    assert 'Similar titles' in response.text and 'No full-word matches.' in response.text
    assert 'In Progress' in response.text
    assert len(jira) == 1


def test_manual_jql_route_remains_literal(jira):
    response = TestClient(app).get('/', params={'jql': query()})
    assert response.status_code == 200
    assert 'Similar titles' not in response.text
    assert jira == []


def test_route_preserves_search_and_shows_retry_on_error(monkeypatch, jira):
    original = jc.api_get
    def failed(path):
        if path.startswith('/rest/api/2/search?'):
            raise requests.Timeout('Jira read timed out')
        return original(path)
    monkeypatch.setattr(jc, 'api_get', failed)
    response = TestClient(app).get('/', params={'jql': query(), 'search': QUERY})
    assert 'Search could not finish' in response.text and 'Retry search' in response.text
    assert 'query error' in response.text and 'No relevant tickets found' not in response.text
    assert QUERY in response.text


def test_route_shows_empty_state_with_cap_warning(monkeypatch, jira):
    original = jc.api_get
    monkeypatch.setattr(jc, 'api_get', lambda path: {'issues': [issue(title='Unrelated')], 'total': 300} if path.startswith('/rest/api/2/search?') else original(path))
    response = TestClient(app).get('/', params={'jql': query(), 'search': QUERY})
    assert 'No relevant tickets found' in response.text
    assert 'Checked 1 recent candidates.' in response.text
