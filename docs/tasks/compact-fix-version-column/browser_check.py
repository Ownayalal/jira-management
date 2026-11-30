"""Real layout regression and dropdown checks in one exact owned Chrome window."""
import datetime
import json
from pathlib import Path
import subprocess
import time
from browser_harness.helpers import _send

folder = Path('/Users/mac/Desktop/folder/jira-management/docs/tasks/compact-fix-version-column')
base = 'http://127.0.0.1:18768'
if (folder / 'browser-ownership.json').exists():
    previous = json.loads((folder / 'browser-ownership.json').read_text())
    assert previous['closed']
    history_path = folder / 'browser-ownership-history.json'
    history = json.loads(history_path.read_text()) if history_path.exists() else []
    history_path.write_text(json.dumps(history + [previous], indent=2))
target = cdp('Target.createTarget', url='about:blank', newWindow=True, background=True)['targetId']
owner = {'task': 'Compact fix-version column browser regression', 'targetId': target,
         'windowId': cdp('Browser.getWindowForTarget', targetId=target)['windowId'],
         'createdAt': datetime.datetime.now(datetime.timezone.utc).isoformat(),
         'daemonName': 'jirafixcol1130', 'daemonPid': _send({'meta': 'ping'})['pid'], 'closed': False}
owner['daemonProcess'] = subprocess.check_output(['ps', '-p', str(owner['daemonPid']), '-o', 'lstart=,command='], text=True).strip()
owner['cwd'] = str(Path.cwd())
(folder / 'browser-ownership.json').write_text(json.dumps(owner, indent=2))
session = cdp('Target.attachToTarget', targetId=target, flatten=True)['sessionId']
_send({'meta': 'set_session', 'session_id': session, 'target_id': target})
cdp('Runtime.enable')
cdp('Network.enable')
cdp('Network.setCacheDisabled', cacheDisabled=True)
cdp('Network.setBlockedURLs', urls=['https://fonts.googleapis.com/*', 'https://fonts.gstatic.com/*', 'https://jira.invalid/*'])
cdp('Page.addScriptToEvaluateOnNewDocument', source="window.__smokeErrors=[];window.addEventListener('error',e=>__smokeErrors.push(e.message));window.addEventListener('unhandledrejection',e=>__smokeErrors.push(String(e.reason)));")
print(json.dumps({'stage': 'created dedicated test window', **owner}), flush=True)

def until(expression):
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        if js('Boolean(' + expression + ')'):
            return
        time.sleep(.12)
    raise AssertionError('Timed out: ' + expression)

def layout():
    return js("""[...document.querySelectorAll('#t td.fixv')].slice(0,5).map(td=>{
      const text=td.querySelector('.curfix'),r=td.getBoundingClientRect(),control=td.querySelector('.ts-wrapper')||td.querySelector('select');
      return {width:r.width,text:text.textContent,textHeight:text.getBoundingClientRect().height,lineHeight:parseFloat(getComputedStyle(text).lineHeight),
              textOverflow:text.scrollWidth>text.clientWidth+1,cellOverflow:td.scrollWidth>td.clientWidth+1,controlWidth:control.getBoundingClientRect().width};
    })""")

def reveal(selector):
    root = cdp('DOM.getDocument')['root']['nodeId']
    node = cdp('DOM.querySelector', nodeId=root, selector=selector)['nodeId']
    cdp('DOM.scrollIntoViewIfNeeded', nodeId=node)
    time.sleep(.2)

def load(native=False):
    navigate = base + '/?jql=project%20%3D%20YOBO&max=1000'
    goto_url(navigate)
    wait_for_load()
    until("document.querySelectorAll('#t td.fixv').length>0 && typeof reorderCol==='function'")
    assert js("fetch('/__test/mode?native=" + ('true' if native else 'false') + "').then(r=>r.json())")['ok']
    goto_url(navigate)
    wait_for_load()
    until("document.querySelectorAll('#t td.fixv').length===" + ('301' if native else '5'))
    until("!!document.querySelector('.fixsel').tomselect===" + ('false' if native else 'true'))

results = {'passed': False, 'scenarios': [], 'verification': 'Actual responsive app with offline Jira, Chrome viewport emulation; no physical device or live writes'}
try:
    for mobile in (False, True):
        label = 'mobile' if mobile else 'desktop'
        cdp('Emulation.setDeviceMetricsOverride', width=390 if mobile else 1556, height=844 if mobile else 950, deviceScaleFactor=1, mobile=mobile)
        cdp('Emulation.setTouchEmulationEnabled', enabled=mobile)
        load()
        # Place the version column near the beginning so it remains reachable on mobile.
        js("(()=>{const heads=[...document.querySelectorAll('#t th')];reorderCol(heads.findIndex(h=>h.textContent.includes('Fix Version')),2)})()")
        measured = layout()
        results['scenarios'].append({'surface': label, 'mode': 'Tom Select', 'layout': measured})
        capture_screenshot(str(folder / (label + '-column.png')))
        assert all(185 <= r['width'] <= 215 for r in measured), 'Column should be about 200px: ' + json.dumps(measured)
        assert all(not r['textOverflow'] and not r['cellOverflow'] for r in measured), measured
        assert all(r['controlWidth'] <= 180 for r in measured), measured
        assert all(measured[i]['textHeight'] >= measured[i]['lineHeight'] * 1.9 for i in (1,2,3)), measured
        # Complete displayed text survives wrapping (including multiple and empty values).
        assert measured[0]['text'] == 'CRM 1.21' and 'Global Site 1.22' in measured[2]['text'] and measured[4]['text'] == '—'
        reveal('#t tbody tr:first-child td.fixv .ts-control')
        js("document.querySelector('.fixsel').tomselect.open()")
        until("document.querySelector('.fixsel').tomselect.isOpen")
        until("document.querySelector('.fixsel').tomselect.dropdown.getBoundingClientRect().width>0")
        dropdown = js("(()=>{const ts=document.querySelector('.fixsel').tomselect,r=ts.dropdown.getBoundingClientRect();return {width:r.width,left:r.left,right:r.right,viewport:visualViewport.width,options:Object.keys(ts.options).length}})()")
        assert dropdown['options'] >= 5 and dropdown['left'] >= 0 and dropdown['right'] <= dropdown['viewport']+1, dropdown
        js("document.querySelector('.fixsel').tomselect.close()")
        assert not js('window.__smokeErrors'), js('window.__smokeErrors')
        results['scenarios'][-1]['dropdown'] = dropdown
        load(native=True)
        measured = layout()
        assert all(185 <= r['width'] <= 215 and not r['textOverflow'] and r['controlWidth'] <= 180 for r in measured), measured
        assert not js('window.__smokeErrors')
        results['scenarios'].append({'surface': label, 'mode': 'native select (301 rows)', 'layout': measured})
        assert not js("fetch('/__test/state').then(r=>r.json())")['writes']
    results['passed'] = True
except Exception as exc:
    results['error'] = str(exc)
    try:
        results['runtimeErrors'] = js('window.__smokeErrors')
        capture_screenshot(str(folder / 'browser-failure.png'))
    except Exception:
        pass
    raise
finally:
    history_path = folder / 'browser-results-history.json'
    if (folder / 'browser-results.json').exists():
        history = json.loads(history_path.read_text()) if history_path.exists() else []
        history_path.write_text(json.dumps(history + [json.loads((folder / 'browser-results.json').read_text())], indent=2))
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
