"""Bounded recovery for searches submitted by the main ticket search form.

Only replace an entire, canonical generated search clause. Manual JQL has no
explicit search parameter and is always executed literally.
"""
import math
import re
import urllib.parse
from difflib import SequenceMatcher

from . import jira_client as jc

CANDIDATE_LIMIT = 200
STOP_WORDS = frozenset('a an and are as at be but by for from if in into is it no not of on or the to with'.split())
_QUOTED = r'"(?:[^"\\]|\\.)*"'
_VALUES = _QUOTED + r'(?:, ' + _QUOTED + r')*'
_COMPONENTS = r'component in \(' + _VALUES + r'\)'
_GENERATED_FILTER = re.compile(
    r'(?:fixVersion|assignee) = ' + _QUOTED
    + r'|(?:fixVersion|assignee|component) is EMPTY'
    + r'|(?:status|issuetype) in \(' + _VALUES + r'\)'
    + r'|status not in \("Done", "Cancelled"\)'
    + r'|' + _COMPONENTS
    + r'|\(component is EMPTY OR ' + _COMPONENTS + r'\)'
)


def text_term(value):
    # Keep this normalization aligned with _textSearchTerm in static/js/app.js.
    return re.sub(r'\s+', ' ', re.sub(r'[+\-&|!(){}\[\]^~*?:\\/"#]', ' ', value or '')).strip()


def text_tokens(value):
    return [word for word in text_term(value).split() if len(word) > 1 and word.casefold() not in STOP_WORDS]


def _field_clause(field, term):
    tokens = text_tokens(term)
    parts = []
    if tokens:
        parts.append('(' + ' AND '.join(f'{field} ~ "{word}*"' for word in tokens) + ')')
    if term:
        parts.append(f'{field} ~ "{term}"')
    return '(' + ' OR '.join(parts) + ')' if len(parts) > 1 else (parts[0] if parts else '')


def generated_clause(raw, include_description=False):
    """The complete text clause emitted by applyFilters, excluding key searches."""
    term = text_term(raw)
    wild = ' '.join(word + '*' for word in text_tokens(term))
    parts = []
    for field in (('summary', 'description') if include_description else ('summary',)):
        parts.append(_field_clause(field, term))
        if wild and wild != term:
            parts.append(f'{field} ~ "{wild}"')
    return '(' + ' OR '.join(parts) + ')' if len(parts) > 1 else parts[0]


def _top_level_parts(value):
    """Split generated top-level ANDs without touching quoted/parenthesized text."""
    parts, start, depth = [], 0, 0
    quoted = escaped = False
    for index, char in enumerate(value):
        if escaped:
            escaped = False
            continue
        if char == '\\' and quoted:
            escaped = True
            continue
        if char == '"':
            quoted = not quoted
        elif not quoted:
            if char == '(':
                depth += 1
            elif char == ')':
                depth -= 1
                if depth < 0:
                    return []
            elif depth == 0 and value.startswith(' AND ', index):
                parts.append(value[start:index])
                start = index + 5
    if quoted or depth:
        return []
    return parts + [value[start:]]


def recovery_query(jql, raw):
    if not raw or len(raw) > 2048 or re.fullmatch(r'(?:[A-Za-z][A-Za-z0-9]*-)?\d+\*?', raw.strip()):
        return None
    tokens = list(dict.fromkeys(word.casefold() for word in text_tokens(raw)))
    if not 2 <= len(tokens) <= 24:
        return None
    suffix = ' ORDER BY updated DESC'
    if not jql.endswith(suffix):
        return None
    parts = _top_level_parts(jql[:-len(suffix)])
    if len(parts) < 2 or parts[0] != 'project = YOBO':
        return None
    if any(not _GENERATED_FILTER.fullmatch(part) for part in parts[1:-1]):
        return None
    for include_description in (False, True):
        if parts[-1] != generated_clause(raw, include_description):
            continue
        fields = ('summary', 'description') if include_description else ('summary',)
        alternatives = [f'{field} ~ "{word}*"' for field in fields for word in tokens]
        # The prefix is copied intact, including every filter and its grouping.
        return ' AND '.join(parts[:-1] + ['(' + ' OR '.join(alternatives) + ')']) + suffix, tokens, include_description
    return None


def _words(value):
    return set(word.casefold() for word in re.findall(r'[^\W_]+', value or '') if len(word) > 1 and word.casefold() not in STOP_WORDS)


def rank_candidates(issues, raw, tokens, include_description=False):
    query_words = set(tokens)
    minimum = max(2, math.ceil(len(query_words) / 2))
    ranked, seen = [], set()
    for issue in issues:
        key = issue.get('key')
        if not key or key in seen:
            continue
        seen.add(key)
        fields = issue.get('fields') or {}
        title = fields.get('summary') or ''
        title_words = _words(title)
        title_common = len(query_words & title_words)
        description = fields.get('description')
        description_words = _words(description) if include_description and isinstance(description, str) else set()
        common = len(query_words & (title_words | description_words))
        if common < minimum:
            continue
        # Titles meeting the threshold outrank description-dependent matches.
        dice = 2 * title_common / max(1, len(query_words) + len(title_words))
        sequence = SequenceMatcher(None, text_term(raw).casefold(), text_term(title).casefold()).ratio()
        ranked.append(((title_common >= minimum, title_common, common, dice, sequence), issue))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return [issue for _, issue in ranked]


def search_issues(jql, maxr, raw=None):
    result = jc.jira_search(jql, maxr)
    if result.get('total', len(result.get('issues', []))) or result.get('issues'):
        return result
    recovery = recovery_query(jql, raw)
    if recovery is None:
        return result
    query, tokens, include_description = recovery
    fields = jc.LIST_FIELDS + (',description' if include_description else '')
    params = urllib.parse.urlencode({'jql': query, 'fields': fields, 'maxResults': CANDIDATE_LIMIT})
    candidates = jc.api_get('/rest/api/2/search?' + params)
    fetched = (candidates.get('issues') or [])[:CANDIDATE_LIMIT]
    ranked = rank_candidates(fetched, raw, tokens, include_description)
    return {
        'issues': ranked[:maxr], 'total': len(ranked),
        'recovery': {
            'used': True,
            'candidateCapped': candidates.get('total', len(fetched)) > len(fetched),
            'candidateLimit': CANDIDATE_LIMIT,
            'candidateCount': len(fetched),
            'includeDescription': include_description,
        },
    }
