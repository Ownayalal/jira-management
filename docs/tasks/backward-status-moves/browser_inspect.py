import json
from pathlib import Path
from browser_harness.helpers import _send
folder=Path('/Users/mac/Desktop/folder/jira-management/docs/tasks/backward-status-moves')
owner=json.loads((folder/'browser-ownership.json').read_text())
info=cdp('Target.getTargetInfo',targetId=owner['targetId'])
window=cdp('Browser.getWindowForTarget',targetId=owner['targetId'])
session=cdp('Target.attachToTarget',targetId=owner['targetId'],flatten=True)['sessionId']
_send({'meta':'set_session','session_id':session,'target_id':owner['targetId']})
print(json.dumps({'target':info,'window':window,'current':current_tab(),'layout':js("({ready:document.readyState,location:location.href,scrollY,body:getComputedStyle(document.body).overflowY,wrap:document.querySelector('.wrap')?.getBoundingClientRect().toJSON(),badge:document.querySelector('.badge')?.getBoundingClientRect().toJSON(),errors:window.__smokeErrors})")}))
