"""Apply only the approved two-file delta after no-intervening-edit checks."""
import difflib
import hashlib
import json
from pathlib import Path
import subprocess

root = Path('/Users/mac/Desktop/folder/jira-management')
worktree = Path('/private/tmp/jira-management-compact-fix-version-20261130')
folder = Path(__file__).resolve().parent
assert json.loads((folder / 'browser-results.json').read_text())['passed'] is True
assert subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip() == '5992bd1e89768b1f97e7d60f242375e1995ed683'
baseline = json.loads((folder / 'baseline.json').read_text())
changed = []
for name, digest in baseline.items():
    assert hashlib.sha256((root / name).read_bytes()).hexdigest() == digest, 'Intervening edit: ' + name
    if hashlib.sha256((worktree / name).read_bytes()).hexdigest() != digest:
        changed.append(name)
assert set(changed) == {'static/css/app.css', 'app/templates/index.html'}, changed
index = root / '.git/index'
index_before = hashlib.sha256(index.read_bytes()).hexdigest()
patch, manifest = [], []
for name in changed:
    before = (root / name).read_text().splitlines(keepends=True)
    after = (worktree / name).read_text().splitlines(keepends=True)
    patch.extend(difflib.unified_diff(before, after, fromfile='a/' + name, tofile='b/' + name))
    data = (worktree / name).read_bytes()
    (root / name).write_bytes(data)
    assert (root / name).read_bytes() == data
    manifest.append({'file': name, 'sha256': hashlib.sha256(data).hexdigest()})
assert hashlib.sha256(index.read_bytes()).hexdigest() == index_before
(folder / 'task-diff.patch').write_text(''.join(patch))
(folder / 'applied-files.json').write_text(json.dumps({'files': manifest, 'indexPreserved': True}, indent=2))
print(json.dumps({'appliedFiles': len(changed), 'indexPreserved': True}))
