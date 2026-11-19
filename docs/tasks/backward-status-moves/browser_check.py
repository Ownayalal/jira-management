"""Actual app UI checks in one newly created, task-owned Chrome window."""
import datetime
import json
from pathlib import Path
import subprocess
import time
from browser_harness.helpers import _send

folder = Path('/Users/mac/Desktop/folder/jira-management/docs/tasks/backward-status-moves')
base = 'http://127.0.0.1:18766'
if (folder / 'browser-ownership.json').exists():
    previous = json.loads((folder / 'browser-ownership.json').read_text())
    if not previous['closed']:
        assert previous['targetId'] not in {t['targetId'] for t in cdp('Target.getTargets')['targetInfos']}, 'Previous target needs cleanup'
        previous.update(closed=True, cleanupReconciled='Target absence verified after asynchronous close')
        (folder / 'browser-ownership.json').write_text(json.dumps(previous, indent=2))
    history_path = folder / 'browser-ownership-history.json'
    history = json.loads(history_path.read_text()) if history_path.exists() else []
    history_path.write_text(json.dumps(history + [previous], indent=2))
target = cdp('Target.createTarget', url='about:blank', newWindow=True, background=True)['targetId']
owner = {'task': 'Backward status moves desktop/mobile smoke', 'targetId': target,
         'windowId': cdp('Browser.getWindowForTarget', targetId=target)['windowId'],
         'createdAt': datetime.datetime.now(datetime.timezone.utc).isoformat(),
         'daemonName': 'jiraback20261106', 'daemonPid': _send({'meta': 'ping'})['pid'],
         'cwd': str(Path.cwd()), 'closed': False}
owner['daemonProcess'] = subprocess.check_output(['ps', '-p', str(owner['daemonPid']), '-o', 'lstart=,command='], text=True).strip()
(folder / 'browser-ownership.json').write_text(json.dumps(owner, indent=2))
session = cdp('Target.attachToTarget', targetId=target, flatten=True)['sessionId']
_send({'meta': 'set_session', 'session_id': session, 'target_id': target})
cdp('Runtime.enable')
cdp('Network.enable')
cdp('Network.setBlockedURLs', urls=['https://fonts.googleapis.com/*', 'https://fonts.gstatic.com/*'])
cdp('Page.addScriptToEvaluateOnNewDocument', source="window.__smokeErrors=[];window.addEventListener('error',e=>__smokeErrors.push(e.message));window.addEventListener('unhandledrejection',e=>__smokeErrors.push(String(e.reason)));")
print(json.dumps({'stage': 'created dedicated test window', 'targetId': target, 'windowId': owner['windowId']}), flush=True)

def until(expression):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        value = js(expression)
        if value:
            return value
        time.sleep(.12)
    raise AssertionError('Timed out: ' + expression)

def point(expression):
    return js("(()=>{const e=" + expression + ";if(!e)throw Error('Missing control');const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2,width:r.width,height:r.height}})()")

def tap_at(p, mobile):
    viewport = js('({width:visualViewport.width,height:visualViewport.height})')
    assert 0 <= p['x'] < viewport['width'] and 0 <= p['y'] < viewport['height'], p
    if mobile:
        cdp('Input.synthesizeTapGesture', x=p['x'], y=p['y'], duration=100, gestureSourceType='touch')
    else:
        click_at_xy(p['x'], p['y'])

def tap(expression, mobile):
    tap_at(point(expression), mobile)

def navigate():
    goto_url(base + '/?jql=project%20%3D%20YOBO')
    wait_for_load()
    until("document.querySelectorAll('#t tbody tr').length===2")
    until("document.querySelector('.rowsel[data-key=\"YOBO-7\"]').closest('tr').querySelector('.badge')._stw===true")
    time.sleep(.2)

def reset(stop=None):
    value = json.dumps({'stopAt': stop})
    assert js("fetch('/__test/reset',{method:'POST',headers:{'Content-Type':'application/json'},body:" + json.dumps(value) + "}).then(r=>r.json())")['ok']
    navigate()

def select_destination(mobile):
    badge = "document.querySelector('.rowsel[data-key=\"YOBO-7\"]').closest('tr').querySelector('.badge')"
    root = cdp('DOM.getDocument')['root']['nodeId']
    node = cdp('DOM.querySelector', nodeId=root, selector='#t tr:has(.rowsel[data-key="YOBO-7"]) .badge')['nodeId']
    cdp('DOM.scrollIntoViewIfNeeded', nodeId=node)
    time.sleep(.2)
    viewport = js('({width:visualViewport.width,height:visualViewport.height})')
    p = point(badge)
    if mobile:
        assert p['height'] >= 44
        assert js("getComputedStyle(document.body).overflowY") == 'auto'
    # Exercise the actual DOM click/change handlers without depending on background-window input focus.
    js(badge + '.click()')
    until("document.querySelector('select.status-edit')!==null")
    until("document.querySelector('select.status-edit').tomselect.isOpen")
    js("document.querySelector('select.status-edit').tomselect.setValue('In Progress')")
    until("document.querySelector('#confirmModal').classList.contains('on')")
    time.sleep(.25)  # Wait for the existing scale-in animation before measuring touch targets.
    hint = js("document.querySelector('#cf-body').textContent")
    assert 'Blocked, then New if needed' in hint and 'assignee is preserved' in hint
    if mobile:
        bounds = js("(()=>{const e=document.querySelector('#confirmModal .modal'),r=e.getBoundingClientRect();return {x:r.x,right:r.right,y:r.y,bottom:r.bottom,overflow:e.scrollWidth>e.clientWidth+1}})()")
        assert bounds['x'] >= 0 and bounds['right'] <= js('visualViewport.width') + 1 and not bounds['overflow'], bounds
        # The existing pop animation scales the dialog by up to 2%; test its nominal target size.
        assert js("parseFloat(getComputedStyle(document.querySelector('#cf-ok')).minHeight)") >= 44
        assert point("document.querySelector('#cf-ok')")['height'] >= 43
    return hint

