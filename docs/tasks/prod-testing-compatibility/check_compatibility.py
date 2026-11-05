"""Read-only compatibility investigation. All Jira calls are replaced locally."""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path('/Users/mac/Desktop/folder/jira-management')
sys.path.insert(0, str(ROOT))

import pytest
from app import jira_client as jc
from app import rendering
from tests import test_status_transitions as workflow
from tests import test_smoke as smoke

sequence = list(workflow.SEQUENCE)
if 'Prod Testing' not in sequence:
    sequence.insert(sequence.index('Prod Tested'), 'Prod Testing')
results = {}

with tempfile.TemporaryDirectory(prefix='jira-prod-testing-check-') as directory:
    for initial, target in [('Ready for Deploy', 'Prod Testing'),
                            ('Ready for Deploy', 'Prod Tested'),
                            ('Ready for Deploy', 'Pending Verification'),
                            ('Ready for Code Review', 'Prod Testing')]:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(workflow, 'SEQUENCE', sequence)
            state = workflow.fake_workflow(patch, Path(directory), initial=initial)
            result = jc.do_transition({'key': 'YOBO-7', 'status': target})
            results[initial + ' to ' + target] = dict(result, actualMoves=state['moves'])

    with pytest.MonkeyPatch.context() as patch:
        metadata = [{'name': 'Story', 'statuses': [{'name': s} for s in sequence]}]

        def read(path):
            if path.endswith('/statuses'):
                return metadata
            return smoke.fake_api_get(path)

        patch.setattr(jc, 'api_get', read)
        patch.setattr(jc, '_SCACHE', {'t': 0.0, 'list': None})
        context = rendering.build_context('project = YOBO', 200)
        results['metadata_and_rendering'] = {
            'projectStatuses': jc.project_status_names(),
            'createStatuses': jc.create_status_names('Story'),
            'filterHasProdTesting': 'value="Prod Testing"' in context['opts'],
            'bulkHasProdTesting': 'value="Prod Testing"' in context['bulk_status_opts'],
            'inlineHasProdTesting': 'Prod Testing' in context['status_colors'],
        }

assert results['Ready for Deploy to Prod Testing']['ok'] is True
assert results['Ready for Deploy to Prod Tested']['ok'] is True
assert results['Ready for Deploy to Prod Tested']['actualMoves'] == ['Prod Testing', 'Prod Tested']
assert results['Ready for Deploy to Pending Verification']['ok'] is True
assert results['Ready for Code Review to Prod Testing']['ok'] is True
assert results['metadata_and_rendering']['filterHasProdTesting']
assert results['metadata_and_rendering']['bulkHasProdTesting']
assert results['metadata_and_rendering']['inlineHasProdTesting']
order = results['metadata_and_rendering']['projectStatuses']
assert order.index('Ready for Deploy') < order.index('Prod Testing') < order.index('Prod Tested')
print(json.dumps(results, indent=2))
