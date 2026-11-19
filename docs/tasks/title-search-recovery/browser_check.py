"""Actual app checks in a new dedicated Chrome window, without live writes."""
import datetime
import json
from pathlib import Path
import subprocess
import time
from browser_harness.helpers import _send

folder = Path('/Users/mac/Desktop/folder/jira-management/docs/tasks/title-search-recovery')
base = 'http://127.0.0.1:18767'
query = 'WhatsApp agent cannot save content plans to Marketing Calendar'
if (folder / 'browser-ownership.json').exists():
    previous = json.loads((folder / 'browser-ownership.json').read_text())
    assert previous['closed']
    history_path = folder / 'browser-ownership-history.json'
    history = json.loads(history_path.read_text()) if history_path.exists() else []
    history_path.write_text(json.dumps(history + [previous], indent=2))
target = cdp('Target.createTarget', url='about:blank', newWindow=True, background=True)['targetId']
owner = {'task': 'Title search recovery desktop/mobile browser check', 'targetId': target,
         'windowId': cdp('Browser.getWindowForTarget', targetId=target)['windowId'],
         'createdAt': datetime.datetime.now(datetime.timezone.utc).isoformat(),
         'daemonName': 'jirasearch1111', 'daemonPid': _send({'meta': 'ping'})['pid'], 'closed': False}
owner['daemonProcess'] = subprocess.check_output(['ps', '-p', str(owner['daemonPid']), '-o', 'lstart=,command='], text=True).strip()
owner['daemonCwd'] = str(Path.cwd())
(folder / 'browser-ownership.json').write_text(json.dumps(owner, indent=2))
session = cdp('Target.attachToTarget', targetId=target, flatten=True)['sessionId']
_send({'meta': 'set_session', 'session_id': session, 'target_id': target})
cdp('Runtime.enable')
cdp('Network.enable')
cdp('Network.setBlockedURLs', urls=['https://fonts.googleapis.com/*', 'https://fonts.gstatic.com/*', 'https://jira.invalid/*'])
cdp('Page.addScriptToEvaluateOnNewDocument', source="window.__smokeErrors=[];window.addEventListener('error',e=>__smokeErrors.push(e.message));window.addEventListener('unhandledrejection',e=>__smokeErrors.push(String(e.reason)));")
print(json.dumps({'stage': 'created dedicated window', **owner}), flush=True)

def until(expression):
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        value = js('Boolean(' + expression + ')')
        if value:
            return value
        time.sleep(.1)
    raise AssertionError('Timed out: ' + expression)

def navigate():
    goto_url(base + '/?jql=project%20%3D%20YOBO')
    wait_for_load()
    until("document.querySelector('#gsearch') && window.globalSearch")

def mode(value):
    assert js("fetch('/__test/mode?value=" + value + "').then(r=>r.json())")['ok']

def reveal(selector):
    root = cdp('DOM.getDocument')['root']['nodeId']
    node = cdp('DOM.querySelector', nodeId=root, selector=selector)['nodeId']
    cdp('DOM.scrollIntoViewIfNeeded', nodeId=node)
    time.sleep(.15)
    # Mobile Chrome may use a layout viewport taller than its visual viewport.
    # Exercise native wheel scrolling rather than changing scroll positions in JS.
    top = js('document.querySelector(' + json.dumps(selector) + ').getBoundingClientRect().top')
    height = js('visualViewport.height')
    if top > height - 80:
        # Previous background native-scroll attempts timed out. Bring only this
        # exact task-owned test target forward, as required by browser-use.
        activate_tab(target)
        cdp('DOM.scrollIntoViewIfNeeded', nodeId=node)
        cdp('Input.dispatchMouseEvent', type='mouseWheel', x=5, y=height / 2,
            deltaX=0, deltaY=top - height / 2)
        time.sleep(.4)
    bounds = js("(()=>{const r=document.querySelector(" + json.dumps(selector) + ").getBoundingClientRect();return {top:r.top,bottom:r.bottom,left:r.left,right:r.right,width:visualViewport.width,height:visualViewport.height}})()")
    assert 0 <= bounds['top'] < bounds['height'] and 0 < bounds['bottom'] <= bounds['height'] + 1, bounds
    assert bounds['left'] >= 0 and bounds['right'] <= bounds['width'] + 1, bounds

def search(text, keyboard=False):
    js("document.querySelector('#gsearch').value=" + json.dumps(text))
    if keyboard:
        js("document.querySelector('#gsearch').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}))")
    else:
        js("document.querySelector('.gsbtn').click()")
    until("new URL(location.href).searchParams.get('search')===" + json.dumps(text))
    until("document.readyState==='complete' && !document.querySelector('#loadingOverlay.on')")
    until("document.querySelector('.search-feedback') || document.querySelector('.rowsel[data-key=\"YOBO-4065\"]')")

