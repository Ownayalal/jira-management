"""Offline reproduction of the reported forward-only restriction; no Jira writes."""
import json
import sys
from pathlib import Path
from unittest.mock import patch

root = Path('/Users/mac/Desktop/folder/jira-management')
sys.path.insert(0, str(root))
from app import jira_client as jc

menu = [{'id': str(i), 'to': {'name': name}}
        for i, name in enumerate(['Blocked', 'Cancelled', 'Done', 'New'])]

def read(path):
    if path.endswith('/transitions'):
        return {'transitions': menu}
    if path.endswith('?fields=status,assignee,updated'):
        return {'fields': {'status': {'name': 'Pending Verification'},
                           'assignee': {'name': 'lynn.li'}, 'updated': 'unchanged'}}
    if path.endswith('?fields=status'):
        return {'fields': {'status': {'name': 'Pending Verification'}}}
    raise AssertionError('Unexpected read: ' + path)

with patch.object(jc, 'api_get', read), patch.object(jc.SESSION, 'post') as write:
    result = jc.do_transition({'key': 'EXAMPLE-1', 'status': 'In Progress'})
    assert result['ok'] is False
    assert result['now'] == 'Pending Verification'
    assert 'no safe forward transition path' in result['error']
    write.assert_not_called()
    print(json.dumps(result, indent=2))
