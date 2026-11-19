"""Apply only the approved task delta after browser and baseline checks."""
import difflib
import hashlib
import json
from pathlib import Path
import subprocess

root = Path('/Users/mac/Desktop/folder/jira-management')
worktree = Path('/private/tmp/jira-management-title-search-recovery-20261111')
folder = Path(__file__).resolve().parent
assert json.loads((folder / 'browser-results.json').read_text())['passed'] is True
assert subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip() == '4bbd8fadbafb7ba52369f6565799f4419e4e4e2b'
baseline = json.loads((folder / 'baseline.json').read_text())
changed = []
for name, digest in baseline.items():
    assert hashlib.sha256((root / name).read_bytes()).hexdigest() == digest, 'Intervening edit: ' + name
    if hashlib.sha256((worktree / name).read_bytes()).hexdigest() != digest:
        changed.append(name)
assert set(changed) == {'README.md', 'app/rendering.py', 'app/templates/index.html', 'static/css/app.css'}, changed
new = ['app/search.py', 'tests/test_search_recovery.py']
for name in new:
    assert not (root / name).exists(), 'Intervening new file: ' + name
files = changed + new
patch = []
for name in files:
    before = (root / name).read_text().splitlines(keepends=True) if name in baseline else []
    after = (worktree / name).read_text().splitlines(keepends=True)
    patch.extend(difflib.unified_diff(before, after, fromfile='a/' + name, tofile='b/' + name))
(folder / 'task-diff.patch').write_text(''.join(patch))
index = root / '.git/index'
index_before = hashlib.sha256(index.read_bytes()).hexdigest()
manifest = []
for name in files:
    data = (worktree / name).read_bytes()
    (root / name).write_bytes(data)
    assert (root / name).read_bytes() == data
    manifest.append({'file': name, 'sha256': hashlib.sha256(data).hexdigest()})
assert hashlib.sha256(index.read_bytes()).hexdigest() == index_before
(folder / 'applied-files.json').write_text(json.dumps({'files': manifest, 'indexPreserved': True}, indent=2))
print(json.dumps({'appliedFiles': len(files), 'indexPreserved': True, 'priorChangesPreserved': True}))
