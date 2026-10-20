"""Behavioral JavaScript regressions for saved filters, without live Jira access."""
from pathlib import Path
import shutil
import subprocess
import pytest


@pytest.mark.skipif(shutil.which('node') is None, reason='Node is required for frontend behavior tests')
def test_saved_view_behavior():
    root = Path(__file__).resolve().parent.parent
    result = subprocess.run(['node', '--test', 'tests/saved_views.test.cjs'], cwd=root,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