results = {'passed': False, 'scenarios': [], 'surface': 'Chrome desktop and mobile viewport emulation',
           'interaction': 'Actual DOM click and keyboard handlers; physical touch/device not verified'}
try:
    for mobile in (False, True):
        label = 'mobile' if mobile else 'desktop'
        cdp('Emulation.setDeviceMetricsOverride', width=390 if mobile else 1280, height=844 if mobile else 900, deviceScaleFactor=1, mobile=mobile)
        cdp('Emulation.setTouchEmulationEnabled', enabled=mobile)
        navigate()
        mode('normal')
        search(query, keyboard=True)
        until("document.querySelector('.search-feedback')?.textContent.includes('Similar titles')")
        assert js("document.querySelectorAll('#t tbody tr').length") == 1
        assert js("document.querySelector('#t tbody').textContent.includes('Saving WhatsApp content plans to Marketing Calendar requires manual entry')")
        assert js("document.querySelector('#gsearch').value") == query
        assert not js('window.__smokeErrors')
        feedback = js("(()=>{const r=document.querySelector('.search-feedback').getBoundingClientRect();return {x:r.x,right:r.right,width:visualViewport.width}})()")
        assert feedback['x'] >= 0 and feedback['right'] <= feedback['width'] + 1, feedback
        capture_screenshot(str(folder / (label + '-similar-titles.png')))
        if mobile:
            reveal('#t tbody td.summary')
            capture_screenshot(str(folder / 'mobile-result-title.png'))
        state = js("fetch('/__test/state').then(r=>r.json())")
        assert [r['kind'] for r in state['reads']] == ['strict', 'fallback'], state
        assert not state['writes']
        # Verify the existing issue destination without opening an external page.
        assert js("document.querySelector('#t tbody tr .key a').getAttribute('href')") == 'https://jira.invalid/browse/YOBO-4065'
        until("document.querySelector('#t tbody .desc-view')")
        js("document.querySelector('#t tbody .desc-view').click()")
        until("document.querySelector('#descModal').classList.contains('on')")
        until("document.querySelector('#desc-sum-view').textContent.includes('Saving WhatsApp')")
        js("closeDesc()")
        results['scenarios'].append({'surface': label, 'case': 'reported query, keyboard submission, relevant result and issue link', 'errors': js('window.__smokeErrors')})
        # The actual assignee picker/filter must keep excluding this result.
        js("document.querySelector('#asgfilter').tomselect.setValue('bob',true);applyFilters()")
        until("document.querySelector('.search-feedback')?.textContent.includes('No relevant tickets found')")
        assert js("document.querySelectorAll('#t tbody tr').length") == 0
        assert 'assignee = "bob"' in js('APP.jql')
        results['scenarios'].append({'surface': label, 'case': 'assignee filter retained during recovery'})
        navigate()
        mode('normal')
        search('YOBO-4065')
        until("document.querySelector('.rowsel[data-key=\"YOBO-4065\"]')")
        assert not js("document.querySelector('.search-feedback')")
        results['scenarios'].append({'surface': label, 'case': 'exact issue key unchanged'})
        mode('empty')
        search(query)
        until("document.querySelector('.search-feedback')?.textContent.includes('No relevant tickets found')")
        assert js("document.querySelectorAll('#t tbody tr').length") == 0
        mode('error')
        search(query)
        until("document.querySelector('.search-feedback')?.textContent.includes('Search could not finish')")
        assert js("document.querySelector('#gsearch').value") == query
        reveal('.search-feedback button')
        capture_screenshot(str(folder / (label + '-search-error.png')))
        mode('normal')
        js("document.querySelector('.search-feedback button').click()")
        until("document.querySelector('.search-feedback')?.textContent.includes('Similar titles')")
        assert js("document.querySelectorAll('#t tbody tr').length") == 1
        assert not js('window.__smokeErrors')
        results['scenarios'].append({'surface': label, 'case': 'empty state, error state and successful retry'})
        assert not js("fetch('/__test/state').then(r=>r.json())")['writes']
    results['passed'] = True
except Exception as exc:
    results['error'] = str(exc)
    try:
        capture_screenshot(str(folder / 'browser-failure.png'))
        results['runtimeErrors'] = js('window.__smokeErrors')
        results['layout'] = js("({innerWidth,innerHeight,scrollY,visual:{width:visualViewport.width,height:visualViewport.height},body:{height:getComputedStyle(document.body).height,overflow:getComputedStyle(document.body).overflowY},root:{scrollHeight:document.documentElement.scrollHeight,clientHeight:document.documentElement.clientHeight}})")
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
