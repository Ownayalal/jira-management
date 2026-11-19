"""Apply the approved task files only after all recorded checks pass."""
import hashlib
import json
from pathlib import Path
import subprocess

root = Path('/Users/mac/Desktop/folder/jira-management')
worktree = Path('/private/tmp/jira-management-backward-status-moves-20261106')
folder = Path(__file__).resolve().parent
baseline = '4bbd8fadbafb7ba52369f6565799f4419e4e4e2b'
assert json.loads((folder / 'browser-results.json').read_text())['passed'] is True
assert subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip() == baseline
files = ['README.md', 'app/jira_client.py', 'static/css/app.css', 'static/js/app.js',
         'tests/saved_views.test.cjs', 'tests/test_smoke.py', 'tests/test_backward_status_moves.py']
expected = {}
for name in files:
    if name == 'tests/test_backward_status_moves.py':
        assert not (root / name).exists(), 'Intervening file: ' + name
        expected[name] = None
    else:
        expected[name] = subprocess.check_output(['git', 'show', baseline + ':' + name], cwd=root)
        assert (root / name).read_bytes() == expected[name], 'Intervening change: ' + name

manifest = []
for name in files:
    if expected[name] is None:
        assert not (root / name).exists()
    else:
        assert (root / name).read_bytes() == expected[name]
    data = (worktree / name).read_bytes()
    (root / name).write_bytes(data)
    assert (root / name).read_bytes() == data
    manifest.append({'file': name, 'sha256': hashlib.sha256(data).hexdigest()})
(folder / 'applied-files.json').write_text(json.dumps({'baseline': baseline, 'files': manifest}, indent=2))
print(json.dumps({'appliedFiles': len(manifest), 'branchPreserved': 'main'}))
