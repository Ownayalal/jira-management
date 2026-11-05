import json
import time
from pathlib import Path
from browser_harness.helpers import _send

folder = Path('/Users/mac/Desktop/folder/jira-management/docs/tasks/prod-testing-compatibility')
owner = json.loads((folder / 'browser-ownership.json').read_text())
targets = {t['targetId'] for t in cdp('Target.getTargets')['targetInfos']}
if owner['targetId'] not in targets:
    (folder / 'browser-first-ownership.json').write_text(json.dumps(dict(owner, cleanup='Original target unavailable after shared connection disconnected; no URL-based cleanup attempted.'), indent=2))
    target = cdp('Target.createTarget', url='about:blank', newWindow=True, background=True)['targetId']
    owner = dict(task=owner['task'], targetId=target,
                 windowId=cdp('Browser.getWindowForTarget', targetId=target)['windowId'],
                 preexistingTargets=sorted(targets), closed=False)
    (folder / 'browser-ownership.json').write_text(json.dumps(owner, indent=2))
assert cdp('Browser.getWindowForTarget', targetId=owner['targetId'])['windowId'] == owner['windowId']
session = cdp('Target.attachToTarget', targetId=owner['targetId'], flatten=True)['sessionId']
_send({'meta': 'set_session', 'session_id': session, 'target_id': owner['targetId']})
owner.update(sessionId=session, daemon='jiraprodtesting20261104', daemonPid=_send({'meta': 'ping'})['pid'])
(folder / 'browser-ownership.json').write_text(json.dumps(owner, indent=2))
cdp('Runtime.enable')
cdp('Network.enable')
cdp('Page.addScriptToEvaluateOnNewDocument', source="window.__smokeErrors=[];window.addEventListener('error',e=>__smokeErrors.push(e.message));window.addEventListener('unhandledrejection',e=>__smokeErrors.push(String(e.reason)));")

def until(expression):
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        result = js(expression)
        if result:
            return result
        time.sleep(.15)
    raise AssertionError('Timed out: ' + expression)

def click_role(role, name):
    nodes = cdp('Accessibility.getFullAXTree')['nodes']
    matches = [n for n in nodes if not n.get('ignored') and n.get('role', {}).get('value') == role
               and n.get('name', {}).get('value') == name]
    boxes = []
    for node in matches:
        try:
            model = cdp('DOM.getBoxModel', backendNodeId=node['backendDOMNodeId'])['model']
            if model['width'] > 0 and model['height'] > 0:
                boxes.append(model['content'])
        except RuntimeError:
            pass
    assert len(boxes) == 1, (name, len(boxes))
    points = boxes[0]
    click_at_xy(sum(points[0::2])/4, sum(points[1::2])/4)

def click_button(name):
    click_role('button', name)

goto_url('http://127.0.0.1:18764/?jql=project%20%3D%20YOBO')
wait_for_load()
until("document.querySelectorAll('#t tbody tr').length === 2")
order = js("[...document.querySelector('#statusFilter').options].map(o=>o.value)")
assert order.index('Ready for Deploy') < order.index('Prod Testing') < order.index('Prod Tested')
assert js("APP.statusColors['Prod Testing']") == '#087e9b'
assert js("document.querySelector('#bulkstatus option[value=\"Prod Testing\"]') !== null")

click_button('New ticket')
until("!document.querySelector('#nt-status').disabled")
create_options = js("[...document.querySelector('#nt-status').options].map(o=>o.value)")
assert create_options.index('Ready for Deploy') < create_options.index('Prod Testing') < create_options.index('Prod Tested')
click_button('Close')

# Status badges are table content without an accessible button role; locate the owned row in the DOM.
point = js("(()=>{const r=document.querySelector('.rowsel[data-key=\"YOBO-7\"]').closest('tr').querySelector('.badge').getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()")
click_at_xy(*point)
until("document.querySelector('select.status-edit') !== null")
inline_options = js("[...document.querySelector('select.status-edit').options].map(o=>o.value)")
assert inline_options.index('Ready for Deploy') < inline_options.index('Prod Testing') < inline_options.index('Prod Tested')
# Select through the widget API because offscreen options are clipped in the background window.
js("document.querySelector('select.status-edit').tomselect.setValue('Prod Testing')")
until("document.querySelector('#cf-ok') !== null && document.querySelector('#cf-ok').offsetParent !== null")
click_button('Change')
until("document.querySelector('.rowsel[data-key=\"YOBO-7\"]').closest('tr').dataset.status === 'Prod Testing'")
assert js("getComputedStyle(document.querySelector('.rowsel[data-key=\"YOBO-7\"]').closest('tr').querySelector('.badge')).backgroundColor") == 'rgb(8, 126, 155)'
assert not js('window.__smokeErrors')
screenshot = capture_screenshot(str(folder / 'prod-testing-browser.png'))
state_result = js("fetch('/__test/state').then(r=>r.json())")
assert state_result['moves'] == ['Ready for Test', 'Under Testing', 'Ready for Deploy', 'Prod Testing']
assert state_result['assignments'] == []
main_errors = js('window.__smokeErrors')

goto_url('http://127.0.0.1:18764/workload')
wait_for_load()
until("document.body.innerText.includes('Prod Testing')")
assert not js('window.__smokeErrors')
workload_errors = js('window.__smokeErrors')

goto_url('http://127.0.0.1:18764/versions')
wait_for_load()
until("document.querySelector('.vp-card') !== null")
badge = js("_statusBadge('Prod Testing')")
assert '#087e9b' in badge and 'Prod Testing' in badge
assert not js('window.__smokeErrors')
version_errors = js('window.__smokeErrors')

results = {'passed': True, 'windowId': owner['windowId'], 'targetId': owner['targetId'],
           'pages': ['/', '/workload', '/versions'], 'filterOrder': order,
           'createOptions': create_options, 'inlineOptions': inline_options,
           'move': state_result, 'errors': {'main': main_errors, 'workload': workload_errors, 'versions': version_errors},
           'screenshot': screenshot}
(folder / 'browser-results.json').write_text(json.dumps(results, indent=2))
print(json.dumps(results))
