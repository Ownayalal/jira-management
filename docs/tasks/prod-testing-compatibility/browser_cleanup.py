import datetime
import json
from pathlib import Path
from browser_harness.helpers import _send

folder=Path('/Users/mac/Desktop/folder/jira-management/docs/tasks/prod-testing-compatibility')
owner=json.loads((folder/'browser-ownership.json').read_text())
assert owner['daemon']=='jiraprodtesting20261104'
assert _send({'meta':'ping'})['pid']==owner['daemonPid']
targets={t['targetId']:t for t in cdp('Target.getTargets')['targetInfos']}
target=owner['targetId']
if target in targets:
    assert cdp('Browser.getWindowForTarget',targetId=target)['windowId']==owner['windowId']
    assert targets[target]['url'].startswith('http://127.0.0.1:18764/')
    result=cdp('Target.closeTarget',targetId=target)
    assert result.get('success') is True
remaining={t['targetId'] for t in cdp('Target.getTargets')['targetInfos']}
assert target not in remaining
owner.update(closed=True,closedAt=datetime.datetime.now(datetime.timezone.utc).isoformat())
(folder/'browser-ownership.json').write_text(json.dumps(owner,indent=2))
first=json.loads((folder/'browser-first-ownership.json').read_text())
if first['targetId'] not in remaining:
    try:
        cdp('Browser.getWindowBounds',windowId=first['windowId'])
        first['cleanup']='Target unavailable, but original window still exists; preserve uncertain ownership.'
    except RuntimeError as exc:
        first['cleanup']='Original target absent; window lookup: '+str(exc)
        first['windowAbsent']=True
else:
    first['cleanup']='Original target became visible again; retained pending exact ownership and consumer verification.'
(folder/'browser-first-ownership.json').write_text(json.dumps(first,indent=2))
print(json.dumps({'closedTarget':target,'windowId':owner['windowId'],'firstWindow':first.get('cleanup')}))
