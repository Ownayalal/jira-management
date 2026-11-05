import datetime
import json
from pathlib import Path
from browser_harness.helpers import _send

folder = Path('/Users/mac/Desktop/folder/jira-management/docs/tasks/prod-testing-compatibility')
before = {t['targetId'] for t in cdp('Target.getTargets')['targetInfos']}
target = cdp('Target.createTarget', url='about:blank', newWindow=True, background=True)['targetId']
assert target not in before
window_id = cdp('Browser.getWindowForTarget', targetId=target)['windowId']
record = {'task': 'Prod Testing compatibility browser smoke', 'createdAt': datetime.datetime.now(datetime.timezone.utc).isoformat(),
          'targetId': target, 'windowId': window_id, 'preexistingTargets': sorted(before), 'closed': False}
(folder / 'browser-ownership.json').write_text(json.dumps(record, indent=2))
session = cdp('Target.attachToTarget', targetId=target, flatten=True)['sessionId']
_send({'meta': 'set_session', 'session_id': session, 'target_id': target})
record['sessionId'] = session
(folder / 'browser-ownership.json').write_text(json.dumps(record, indent=2))
cdp('Runtime.enable')
cdp('Network.enable')
cdp('Page.addScriptToEvaluateOnNewDocument', source="window.__smokeErrors=[];window.addEventListener('error',e=>__smokeErrors.push(e.message));window.addEventListener('unhandledrejection',e=>__smokeErrors.push(String(e.reason)));")
goto_url('http://127.0.0.1:18764/?jql=project%20%3D%20YOBO')
wait_for_load()
print(json.dumps({'targetId': target, 'windowId': window_id, 'page': js("({title:document.title,rows:document.querySelectorAll('#t tbody tr').length,errors:window.__smokeErrors})")}))
