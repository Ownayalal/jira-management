"""Task-owned browser fixture. Never connects to Jira or opens a database."""
import copy
import datetime
import json
import os
from pathlib import Path
import sys

WORKTREE = Path('/private/tmp/jira-management-prod-testing-20261104')
EVIDENCE = Path(__file__).resolve().parent
os.environ['JIRA_URL'] = 'https://jira.invalid'
os.environ['JIRA_TOKEN'] = 'offline-only'
sys.path.insert(0, str(WORKTREE))

import pytest
import requests
import uvicorn
from app import db, jira_client as jc
from app.main import app
from tests.test_status_transitions import fake_workflow, SEQUENCE
from tests import test_smoke as smoke

def deny_network(*args, **kwargs):
    raise AssertionError('External HTTP is disabled for this browser fixture')

requests.sessions.Session.request = deny_network
patch = pytest.MonkeyPatch()
state = fake_workflow(patch, EVIDENCE, initial='Ready for Code Review')
workflow_read = jc.api_get

def issues():
    rows = copy.deepcopy(smoke.SEARCH_RESULT['issues'])
    rows[0]['key'] = 'YOBO-7'
    rows[0]['fields']['summary'] = 'Illustrative checkout verification'
    rows[0]['fields']['status'] = {'name': state['status']}
    rows[0]['fields']['assignee'] = {'name': 'lynn.li', 'displayName': 'Test operator'}
    rows[1]['key'] = 'YOBO-8'
    rows[1]['fields']['summary'] = 'Illustrative production check'
    rows[1]['fields']['status'] = {'name': 'Prod Testing'}
    return {'total': len(rows), 'issues': rows}

def get(path):
    if path.endswith('/statuses'):
        return [{'name': name, 'statuses': [{'name': s} for s in SEQUENCE]}
                for name in ('Story', 'Bug', 'Task')]
    if '/search?' in path:
        return issues()
    if path.startswith('/rest/api/2/issue/YOBO-7') and ('/transitions' in path or '?fields=status' in path):
        return workflow_read(path)
    if path.startswith('/rest/api/2/issue/'):
        row = issues()['issues'][0]
        row['fields'].update(description='Illustrative acceptance criteria.', attachment=[], comment={'comments': []})
        return row
    if path.endswith('/issueLinkType'):
        return {'issueLinkTypes': []}
    return smoke.fake_api_get(path)

jc.api_get = get
jc.warm_caches = lambda *args, **kwargs: None
db.init_db = lambda: None
db.versions_with_notes = lambda: set()
jc.versions_page_data = lambda: [{'product': 'Example', 'versions': [
    {'id': 'test-version', 'name': 'Example 1.0', 'released': True, 'archived': False, 'releaseDate': ''}]}]
jc.version_stats = lambda *args, **kwargs: {'ok': True, 'total': 2, 'resolved': 0}
jc.workload_data = lambda **kwargs: [
    {'name': '__UNASSIGNED__', 'display': 'Unassigned', 'total': 2,
     'statuses': {'Prod Testing': 1, 'Ready for Deploy': 1}}]

@app.get('/__test/state')
def inspect_state():
    return state

ownership = {
    'task': 'Prod Testing compatibility browser smoke', 'pid': os.getpid(),
    'startedAt': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'command': sys.argv, 'cwd': os.getcwd(), 'port': 18764,
    'worktree': str(WORKTREE), 'externalHttp': 'disabled', 'database': 'disabled',
}
(EVIDENCE / 'server-ownership.json').write_text(json.dumps(ownership, indent=2))
print(json.dumps(ownership), flush=True)
uvicorn.run(app, host='127.0.0.1', port=18764, log_level='warning')
