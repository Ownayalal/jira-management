"""Preserve the approved current application baseline in the isolated worktree."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

root = Path('/Users/mac/Desktop/folder/jira-management')
worktree = Path('/private/tmp/jira-management-title-search-recovery-20261111')
folder = Path(__file__).resolve().parent
assert subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip() == '4bbd8fadbafb7ba52369f6565799f4419e4e4e2b'
assert subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=worktree, text=True).strip() == subprocess.check_output(['git', 'rev-parse', 'origin/develop'], cwd=root, text=True).strip()
names = subprocess.check_output(['git', 'ls-files', 'app', 'static', 'tests', 'README.md'], cwd=root, text=True).splitlines()
names.append('tests/test_backward_status_moves.py')
manifest = {}
for name in names:
    data = (root / name).read_bytes()
    target = worktree / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    manifest[name] = hashlib.sha256(data).hexdigest()
    if name in {'README.md', 'app/rendering.py', 'app/routes/views.py', 'app/jira_client.py', 'static/js/app.js', 'static/css/app.css', 'app/templates/index.html'}:
        saved = folder / 'baseline' / name
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_bytes(data)
(folder / 'baseline.json').write_text(json.dumps(manifest, indent=2))
plan = json.loads((folder / 'delivery-plan.json').read_text())
plan.update(status='implementing', approval='User: please proceed', carryCurrentApplicationBaseline=True)
(folder / 'delivery-plan.json').write_text(json.dumps(plan, indent=2) + '\n')
print(json.dumps({'seededFiles': len(names), 'priorChangesPreserved': True}))