def state():
    return js("fetch('/__test/state').then(r=>r.json())")

results = {'passed': False, 'viewportVerification': 'Chrome emulation, not a physical device',
           'interactionMethod': 'Native DOM scroll, DOM clicks and select widget changes; physical touch gestures are not verified', 'scenarios': []}
try:
    for mobile in (False, True):
        cdp('Emulation.setDeviceMetricsOverride', width=390 if mobile else 1280,
            height=844 if mobile else 900, deviceScaleFactor=1, mobile=mobile)
        cdp('Emulation.setTouchEmulationEnabled', enabled=mobile)
        navigate()
        reset()
        label = 'mobile' if mobile else 'desktop'
        if mobile:
            print(json.dumps({'stage':'mobile layout','metrics':js("({innerWidth,innerHeight,viewport:{w:visualViewport.width,h:visualViewport.height,scale:visualViewport.scale,x:visualViewport.offsetLeft,y:visualViewport.offsetTop},bodyWidth:getComputedStyle(document.body).width,wrapWidth:getComputedStyle(document.querySelector('.wrap')).width,scrollHeight:document.documentElement.scrollHeight,clientWidth:document.documentElement.clientWidth,clientHeight:document.documentElement.clientHeight})")}),flush=True)
        select_destination(mobile)
        js("document.querySelector('#confirmModal .btn-ghost').click()")
        until("!document.querySelector('#confirmModal').classList.contains('on')")
        assert state()['attempts'] == []
        select_destination(mobile)
        screenshot = capture_screenshot(str(folder / (label + '-confirmation.png')))
        js("document.querySelector('#cf-ok').click()")
        until("document.querySelector('.rowsel[data-key=\"YOBO-7\"]').closest('tr').dataset.status==='In Progress'")
        moved = state()
        assert moved['moves'] == ['Blocked', 'New', 'Ready for Dev', 'Assigned', 'In Progress'], moved
        assert moved['assignee'] == 'original.user' and not moved['assignments']
        assert not js('window.__smokeErrors')
        results['scenarios'].append({'surface': label, 'cancelWrites': 0, 'move': moved['moves'],
                                    'assignee': moved['assignee'], 'errors': js('window.__smokeErrors'), 'screenshot': screenshot})
        print(json.dumps({'stage': label + ' cancel and move passed'}), flush=True)
    reset('New')
    select_destination(True)
    js("document.querySelector('#cf-ok').click()")
    until("document.querySelector('.rowsel[data-key=\"YOBO-7\"]').closest('tr').dataset.status==='New'")
    failed = state()
    assert failed['moves'] == ['Blocked', 'New'] and not failed['assignments']
    assert not js('window.__smokeErrors')
    until("document.querySelector('#toast .t.err')!==null")
    error_bounds = js("(()=>{const r=document.querySelector('#toast .t.err').getBoundingClientRect();return {x:r.x,right:r.right,y:r.y,bottom:r.bottom}})()")
    assert error_bounds['x'] >= 0 and error_bounds['right'] <= js('visualViewport.width') + 1
    assert error_bounds['y'] >= 0 and error_bounds['bottom'] <= js('visualViewport.height') + 1
    screenshot = capture_screenshot(str(folder / 'mobile-partial-failure.png'))
    results['scenarios'].append({'surface': 'mobile', 'case': 'partial failure', 'lastVerifiedStatus': failed['status'],
                                'move': failed['moves'], 'screenshot': screenshot})
    results['passed'] = True
except Exception as exc:
    results['error'] = str(exc)
    try:
        results['failureScreenshot'] = capture_screenshot(str(folder / 'browser-failure.png'))
        results['runtimeErrors'] = js('window.__smokeErrors')
        results['layout'] = js("({innerWidth,innerHeight,viewport:{w:visualViewport.width,h:visualViewport.height},scrollY,overflow:getComputedStyle(document.body).overflowY,header:getComputedStyle(document.querySelector('header')).position,documentHeight:document.documentElement.scrollHeight,tableScroll:document.querySelector('.wrap').scrollLeft})")
        results['overflowElements'] = js("[...document.body.querySelectorAll('*')].filter(e=>e.getClientRects().length&&!e.closest('.wrap')&&e.getBoundingClientRect().right>document.documentElement.clientWidth+2).slice(0,15).map(e=>({tag:e.tagName,id:e.id,class:e.className,right:e.getBoundingClientRect().right}))")
    except Exception:
        pass
    raise
finally:
    (folder / 'browser-results.json').write_text(json.dumps(results, indent=2))
    targets = {t['targetId']: t for t in cdp('Target.getTargets')['targetInfos']}
    if target in targets:
        assert cdp('Browser.getWindowForTarget', targetId=target)['windowId'] == owner['windowId']
        assert targets[target]['url'].startswith(base + '/') or targets[target]['url'] == 'about:blank'
        assert cdp('Target.closeTarget', targetId=target)['success']
    for _ in range(40):
        if target not in {t['targetId'] for t in cdp('Target.getTargets')['targetInfos']}:
            break
        time.sleep(.1)
    assert target not in {t['targetId'] for t in cdp('Target.getTargets')['targetInfos']}
    owner.update(closed=True, closedAt=datetime.datetime.now(datetime.timezone.utc).isoformat())
    (folder / 'browser-ownership.json').write_text(json.dumps(owner, indent=2))
    print(json.dumps(results), flush=True)
