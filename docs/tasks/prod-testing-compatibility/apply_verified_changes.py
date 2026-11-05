"""Apply only approved files after checking the original checkout has not changed."""
import hashlib
import json
from pathlib import Path
import subprocess

original = Path('/Users/mac/Desktop/folder/jira-management')
worktree = Path('/private/tmp/jira-management-prod-testing-20261104')
base = 'b2f0adec38dc07d20729bd08c34aea0007a1b1bd'
files = ['README.md', 'app/jira_client.py', 'app/templates/index.html',
         'static/js/app.js', 'static/js/versions.js', 'tests/saved_views.test.cjs',
         'tests/test_create_status.py', 'tests/test_smoke.py', 'tests/test_status_transitions.py']

assert subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=original, text=True).strip() == 'bf28a5ca47fa136e36e997bbd525c3e21f61aff1'
assert subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=worktree, text=True).strip() == base
for name in files:
    expected = subprocess.check_output(['git', 'show', base + ':' + name], cwd=original)
    assert (original / name).read_bytes() == expected, 'Intervening local change: ' + name

manifest = []
for name in files:
    contents = (worktree / name).read_bytes()
    (original / name).write_bytes(contents)
    assert (original / name).read_bytes() == contents
    manifest.append({'file': name, 'sha256': hashlib.sha256(contents).hexdigest()})

destination = original / 'docs/tasks/prod-testing-compatibility/applied-files.json'
destination.write_text(json.dumps({'base': base, 'files': manifest, 'branchPreserved': 'main'}, indent=2))
print(json.dumps({'appliedFiles': len(manifest), 'manifest': str(destination)}))
