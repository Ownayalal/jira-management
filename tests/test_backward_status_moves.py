"""Backward destination moves against a stateful Jira double; no live I/O."""
import requests
import pytest
from fastapi.testclient import TestClient
from app import jira_client as jc
from app.main import app
from tests.test_status_transitions import SEQUENCE


def reset_workflow(monkeypatch, tmp_path, initial='Pending Verification', missing=None,
                   denied=None, unchanged=None, direct=None, menu_error=None, direct_at=None,
                   pickup_requires_actor=False, external_edit=None, lost_response=None):
    state = {'status': initial, 'assignee': 'original.user', 'updated': 0,
             'moves': [], 'attempts': [], 'assignments': [], 'reads': []}

    def get(path):
        state['reads'].append(path)
        if path.endswith('?fields=status,assignee,updated'):
            return {'fields': {'status': {'name': state['status']},
                    'assignee': {'name': state['assignee']}, 'updated': str(state['updated'])}}
        if path.endswith('?fields=status'):
            return {'fields': {'status': {'name': state['status']}}}
        if path == '/rest/api/2/myself':
            return {'name': 'lynn.li'}
        assert path.endswith('/transitions'), path
        current = state['status']
        if current == menu_error:
            raise RuntimeError('Transition menu unavailable')
        destinations = ['Blocked', 'Cancelled']
        if current == 'Blocked':
            destinations.append('New')
        elif current in SEQUENCE and SEQUENCE.index(current) < len(SEQUENCE) - 1:
            destinations.append(SEQUENCE[SEQUENCE.index(current) + 1])
        if current == 'Pending Verification':
            destinations.append('New')
        if direct and current == (direct_at or initial):
            destinations.append(direct)
        if pickup_requires_actor and current == 'Ready for Dev' and state['assignee'] != 'lynn.li':
            destinations = [s for s in destinations if s != 'Assigned']
        if missing:
            destinations = [s for s in destinations if (current, s) != missing]
        if current == external_edit:
            state['assignee'] = 'other.user'
            state['updated'] += 1
        return {'transitions': [{'id': current + '::' + name, 'name': 'Action for ' + name,
                                 'to': {'name': name}} for name in destinations]}

    def post(url, json, timeout):
        source, destination = json['transition']['id'].split('::')
        assert source == state['status']
        assert destination not in ('Cancelled', 'Done'), 'No terminal reset shortcut'
        state['attempts'].append(destination)
        if destination == denied:
            return type('Response', (), {'status_code': 403, 'text': 'Permission denied'})()
        if destination != unchanged:
            state['status'] = destination
            state['updated'] += 1
            state['moves'].append(destination)
        if destination == lost_response:
            raise requests.ReadTimeout('Transition response lost')
        return type('Response', (), {'status_code': 204, 'text': ''})()

    def put(path, body):
        state['assignments'].append(body)
        raise AssertionError('A backward reset must not reassign the issue')

    monkeypatch.setattr(jc, 'api_get', get)
    monkeypatch.setattr(jc.SESSION, 'post', post)
    monkeypatch.setattr(jc, 'api_put', put)
    monkeypatch.setattr(jc, 'EDIT_LOG', str(tmp_path / 'backward-moves.tsv'))
    return state


@pytest.mark.parametrize('source,target', [
    ('Pending Verification', 'In Progress'), ('Prod Tested', 'Ready for Dev'),
    ('Ready for Code Review', 'Assigned'), ('In Progress', 'Ready for Dev'),
    ('Prod Testing', 'Ready for Deploy'), ('Done', 'In Progress')])
def test_backward_reset_stops_at_requested_destination(monkeypatch, tmp_path, source, target):
    state = reset_workflow(monkeypatch, tmp_path, initial=source)
    result = jc.do_transition({'key': 'YOBO-7', 'status': target})
    expected = ['Blocked'] + SEQUENCE[:SEQUENCE.index(target) + 1]
    assert result == {'ok': True, 'now': target, 'path': expected}
    assert state['moves'] == expected
    assert state['assignee'] == 'original.user' and not state['assignments']


@pytest.mark.parametrize('source', ['Pending Verification', 'Blocked'])
def test_direct_backward_destination_does_not_reset(monkeypatch, tmp_path, source):
    state = reset_workflow(monkeypatch, tmp_path, initial=source, direct='In Progress')
    assert jc.do_transition({'key': 'YOBO-7', 'status': 'In Progress'}) == {
        'ok': True, 'now': 'In Progress', 'path': ['In Progress']}
    assert state['moves'] == ['In Progress']


def test_already_blocked_resumes_without_repeating_blocked(monkeypatch, tmp_path):
    state = reset_workflow(monkeypatch, tmp_path, initial='Blocked')
    result = jc.do_transition({'key': 'YOBO-7', 'status': 'In Progress'})
    assert result == {'ok': True, 'now': 'In Progress', 'path': SEQUENCE[:4]}
    assert state['moves'] == SEQUENCE[:4]


def test_destination_offered_after_blocking_skips_new(monkeypatch, tmp_path):
    state = reset_workflow(monkeypatch, tmp_path, direct='In Progress', direct_at='Blocked')
    result = jc.do_transition({'key': 'YOBO-7', 'status': 'In Progress'})
    assert result == {'ok': True, 'now': 'In Progress', 'path': ['Blocked', 'In Progress']}
    assert state['moves'] == result['path']


@pytest.mark.parametrize('missing,last,path', [
    (('Pending Verification', 'Blocked'), 'Pending Verification', []),
    (('Blocked', 'New'), 'Blocked', ['Blocked']),
    (('New', 'Ready for Dev'), 'New', ['Blocked', 'New'])])
