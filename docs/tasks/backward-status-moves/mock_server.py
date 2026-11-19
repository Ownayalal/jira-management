"""Task-owned browser fixture with external HTTP and database access disabled."""
import copy
import datetime
import json
import os
from pathlib import Path
import sys

WORKTREE = Path('/private/tmp/jira-management-backward-status-moves-20261106')
EVIDENCE = Path(__file__).resolve().parent
os.environ['JIRA_URL'] = 'https://jira.invalid'
os.environ['JIRA_TOKEN'] = 'offline-only'
sys.path.insert(0, str(WORKTREE))

import pytest
import requests
import uvicorn
from fastapi import Request
from app import db, jira_client as jc
from app.main import app
from tests.test_backward_status_moves import reset_workflow
from tests.test_status_transitions import SEQUENCE
from tests import test_smoke as smoke

def deny_network(*args, **kwargs):
    raise AssertionError('External HTTP disabled for this browser fixture')

requests.sessions.Session.request = deny_network
patch = pytest.MonkeyPatch()
state = reset_workflow(patch, EVIDENCE)
workflow_read = jc.api_get

def issues():
    rows = copy.deepcopy(smoke.SEARCH_RESULT['issues'])
    rows[0]['key'] = 'YOBO-7'
    rows[0]['fields'].update(summary='Illustrative work returning to development',
                            status={'name': state['status']},
                            assignee={'name': state['assignee'], 'displayName': 'Original owner'})
    rows[1]['key'] = 'YOBO-8'
    rows[1]['fields'].update(summary='Illustrative production check', status={'name': 'Prod Testing'})
    return {'total': len(rows), 'issues': rows}

def get(path):
    if path.endswith('/statuses'):
        return [{'name': name, 'statuses': [{'name': s} for s in SEQUENCE]}
                for name in ('Story', 'Bug', 'Task')]
    if '/search?' in path:
        return issues()
    if path.startswith('/rest/api/2/issue/YOBO-7') and ('/transitions' in path or '?fields=status' in path):
        if path.endswith('/transitions') and state['status'] == state.get('stopAt'):
            return {'transitions': [{'id': 'unused', 'to': {'name': 'Cancelled'}}]}
        return workflow_read(path)
    if path.startswith('/rest/api/2/issue/'):
        row = issues()['issues'][0]
        row['fields'].update(description='Illustrative final requirements.', attachment=[], comment={'comments': []})
        return row
    if path.endswith('/issueLinkType'):
        return {'issueLinkTypes': []}
    return smoke.fake_api_get(path)

jc.api_get = get
jc.warm_caches = lambda *args, **kwargs: None
db.init_db = lambda: None
db.versions_with_notes = lambda: set()

@app.get('/__test/state')
def inspect_state():
    return state

@app.post('/__test/reset')
async def reset(request: Request):
    payload = await request.json()
    state.update(status='Pending Verification', assignee='original.user', updated=0,
                 moves=[], attempts=[], assignments=[], reads=[], stopAt=payload.get('stopAt'))
    return {'ok': True}

ownership = {'task': 'Backward status moves browser smoke', 'pid': os.getpid(),
    'startedAt': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'command': sys.argv, 'cwd': os.getcwd(), 'port': 18766, 'worktree': str(WORKTREE),
    'externalHttp': 'disabled', 'database': 'disabled'}
(EVIDENCE / 'server-ownership.json').write_text(json.dumps(ownership, indent=2))
print(json.dumps(ownership), flush=True)
uvicorn.run(app, host='127.0.0.1', port=18766, log_level='warning')
