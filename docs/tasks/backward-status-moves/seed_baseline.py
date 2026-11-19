"""Carry the approved committed app baseline into the fresh-develop worktree."""
import hashlib
import json
from pathlib import Path
import subprocess

root = Path('/Users/mac/Desktop/folder/jira-management')
worktree = Path('/private/tmp/jira-management-backward-status-moves-20261106')
baseline = '4bbd8fadbafb7ba52369f6565799f4419e4e4e2b'
develop = subprocess.check_output(['git', 'rev-parse', 'origin/develop'], cwd=root, text=True).strip()
assert subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=worktree, text=True).strip() == develop
files = subprocess.check_output(['git', 'diff', '--name-only', develop, baseline, '--', 'app', 'static', 'tests', 'README.md'], cwd=root, text=True).splitlines()
manifest = []
for name in files:
    contents = subprocess.check_output(['git', 'show', baseline + ':' + name], cwd=root)
    (worktree / name).write_bytes(contents)
    manifest.append({'file': name, 'sha256': hashlib.sha256(contents).hexdigest()})
(Path(__file__).resolve().parent / 'baseline.json').write_text(json.dumps({'develop': develop, 'baseline': baseline, 'files': manifest}, indent=2))
print(json.dumps({'develop': develop, 'baseline': baseline, 'seededFiles': len(files)}))