def test_missing_reset_step_reports_verified_progress(monkeypatch, tmp_path, missing, last, path):
    state = reset_workflow(monkeypatch, tmp_path, missing=missing)
    result = jc.do_transition({'key': 'YOBO-7', 'status': 'In Progress'})
    assert result['ok'] is False and result['now'] == last
    assert result['path'] == state['moves'] == path
    assert not state['assignments']


@pytest.mark.parametrize('denied', ['Blocked', 'New', 'Ready for Dev', 'Assigned', 'In Progress'])
def test_denied_reset_step_never_continues(monkeypatch, tmp_path, denied):
    state = reset_workflow(monkeypatch, tmp_path, denied=denied)
    route = ['Blocked', 'New', 'Ready for Dev', 'Assigned', 'In Progress']
    result = jc.do_transition({'key': 'YOBO-7', 'status': 'In Progress'})
    expected = route[:route.index(denied)]
    assert result['ok'] is False and 'Permission denied' in result['error']
    assert result['path'] == state['moves'] == expected
    assert result['now'] == (expected[-1] if expected else 'Pending Verification')
    assert state['attempts'] == expected + [denied]


def test_pickup_restriction_preserves_assignment(monkeypatch, tmp_path):
    state = reset_workflow(monkeypatch, tmp_path, pickup_requires_actor=True)
    result = jc.do_transition({'key': 'YOBO-7', 'status': 'In Progress'})
    assert result['ok'] is False and result['now'] == 'Ready for Dev'
    assert result['path'] == state['moves'] == ['Blocked', 'New', 'Ready for Dev']
    assert state['assignee'] == 'original.user' and not state['assignments']


def test_failed_menu_read_retains_reset_progress(monkeypatch, tmp_path):
    state = reset_workflow(monkeypatch, tmp_path, menu_error='Blocked')
    result = jc.do_transition({'key': 'YOBO-7', 'status': 'In Progress'})
    assert result['ok'] is False and result['now'] == 'Blocked'
    assert result['path'] == state['moves'] == ['Blocked']
    assert 'unavailable' in result['error'].lower()


def test_failed_forward_menu_read_retains_complete_reset_prefix(monkeypatch, tmp_path):
    state = reset_workflow(monkeypatch, tmp_path, menu_error='Ready for Dev')
    result = jc.do_transition({'key': 'YOBO-7', 'status': 'In Progress'})
    assert result['ok'] is False and result['now'] == 'Ready for Dev'
    assert result['path'] == state['moves'] == ['Blocked', 'New', 'Ready for Dev']


def test_accepted_but_unchanged_reset_step_stops(monkeypatch, tmp_path):
    state = reset_workflow(monkeypatch, tmp_path, unchanged='New')
    result = jc.do_transition({'key': 'YOBO-7', 'status': 'In Progress'})
    assert result['ok'] is False and result['now'] == 'Blocked'
    assert result['path'] == state['moves'] == ['Blocked']
    assert state['attempts'] == ['Blocked', 'New']


def test_external_edit_after_blocking_preserves_other_assignee(monkeypatch, tmp_path):
    state = reset_workflow(monkeypatch, tmp_path, external_edit='Blocked')
    result = jc.do_transition({'key': 'YOBO-7', 'status': 'In Progress'})
    assert result['ok'] is False and result['now'] == 'Blocked'
    assert result['path'] == state['moves'] == ['Blocked']
    assert state['assignee'] == 'other.user' and not state['assignments']
    assert 'changed while' in result['error']


def test_lost_response_is_read_back_without_retry(monkeypatch, tmp_path):
    state = reset_workflow(monkeypatch, tmp_path, lost_response='New')
    result = jc.do_transition({'key': 'YOBO-7', 'status': 'In Progress'})
    assert result['ok'] is False and result['now'] == 'New'
    assert result['path'] == ['Blocked']
    assert state['attempts'] == state['moves'] == ['Blocked', 'New']


def test_explicit_new_reset_retains_progress_on_lost_response(monkeypatch, tmp_path):
    state = reset_workflow(monkeypatch, tmp_path, initial='Prod Tested', lost_response='New')
    result = jc.do_transition({'key': 'YOBO-7', 'status': 'New'})
    assert result['ok'] is False and result['now'] == 'New'
    assert result['path'] == ['Blocked']
    assert state['attempts'] == ['Blocked', 'New']


def test_unverifiable_reset_result_stops_with_unknown_status(monkeypatch, tmp_path):
    state = reset_workflow(monkeypatch, tmp_path)
    read = jc.api_get
    def unavailable(path):
        if state['moves'] and path.endswith('?fields=status'):
            raise requests.ReadTimeout('Status read unavailable')
        return read(path)
    monkeypatch.setattr(jc, 'api_get', unavailable)
    result = jc.do_transition({'key': 'YOBO-7', 'status': 'In Progress'})
    assert result['ok'] is False and result['now'] is None
    assert result['path'] == []
    assert state['attempts'] == ['Blocked']
    assert 'could not be verified' in result['error']


def test_custom_destination_does_not_guess_a_reset_path(monkeypatch, tmp_path):
    state = reset_workflow(monkeypatch, tmp_path)
    result = jc.do_transition({'key': 'YOBO-7', 'status': 'Custom Approval'})
    assert result['ok'] is False and result['path'] == []
    assert not state['attempts']


def test_api_endpoint_uses_complete_backward_route(monkeypatch, tmp_path):
    state = reset_workflow(monkeypatch, tmp_path)
    response = TestClient(app).post('/api/transition', json={'key': 'YOBO-7', 'status': 'In Progress'})
    assert response.status_code == 200
    assert response.json() == {'ok': True, 'now': 'In Progress',
                               'path': ['Blocked', 'New', 'Ready for Dev', 'Assigned', 'In Progress']}
    assert state['status'] == 'In Progress'
