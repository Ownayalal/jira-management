"""Persist verified results for this completed local UI fix."""
import datetime
import hashlib
import json
from pathlib import Path

folder = Path(__file__).resolve().parent
root = folder.parents[2]
browser = json.loads((folder / 'browser-results.json').read_text())
owner = json.loads((folder / 'browser-ownership.json').read_text())
applied = json.loads((folder / 'applied-files.json').read_text())
assert browser['passed'] and owner['closed'] and applied['indexPreserved']
for item in applied['files']:
    assert hashlib.sha256((root / item['file']).read_bytes()).hexdigest() == item['sha256']
plan = json.loads((folder / 'delivery-plan.json').read_text())
plan.update(status='complete_local', appliedToOriginalCheckout=True, appliedFiles=2,
            tests={'pytest':209,'desktopBrowser':'passed','mobileViewportBrowser':'passed','redGreenBrowserRegression':True,'physicalDevice':'unverified'},
            independentReview='No findings', resourcesCleaned=True, pendingApproval=None)
(folder / 'delivery-plan.json').write_text(json.dumps(plan, indent=2) + '\n')
cleanup = {'verifiedAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),
           'server':{**json.loads((folder / 'server-ownership.json').read_text()),'exited':True,'portReleased':True},
           'browser':{**owner,'daemonExited':True,'allRecordedTargetsClosed':True},
           'verification':'ps found neither owned PID; lsof found no listener on18768',
           'retained':['isolated worktree and evidence','user Chrome and tabs','existing app servers, shared browser daemons, monitors and CMUX sessions']}
(folder / 'cleanup.json').write_text(json.dumps(cleanup, indent=2) + '\n')
print(json.dumps({'status':plan['status'],'appliedFiles':2,'resourcesCleaned':True}))
