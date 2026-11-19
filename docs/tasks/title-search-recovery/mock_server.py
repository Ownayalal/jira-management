"""Task-owned app fixture. All Jira writes and external HTTP are disabled."""
import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.parse

WORKTREE = Path('/private/tmp/jira-management-title-search-recovery-20261111')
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
from tests.test_search_recovery import issue, QUERY, TITLE
from tests import test_smoke as smoke

def deny(*args, **kwargs):
    raise AssertionError('External HTTP disabled for title-search fixture')

requests.sessions.Session.request = deny
state = {'mode': 'normal', 'reads': [], 'writes': []}

def rows(jql):
    if state['mode'] == 'empty' or 'assignee = "bob"' in jql:
        return []
    return [issue(), issue('YOBO-99', 'WhatsApp login fails')]

def strict(jql, maxr=200):
    state['reads'].append({'kind': 'strict', 'jql': jql})
    if state['mode'] == 'error':
        raise requests.Timeout('Illustrative Jira read timed out')
    if 'key = "YOBO-4065"' in jql or 'summary ~' not in jql:
        result = rows(jql)[:1]
    elif 'agent*' in jql or state['mode'] == 'empty':
        result = []
    else:
        result = rows(jql)[:1]
    return {'issues': result, 'total': len(result)}

def get(path):
    if '/user/assignable/search' in path:
        return smoke.USERS
    if path.startswith('/rest/api/2/search?'):
        params = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query)
        jql = params['jql'][0]
        state['reads'].append({'kind': 'fallback', 'jql': jql, 'fields': params['fields'][0]})
        result = rows(jql)
        return {'issues': result, 'total': len(result)}
    if path.startswith('/rest/api/2/issue/'):
        row = issue()
        row['fields'].update(attachment=[], comment={'comments': []})
        return row
    return smoke.fake_api_get(path)

jc.jira_search = strict
jc.api_get = get
jc.warm_caches = lambda *args, **kwargs: None
db.init_db = lambda: None
db.versions_with_notes = lambda: set()

@app.middleware('http')
async def protect(request: Request, call_next):
    if request.method != 'GET':
        state['writes'].append({'method': request.method, 'path': request.url.path})
        return JSONResponse({'ok': False, 'error': 'Mutations disabled'}, status_code=403)
    return await call_next(request)

@app.get('/__test/mode')
def mode(value: str):
    assert value in ('normal', 'empty', 'error')
    state['mode'] = value
    state['reads'] = []
    return {'ok': True}

@app.get('/__test/state')
def test_state():
    return state

if __name__ == '__main__':
    if (FOLDER / 'server-ownership.json').exists():
        history_path = FOLDER / 'server-ownership-history.json'
        history = json.loads(history_path.read_text()) if history_path.exists() else []
        history_path.write_text(json.dumps(history + [json.loads((FOLDER / 'server-ownership.json').read_text())], indent=2))
    owner = {'task': 'Title search recovery browser fixture', 'pid': os.getpid(),
             'startedAt': datetime.datetime.now(datetime.timezone.utc).isoformat(),
             'process': subprocess.check_output(['ps', '-p', str(os.getpid()), '-o', 'lstart=,command='], text=True).strip(),
             'cwd': str(Path.cwd()), 'command': str(Path(__file__).resolve()), 'port': 18767}
    (FOLDER / 'server-ownership.json').write_text(json.dumps(owner, indent=2))
    uvicorn.run(app, host='127.0.0.1', port=18767, log_level='warning')
