"""Carry the approved committed app baseline into the fresh-develop worktree."""
import hashlib
import json
from pathlib import Path
import subprocess

root = Path('/Users/mac/Desktop/folder/jira-management')
worktree = Path('/private/tmp/jira-management-compact-fix-version-20261130')
folder = Path(__file__).resolve().parent
head = '5992bd1e89768b1f97e7d60f242375e1995ed683'
assert subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip() == head
assert subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=worktree, text=True).strip() == subprocess.check_output(['git', 'rev-parse', 'origin/develop'], cwd=root, text=True).strip()
names = subprocess.check_output(['git', 'ls-files', 'app', 'static', 'tests', 'README.md'], cwd=root, text=True).splitlines()
manifest = {}
for name in names:
    data = subprocess.check_output(['git', 'show', head + ':' + name], cwd=root)
    assert (root / name).read_bytes() == data, 'Intervening edit: ' + name
    target = worktree / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    manifest[name] = hashlib.sha256(data).hexdigest()
    if name in ('static/css/app.css', 'app/templates/index.html'):
        saved = folder / 'baseline' / name
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_bytes(data)
(folder / 'baseline.json').write_text(json.dumps(manifest, indent=2))
plan = json.loads((folder / 'delivery-plan.json').read_text())
plan.update(status='implementing', approval='User: yes please', worktree=str(worktree), branch='fix/compact-fix-version-20261130')
(folder / 'delivery-plan.json').write_text(json.dumps(plan, indent=2) + '\n')
print(json.dumps({'seededFiles': len(names), 'baseline': head}))
