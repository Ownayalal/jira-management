"""Task-owned browser fixture: actual app, offline Jira, mutation requests denied."""
import copy
import datetime
import json
import os
from pathlib import Path
import subprocess
import sys

WORKTREE = Path('/private/tmp/jira-management-compact-fix-version-20261130')
FOLDER = Path(__file__).resolve().parent
os.environ['JIRA_URL'] = 'https://jira.invalid'
os.environ['JIRA_TOKEN'] = 'offline-only'
sys.path.insert(0, str(WORKTREE))

import requests
import uvicorn
from fastapi import Request
from fastapi.responses import JSONResponse
from app import db, jira_client as jc
from app.main import app
from tests import test_smoke as smoke

VERSIONS = [
    ['CRM 1.21'],
    ['Merchant Portal extended release candidate for November 2026'],
    ['Merchant Portal 1.35', 'Global Site 1.22', 'CRM 1.21'],
    ['VeryLongReleaseIdentifierWithoutSpaces' * 3],
    [],
]
state = {'native': False, 'writes': []}

def deny(*args, **kwargs):
    raise AssertionError('External HTTP disabled for compact-column fixture')

requests.sessions.Session.request = deny

def search(jql, maxr=200):
    rows = []
    for index in range(301 if state['native'] else len(VERSIONS)):
        row = copy.deepcopy(smoke.SEARCH_RESULT['issues'][0])
        row['key'] = 'YOBO-' + str(index + 1)
        row['fields']['summary'] = 'Illustrative fix-version layout case ' + str(index + 1)
        row['fields']['fixVersions'] = [{'name': value} for value in VERSIONS[index % len(VERSIONS)]]
        rows.append(row)
    return {'issues': rows, 'total': len(rows)}

def get(path):
    if '/user/assignable/search' in path:
        return smoke.USERS
    if path.endswith('/versions'):
        return [{'name': value, 'released': False, 'archived': False} for values in VERSIONS for value in values]
    return smoke.fake_api_get(path)

jc.jira_search = search
jc.api_get = get
jc.warm_caches = lambda *args, **kwargs: None
db.init_db = lambda: None

@app.middleware('http')
async def protect(request: Request, call_next):
    if request.method != 'GET':
        state['writes'].append({'method': request.method, 'path': request.url.path})
        return JSONResponse({'ok': False, 'error': 'Mutations disabled in this fixture'}, status_code=403)
    return await call_next(request)

@app.get('/__test/mode')
def mode(native: bool = False):
    state['native'] = native
    return {'ok': True}

@app.get('/__test/state')
def test_state():
    return state

if __name__ == '__main__':
    owner = {'task': 'Compact fix-version column', 'pid': os.getpid(),
             'startedAt': datetime.datetime.now(datetime.timezone.utc).isoformat(),
             'process': subprocess.check_output(['ps', '-p', str(os.getpid()), '-o', 'lstart=,command='], text=True).strip(),
             'cwd': str(Path.cwd()), 'command': str(Path(__file__).resolve()), 'port': 18768}
    (FOLDER / 'server-ownership.json').write_text(json.dumps(owner, indent=2))
    uvicorn.run(app, host='127.0.0.1', port=18768, log_level='warning')
