"""Creation and status changes against a stateful fake Jira; no live writes."""
import pytest
import requests
from fastapi.testclient import TestClient
from app import jira_client as jc
from app.main import app
from tests.test_status_transitions import fake_workflow, SEQUENCE


@pytest.fixture
def creation(monkeypatch, tmp_path):
    state = fake_workflow(monkeypatch, tmp_path)
    get, post = jc.api_get, jc.SESSION.post
    state["creates"] = []

    def metadata(path):
        if path.endswith('/statuses'):
            return [{"name": "Story", "statuses": [{"name": s} for s in SEQUENCE]},
                    {"name": "Bug", "statuses": [{"name": "New"}, {"name": "Blocked"}]}]
        return get(path)

    def create_or_move(url, json, timeout):
        if url.endswith('/rest/api/2/issue'):
            state["creates"].append(json)
            return type('Response', (), {'status_code': 201, 'json': lambda self: {'key': 'YOBO-7'}})()
        return post(url, json, timeout)

    monkeypatch.setattr(jc, 'api_get', metadata)
    monkeypatch.setattr(jc.SESSION, 'post', create_or_move)
    return state


def payload(status='', **extra):
    return dict(summary='Clear requirements', description='Final requirements and acceptance criteria.',
                issuetype='Story', status=status, requirementsFinal=True, verifyStatus=True, **extra)


@pytest.mark.parametrize('target', ['New', 'Ready for Dev', 'Ready for Deploy', 'Prod Testing', 'Pending Verification'])
def test_create_then_reach_requested_status(creation, target):
    result = jc.do_create_issue(payload(target))
    assert result == {'ok': True, 'key': 'YOBO-7', 'currentStatus': target,
                      'requestedStatus': target, 'statusApplied': True}
    assert len(creation['creates']) == 1
    assert 'status' not in creation['creates'][0]['fields']
    assert creation['moves'] == SEQUENCE[1:SEQUENCE.index(target) + 1]


def test_default_creation_verifies_initial_status_without_transition(creation):
    result = jc.do_create_issue(payload())
    assert result == {'ok': True, 'key': 'YOBO-7', 'currentStatus': 'New'}
    assert not creation['moves']


def test_legacy_creation_response_is_unchanged(creation):
    assert jc.do_create_issue({'summary': 'Existing caller'}) == {'ok': True, 'key': 'YOBO-7'}


@pytest.mark.parametrize('confirmation', [None, False, 'true', 1])
def test_readiness_confirmation_is_required_before_create(creation, confirmation):
    data = payload('Ready for Dev')
    data['requirementsFinal'] = confirmation
    result = jc.do_create_issue(data)
    assert result['ok'] is False
    assert 'resolve open decisions' in result['error']
    assert not creation['creates']


def test_ready_for_dev_requires_description(creation):
    data = payload('Ready for Dev'); data['description'] = ' '
    assert jc.do_create_issue(data)['ok'] is False
    assert not creation['creates']


def test_target_must_belong_to_selected_type(creation):
    data = payload('Ready for Dev'); data['issuetype'] = 'Bug'
    assert jc.do_create_issue(data)['ok'] is False
    assert not creation['creates']


def test_metadata_failure_prevents_custom_status_create(creation, monkeypatch):
    monkeypatch.setattr(jc, 'create_status_names', lambda t: (_ for _ in ()).throw(requests.Timeout()))
    assert jc.do_create_issue(payload('Ready for Dev'))['ok'] is False
    assert not creation['creates']
    assert jc.do_create_issue(payload())['ok'] is True


def test_metadata_is_type_specific_and_ordered(creation):
    assert jc.create_status_names('bug') == ['New', 'Blocked']
    assert jc.create_status_names('Unknown') == []
    assert jc.create_status_names('Story') == SEQUENCE


def test_permission_denial_preserves_created_key_and_status(creation, monkeypatch):
    post = jc.SESSION.post
    def deny_move(url, json, timeout):
        if url.endswith('/transitions'):
            return type('Response', (), {'status_code': 403, 'text': 'Permission denied'})()
        return post(url, json, timeout)
    monkeypatch.setattr(jc.SESSION, 'post', deny_move)
    result = jc.do_create_issue(payload('Ready for Dev'))
    assert result['ok'] is True and result['key'] == 'YOBO-7'
    assert result['statusApplied'] is False and result['currentStatus'] == 'New'
    assert 'Permission denied' in result['warning']
    assert 'do not create another' in result['warning']
    assert len(creation['creates']) == 1


def test_accepted_transition_without_status_change_is_partial_success(creation, monkeypatch):
    monkeypatch.setattr(jc, 'do_transition', lambda p: {'ok': True, 'now': 'Ready for Dev'})
    result = jc.do_create_issue(payload('Ready for Dev'))
    assert result['statusApplied'] is False and result['currentStatus'] == 'New'


def test_unverifiable_status_is_not_claimed_as_success(creation, monkeypatch):
    monkeypatch.setattr(jc, '_issue_status', lambda k: (_ for _ in ()).throw(requests.Timeout()))
    result = jc.do_create_issue(payload('Ready for Dev'))
    assert result['ok'] is True and result['key'] == 'YOBO-7'
    assert result['statusApplied'] is False and result['currentStatus'] is None
    assert 'could not be verified' in result['warning']


def test_recovered_create_runs_same_status_finalization(creation, monkeypatch):
    post = jc.SESSION.post
    def timeout_create(url, json, timeout):
        if url.endswith('/rest/api/2/issue'):
            creation['creates'].append(json)
            raise requests.ReadTimeout('Creation response lost')
        return post(url, json, timeout)
    monkeypatch.setattr(jc.SESSION, 'post', timeout_create)
    monkeypatch.setattr(jc, '_recover_created_issue', lambda s, t: 'YOBO-7')
    result = jc.do_create_issue(payload('Ready for Dev'))
    assert result['statusApplied'] is True and result['currentStatus'] == 'Ready for Dev'
    assert 'recovered' in result['warning']
    assert len(creation['creates']) == 1


def test_audit_failure_preserves_created_key(creation, monkeypatch, tmp_path):
    monkeypatch.setattr(jc, 'EDIT_LOG', str(tmp_path / 'missing' / 'audit.tsv'))
    result = jc.do_create_issue(payload())
    assert result['ok'] is True and result['key'] == 'YOBO-7'
    assert 'audit log' in result['warning']


def test_create_status_endpoint_handles_metadata_failure(creation, monkeypatch):
    client = TestClient(app)
    assert client.get('/api/create-statuses?issuetype=Bug').json() == {'ok': True, 'statuses': ['New', 'Blocked']}
    monkeypatch.setattr(jc, 'create_status_names', lambda t: (_ for _ in ()).throw(requests.Timeout()))
    response = client.get('/api/create-statuses?issuetype=Story')
    assert response.status_code == 502 and response.json()['ok'] is False


def test_partial_creation_is_http_success_with_created_key(creation, monkeypatch):
    monkeypatch.setattr(jc, 'do_transition', lambda p: {'ok': False, 'error': 'No permitted path'})
    response = TestClient(app).post('/api/create-issue', json=payload('Ready for Dev'))
    assert response.status_code == 200
    assert response.json()['key'] == 'YOBO-7'
    assert response.json()['statusApplied'] is False
