import json
from pathlib import Path
from browser_harness.helpers import _send
folder=Path('/Users/mac/Desktop/folder/jira-management/docs/tasks/prod-testing-compatibility')
owner=json.loads((folder/'browser-ownership.json').read_text())
session=cdp('Target.attachToTarget',targetId=owner['targetId'],flatten=True)['sessionId']
_send({'meta':'set_session','session_id':session,'target_id':owner['targetId']})
print(json.dumps(js("({inline:[...document.querySelector('select.status-edit').options].map(o=>o.value),dropdown:[...document.querySelectorAll('.ts-dropdown .option')].map(o=>({v:o.dataset.value,t:o.textContent})),active:document.activeElement.outerHTML,errors:window.__smokeErrors})")))
