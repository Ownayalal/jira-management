"""Safety net for the FastAPI migration.

Two kinds of checks, all offline (Jira is mocked):

1. PARITY — the new `app.rendering.build_context` produces byte-identical HTML
   fragments (rows, chips, option lists, banners) to the old monolith's
   `live_server.render`. This proves the extraction changed structure, not output.

2. SMOKE — the FastAPI app actually boots, renders the page, serves static files,
   wires the write endpoints, and 404s unknown paths.

Run:  .venv/bin/python -m pytest -q
"""
import os
import json
import re
import sys
import time
import urllib.parse

import pytest
import requests
from fastapi.testclient import TestClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import jira_client as jc
from app import rendering, db
from app.main import app
import app.main as app_main

PROJECT = jc.PROJECT

# ── fake Jira ───────────────────────────────────────────────────────────────
SEARCH_RESULT = {
    "total": 2,
    "issues": [
        {"key": "YOBO-1", "fields": {
            "summary": "First <b>issue</b> & test", "description": "some desc",
            "status": {"name": "In Progress"}, "priority": {"name": "2 - High"},
            "issuetype": {"name": "Story"},
            "assignee": {"displayName": "Alice A"}, "reporter": {"displayName": "Bob B"},
            "fixVersions": [{"name": "Merchant Portal 1.25"}],
            "components": [{"name": "API"}], "labels": ["urgent", "backend"],
            "issuelinks": [{"id": "10001", "type": {"name": "Blocks", "outward": "blocks", "inward": "is blocked by"},
                            "outwardIssue": {"key": "YOBO-9", "fields": {"summary": "Linked follow-up",
                                             "status": {"name": "New"}}}}],
            "resolution": None, "created": "2026-07-01T10:00:00.000+0000",
            "updated": "2026-07-02T11:30:00.000+0000", "duedate": None}},
        {"key": "YOBO-2", "fields": {
            "summary": "Second", "description": "",
            "status": {"name": "Done"}, "priority": None,
            "issuetype": {"name": "Bug"},
            "assignee": None, "reporter": {"displayName": "Carol C"},
            "fixVersions": [], "components": [], "labels": [],
            "resolution": {"name": "Fixed"}, "created": "2026-06-01T09:00:00.000+0000",
            "updated": "2026-06-05T09:00:00.000+0000", "duedate": "2026-08-01"}},
    ],
}
VERSIONS = [
    {"name": "Merchant Portal 1.25", "archived": False, "released": False},
    {"name": "Merchant Portal 1.24", "archived": False, "released": True},
    {"name": "Web App 2.0", "archived": False, "released": False},
    {"name": "Old Thing 0.1", "archived": True, "released": True},
]
COMPONENTS = [{"name": "API"}, {"name": "UI"}]
USERS = [{"name": "alice", "displayName": "Alice A"}, {"name": "bob", "displayName": "Bob B"}]
PROJECT_META = {"issueTypes": [{"name": "Story", "subtask": False},
                               {"name": "Bug", "subtask": False},
                               {"name": "Sub-task", "subtask": True}]}
PROJECT_STATUSES = [
    {"name": "Story", "statuses": [{"name": "New"}, {"name": "In Progress"}, {"name": "Ready for UAT"}, {"name": "Done"}]},
    {"name": "Bug", "statuses": [{"name": "New"}, {"name": "Blocked"}, {"name": "Ready for UAT"}, {"name": "Cancelled"}]},
]


def fake_api_get(path):
    if "/search?" in path:
        return SEARCH_RESULT
    if path.endswith("/versions"):
        return VERSIONS
    if path.endswith("/components"):
        return COMPONENTS
    if "/user/assignable/search" in path:
        return USERS
    if path == f"/rest/api/2/project/{PROJECT}":
        return PROJECT_META
    if path == f"/rest/api/2/project/{PROJECT}/statuses":
        return PROJECT_STATUSES
    raise AssertionError(f"unexpected api_get path: {path}")


def _clear_caches(mod):
    for name in ("_VCACHE", "_AVCACHE", "_AVMCACHE", "_AVOCACHE", "_CCACHE", "_UCACHE", "_TCACHE", "_AUCACHE", "_FCACHE", "_SCACHE"):
        c = getattr(mod, name, None)
        if c is not None:
            c["t"] = 0.0
            for k in ("html", "list"):
                if k in c:
                    c[k] = None


@pytest.fixture(autouse=True)
def mock_jira(monkeypatch):
    """Route every Jira read through fake_api_get; keep the app from doing real I/O."""
    monkeypatch.setattr(jc, "api_get", fake_api_get)
    monkeypatch.setattr(jc, "warm_caches", lambda *a, **k: None)
    _clear_caches(jc)
    yield
    _clear_caches(jc)


# ── PARITY ──────────────────────────────────────────────────────────────────
# NOTE: the version dropdowns (create + edit) were extended to include RELEASED versions across all
# products, grouped by released-state then component — so "create_ver_opts", "vopts", and the "rows"
# fragment (which embeds the per-row fix-version <select> built from vopts) intentionally diverge
# from live_server's unreleased-Merchant-Portal-only lists. View/reset links also intentionally clear
# persisted filter state now, so qvbtns/clear_cta are covered by smoke assertions instead of parity.
FRAGMENT_KEYS = ["chips", "opts", "maxopts",
                 "comp_filter_opts", "comp_opts", "user_opts", "type_opts",
                 "errbanner", "countinfo"]


def _load_monolith():
    try:
        import live_server  # noqa
    except Exception:
        return None
    return live_server


@pytest.mark.parametrize("jql,maxr", [
    ("project = YOBO ORDER BY created DESC", 200),
    ('project = YOBO AND fixVersion = "Merchant Portal 1.25" ORDER BY key', 500),
])
def test_fragments_match_monolith(monkeypatch, jql, maxr):
    ls = _load_monolith()
    if ls is None:
        pytest.skip("live_server monolith not importable")
    # point the monolith at the same fake and clear its caches
    monkeypatch.setattr(ls, "api_get", fake_api_get)
    _clear_caches(ls)

    old_html = ls.render(jql, maxr)
    ctx = rendering.build_context(jql, maxr)

    for key in FRAGMENT_KEYS:
        frag = ctx[key]
        if frag:  # non-empty fragments must appear verbatim in the monolith's HTML
            assert frag in old_html, f"fragment '{key}' diverged from monolith"


def test_generated_jql_prefills_full_search_phrase(monkeypatch):
    monkeypatch.setattr(jc, "api_get", fake_api_get)
    _clear_caches(jc)
    jql = (
        'project = YOBO AND ((summary ~ "facebook*" AND summary ~ "connector*" '
        'AND summary ~ "access*" AND summary ~ "scope*" AND summary ~ "should*" '
        'AND summary ~ "hardcoded*") OR summary ~ "facebook connector access scope should not be hardcoded") '
        'ORDER BY updated DESC'
    )

    ctx = rendering.build_context(jql, 200)

    assert ctx["gsearch_val"] == "facebook connector access scope should not be hardcoded"


def test_explicit_search_param_controls_prefill(monkeypatch):
    monkeypatch.setattr(jc, "api_get", fake_api_get)
    _clear_caches(jc)

    r = client.get('/?jql=project%20%3D%20YOBO%20AND%20summary%20~%20%22facebook*%22&search=facebook*')

    assert r.status_code == 200
    assert 'id="gsearch" type="search" value="facebook*"' in r.text


def test_helpers_match_monolith():
    ls = _load_monolith()
    if ls is None:
        pytest.skip("live_server monolith not importable")
    samples = ["a<b>&\"'", None, "plain"]
    for s in samples:
        assert jc.esc(s) == ls.esc(s)
    for s in ["2026-07-01T10:00:00.000+0000", "", "garbage"]:
        assert jc.fmt_dt(s) == ls.fmt_dt(s)
    for s in ["Merchant Portal 1.24", "Web App 2.0", "x"]:
        assert jc._vkey(s) == ls._vkey(s)


# ── SMOKE ───────────────────────────────────────────────────────────────────
client = TestClient(app)


def test_homepage_renders():
    r = client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    body = r.text
    assert '<table id="t"' in body
    assert '/static/css/app.css' in body
    assert '/static/js/app.js' in body
    assert 'window.APP=' in body
    assert 'YOBO-1' in body and 'YOBO-2' in body
    assert '<th>Linked</th>' in body
    assert 'YOBO-9' in body
    assert 'blocks' in body
    # scalar auto-escaping is active (Jinja), page is not blank
    assert 'Create ticket' in body
    assert 'Paste list' in body
    assert 'id="desc-copy-summary"' in body
    assert 'Copy summary + link' in body
    assert 'id="desc-activity"' in body
    assert 'class="modal modal-detail"' in body
    assert 'Hide done/cancelled' in body
    assert 'desc-placeholder' in body
    assert 'Progress list' in body
    assert 'id="sl-copy-footer"' in body
    assert 'Sync versions' in body
    assert 'Sync components' in body
    assert 'onclick="clearSavedFilterState();showLoading()"' in body
    assert '<a class="savebtn" href="/versions"><i data-lucide="tag"></i>Versions</a>' in body
    assert '<button type="button" class="savebtn" onclick="openComponents()"><i data-lucide="box"></i>Components</button>' in body
    assert 'id="componentsModal"' in body
    assert 'id="nc-name"' in body
    assert 'id="comp-list"' in body
    assert 'id="desc-open-tab"' in body
    assert '<div id="summaryLookupModal" class="modal-bg">' in body
    assert 'id="summaryLookupModal" class="modal-bg" onclick=' not in body
    assert 'id="nt-link-type"' in body
    assert 'id="nt-link-target"' in body
    assert 'id="nt-link-list"' in body
    assert '<option value="Blocked">Blocked</option>' in body
    assert '["Blocked", "#c0173e"]' in body
    assert 'id="bulkreporter"' in body
    assert 'onclick="bulkReporter()"' in body
    assert 'id="bulkpriority"' in body
    assert 'onclick="bulkPriority()"' in body
    assert 'id="nt-pri"' in body
    assert '— default —' in body
    assert 'data-released="1"' in body
    assert 'id="reporterOptions"' in body
    assert 'class="reporter"' in body
    assert "AI Status" not in body
    assert "aifilter" not in body
    assert "data-aistatus" not in body
    assert '<tbody aria-live="polite" aria-busy="false">' in body


def test_max_is_clamped():
    r = client.get("/?max=999999")
    assert r.status_code == 200
    assert 'value="1000" selected' in r.text  # clamped to the max option


def test_status_filter_preselects_explicit_status_jql():
    ctx = rendering.build_context('project = YOBO AND status = "In Progress" ORDER BY updated DESC', 200)

    assert '<option value="In Progress" selected>In Progress (1)</option>' in ctx["opts"]
    assert '<option value="Done" selected>' not in ctx["opts"]
    assert '<option value="Ready for UAT">Ready for UAT (0)</option>' in ctx["opts"]
    assert '<option value="Ready for UAT">Ready for UAT</option>' in ctx["bulk_status_opts"]


def test_status_lists_follow_workflow_order(monkeypatch):
    def search_with_unordered_statuses(jql, maxr=200):
        issues = []
        for i, status in enumerate(["Assigned", "New", "Done", "Custom QA"], start=1):
            issue = {
                "key": f"YOBO-{i}",
                "fields": {
                    **SEARCH_RESULT["issues"][0]["fields"],
                    "summary": f"{status} issue",
                    "status": {"name": status},
                    "fixVersions": [],
                    "components": [],
                    "labels": [],
                    "issuelinks": [],
                },
            }
            issues.append(issue)
        return {"total": len(issues), "issues": issues}

    monkeypatch.setattr(jc, "jira_search", search_with_unordered_statuses)

    ctx = rendering.build_context("project = YOBO ORDER BY created DESC", 200)

    assert ctx["opts"].index('value="New"') < ctx["opts"].index('value="Assigned"')
    assert ctx["opts"].index('value="Assigned"') < ctx["opts"].index('value="Done"')
    assert ctx["opts"].index('value="Done"') < ctx["opts"].index('value="Custom QA"')
    assert ctx["chips"].index(">New <b>1</b>") < ctx["chips"].index(">Assigned <b>1</b>")
    assert ctx["chips"].index(">Assigned <b>1</b>") < ctx["chips"].index(">Done <b>1</b>")
    assert ctx["chips"].index(">Done <b>1</b>") < ctx["chips"].index(">Custom QA <b>1</b>")


def test_prod_testing_order_and_color_across_status_controls(monkeypatch):
    production = ["Ready for Deploy", "Prod Testing", "Prod Tested"]
    metadata = [{"name": "Story", "statuses": [{"name": s} for s in reversed(production)]}]
    read = jc.api_get
    monkeypatch.setattr(jc, "api_get", lambda path: metadata if path.endswith('/statuses') else read(path))
    context = rendering.build_context('project = YOBO AND status = "Prod Testing"', 200)
    assert jc.project_status_names() == production
    assert jc.create_status_names('Story') == production
    assert context['status_colors']['Prod Testing'] == '#087e9b'
    for field in ('opts', 'bulk_status_opts'):
        assert context[field].index('value="Ready for Deploy"') < context[field].index('value="Prod Testing"')
        assert context[field].index('value="Prod Testing"') < context[field].index('value="Prod Tested"')
    assert '<option value="Prod Testing" selected>' in context['opts']


def test_page_preserves_status_order_for_inline_editor():
    response = client.get('/?jql=project%20%3D%20YOBO')
    assert response.status_code == 200
    encoded = re.search(r'statusColors: Object.fromEntries\((\[.*?\])\), typeIcons:', response.text)
    assert encoded is not None
    pairs = json.loads(encoded.group(1))
    statuses = [name for name, color in pairs]
    assert statuses.index('Ready for Deploy') < statuses.index('Prod Testing') < statuses.index('Prod Tested')
    assert dict(pairs)['Prod Testing'] == '#087e9b'


def test_static_css_served():
    r = client.get("/static/css/app.css")
    assert r.status_code == 200
    assert "text/css" in r.headers["content-type"]
    assert ":root" in r.text
    assert "body:has(#t){height:100dvh;overflow:hidden}" in r.text
    assert "position:sticky;top:0;z-index:40" in r.text
    assert "#toast" in r.text and "z-index:1000" in r.text
    assert "select.lnk-type" in r.text
    assert ".ts-wrapper.lnk-type" in r.text
    assert ".lnk-add .ts-wrapper.lnk-type" in r.text
    assert ".modal-detail" in r.text
    assert ".fld input[type=text],.fld textarea,.fld select" in r.text
    assert "appearance:none" in r.text
    assert ".modal .ts-wrapper.modal-select-ts .ts-control" in r.text
    assert ".act-change{display:flex" in r.text
    assert 'grid-template-areas:"title issue date start hours minutes add"' in r.text
    assert ".tempo-add-comment{grid-area:comment}" in r.text
    assert ".tempo-field textarea" in r.text
    assert ".tempo-add-btn" in r.text
    assert ".tempo-edit-btn" in r.text
    assert ".tempo-duration-edit" in r.text
    assert ".comp-add" in r.text
    assert ".comp-row" in r.text
    assert ".save-view-dialog" in r.text
    assert ".save-view-primary" in r.text
    assert "td.reporter.rep-edit" in r.text
    assert ".ticket-skeleton .skel-line" in r.text
    assert "@keyframes ticket-skeleton" in r.text
    assert "body.ticket-list-loading-active #loadingOverlay.on{display:none}" in r.text
    assert "--ticket-list-top:0px" in r.text
    assert "--ticket-list-gap:8px" in r.text
    assert "overscroll-behavior:contain" in r.text
    assert "height:max(260px,calc(100dvh - var(--ticket-list-top) - var(--ticket-list-gap)))" in r.text
    assert "max-height:none" in r.text
    assert "#t thead{position:sticky;top:0;z-index:4}" in r.text
    assert "#t{margin-top:0;overflow:visible}" in r.text
    assert ".ts-dropdown.ts-drop-up" in r.text
    assert ".desc-table-wrap" in r.text
    assert ".desc-table th,.desc-table td" in r.text
    assert ".ver-rel-tag" in r.text
    assert ".cmt-mention-menu" in r.text
    assert ".cmt-mention-option" in r.text


def test_static_js_served():
    r = client.get("/static/js/app.js")
    assert r.status_code == 200
    assert "const rows=" in r.text
    assert "noteDescModalClosed" in r.text
    assert "visibleCheckedRows" in r.text
    assert "function updateStickyTableHeaderOffset" in r.text
    assert "function scheduleStickyTableHeaderOffset" in r.text
    assert "function fitTomSelectDropdown" in r.text
    assert "function openInlineTomSelect" in r.text
    assert "function attachRowTomSelect" in r.text
    assert "ts.dropdown.classList.toggle('ts-drop-up',up)" in r.text
    assert "ts.dropdown_content.style.maxHeight=h+'px'" in r.text
    assert "openInlineTomSelect(ts)" in r.text
    assert "attachRowTomSelect(ts)" in r.text
    assert "document.querySelector('.wrap')" in r.text
    assert "setupStickyTableHeader();" in r.text
    assert "initBulkSelects" in r.text
    assert "runProgressList" in r.text
    assert "_groupResolvedByStatus" in r.text
    assert "setLookupCopy" in r.text
    assert "syncVersionOptions" in r.text
    assert "syncComponentOptions" in r.text
    assert "save-view-dialog" in r.text
    assert "Save view" in r.text
    assert "openComponents" in r.text
    assert "createComponent" in r.text
    assert "/api/create-component" in r.text
    assert "/api/components" in r.text
    assert "jqlHasOpenOnly" in r.text
    assert "jqlHasStatusClause" in r.text
    assert "clearSavedFilterState" in r.text
    assert "localStorage.getItem('jiraOpenOnly')" in r.text
    assert "const hasStatus=jqlHasStatusClause();" in r.text
    assert "noPersist:explicitQuery||hasStatus" in r.text
    assert "if(_openOnly&&!inJql&&!hasStatus){applyFilters();return;}" not in r.text
    assert 'status not in ("Done", "Cancelled")' in r.text
    assert "fixVersion is EMPTY" in r.text
    assert "const noComponent=comps.includes('__NONE__')" in r.text
    assert "component is EMPTY" in r.text
    assert "reloadAfterCreate" in r.text
    assert "_crNeedsReload" in r.text
    assert "function _textSearchTerm" in r.text
    assert "function searchIssueKey" in r.text
    assert "function isExplicitIssueKeySearch" in r.text
    assert "function searchTextTerm" in r.text
    assert r"\d+\*)$" in r.text
    assert '"2983*"' in r.text
    assert '"2983" searches text plus YOBO-2983' in r.text
    assert "return m?'YOBO-'+m[1]:''" in r.text
    assert "const localIdKey=searchIssueKey(rawSearch)" in r.text
    assert "const explicitIdSearch=isExplicitIssueKeySearch(rawSearch)" in r.text
    assert "'&search='+encodeURIComponent(rawSearch)" in r.text
    assert "if(explicitIdSearch)return ''" in r.text
    assert 'project = YOBO AND key = "\'+_idKey+\'" ORDER BY updated DESC' in r.text
    assert "_idKey=searchIssueKey(raw)" in r.text
    assert "function bulkReporter" in r.text
    assert "function bulkPriority" in r.text
    assert "function addReporterEditors" in r.text
    assert "/api/reporter" in r.text
    assert "/api/priority" in r.text
    assert "inst['#nt-pri']" in r.text
    assert "priority:priority" in r.text
    assert "statuses.map(jqlValue)" in r.text
    assert "types.map(jqlValue)" in r.text
    assert "comps.map(jqlValue)" in r.text
    assert '"status in (\'+statuses.map(v=>\'"\'+_q(v)+\'"\')' not in r.text
    assert "function uploadFilesForIssue" in r.text
    assert "function uploadFailureMsg" in r.text
    assert "Jira returned')!==0" in r.text
    assert "headers['X-File-Type']=f.type" in r.text
    assert "f.size>25*1024*1024" in r.text
    assert "uploadErrors.join(' · ')" in r.text
    assert "aifilter" not in r.text
    assert "data.aistatus" not in r.text
    assert "summary-lookup-table" in r.text
    assert "openDescEditTab" in r.text
    assert "const _JIRA_TEXT_STOP_WORDS=new Set" in r.text
    assert "function _textSearchTokens" in r.text
    assert "function _textSearchWildcardTerm" in r.text
    assert "function _textSearchClause" in r.text
    assert 'field+\' ~ "\'+_q(w)+\'*"\'' in r.text
    assert "_textSearchClause('summary',term)" in r.text
    assert 'summary ~ "\'+wild+\'"' in r.text
    assert "_textSearchClause('description',term)" in r.text
    assert 'description ~ "\'+wild+\'"' in r.text
    assert "ticketEdit:" in r.text
    assert "function parseJiraTableRow" in r.text
    assert "desc-table-wrap" in r.text
    assert "function initModalSelect" in r.text
    assert "ts.wrapper.classList.add('modal-select-ts')" in r.text
    assert "modalTSinit" not in r.text
    assert "function setupNewLinks" in r.text
    assert "function addNewLink" in r.text
    assert "if(window.TomSelect&&!st.tomselect)mkTS(st,{dropdownParent:'body'});" in r.text
    assert "st.tomselect?st.tomselect.getValue():st.value" in r.text
    assert "/api/link-issue" in r.text
    assert "link(s) created" in r.text
    assert "keep it available while description edits are open" in r.text
    assert "function inlineWithoutLists" in r.text
    assert "function nestedLists" in r.text
    assert "Browsers can produce orphan nested lists" in r.text
    assert "Description conversion failed" in r.text
    assert "Clear description?" in r.text
    assert "_descEditInitialWiki=rteToWiki(rte)" in r.text
    assert "const descChanged=val!==initialWiki" in r.text
    assert "changed.join(' + ')" in r.text
    assert "function _lookupCandidateCard" in r.text
    assert "lookup-candidate-grid" in r.text
    assert "lookup-ambiguous-detail" in r.text
    assert "function renderActivity" in r.text
    assert "desc-activity" in r.text
    assert "function setupCommentMentions" in r.text
    assert "function commentMentionUsers" in r.text
    assert "function insertCommentMention" in r.text
    assert "[~'+user.id+']" in r.text
    assert "function ensureRequiredStatuses" in r.text
    assert '"Blocked":"#c0173e"' in r.text
    assert "function statusTransitionHint" in r.text
    assert "reset through Blocked automatically" in r.text
    assert "function statusConfirmTitle" in r.text
    assert "Move '+key+' to Done?" in r.text
    assert "Forward moves never reset through New, Blocked, or Cancelled" in r.text
    assert "function versionTsOptions" in r.text
    assert "lockOptgroupOrder:true" in r.text
    assert "ver-rel-tag" in r.text
    assert "data.released||data['data-released']" in r.text
    assert "function applyRowStatus" in r.text
    assert "function statusSortIndex" in r.text
    assert "dataset.status" in r.text
    assert "sortCellValue" in r.text
    assert "function showTicketListSkeleton" in r.text
    assert "ticket-list-loading" in r.text
    assert "Loading tickets..." in r.text
    assert "Could not rebuild select widget" in r.text


def test_workload_unassigned_status_chip_links_to_exact_jql(monkeypatch):
    monkeypatch.setattr(jc, "workload_data", lambda include_closed=False: [{
        "name": "__UNASSIGNED__",
        "display": "Unassigned",
        "total": 6,
        "statuses": {"In Progress": 6},
    }])

    r = client.get("/workload")

    assert r.status_code == 200
    hrefs = re.findall(r'href="([^"]+)"', r.text)
    chip = next(h for h in hrefs if "status%20%3D%20%22In%20Progress%22" in h)
    qs = urllib.parse.parse_qs(urllib.parse.urlsplit(chip).query)
    assert qs["jql"][0] == 'project = YOBO AND assignee is EMPTY AND status = "In Progress" ORDER BY updated DESC'


def test_ticket_edit_page_renders():
    r = client.get("/ticket/yobo-1/edit")
    assert r.status_code == 200
    body = r.text
    assert "YOBO-1" in body
    assert "/static/css/app.css" in body
    assert "/static/js/ticket_edit.js" in body
    assert 'id="te-summary"' in body
    assert 'id="te-desc"' in body


def test_ticket_edit_js_served():
    r = client.get("/static/js/ticket_edit.js")
    assert r.status_code == 200
    assert "loadTicketEdit" in r.text
    assert "/api/description" in r.text
    assert "/api/summary" in r.text
    assert "/api/attach" in r.text
    assert "function teUploadFiles" in r.text
    assert "function teUploadFailureMsg" in r.text
    assert "Jira returned')!==0" in r.text
    assert "headers['X-File-Type']=f.type" in r.text
    assert "f.size>25*1024*1024" in r.text
    assert "uploadNotes.join(' · ')" in r.text
    assert "teLoadCached" in r.text
    assert "Jira returned an empty description" in r.text


def test_versions_page_selects_use_tomselect():
    r = client.get("/versions")
    assert r.status_code == 200
    body = r.text
    assert "/static/vendor/tom-select.complete.min.js" in body
    assert 'id="vprod"' in body
    assert 'id="vstatus"' in body
    assert 'onclick="openBulkCreate()"' in body
    assert 'id="vbulkModal"' in body
    assert 'id="vb-names"' in body
    assert 'id="vb-save" onclick="saveBulkCreate()"' in body


def test_versions_js_initializes_tomselect_dropdowns():
    r = client.get("/static/js/versions.js")
    assert r.status_code == 200
    assert "function initVersionSelects" in r.text
    assert "new TomSelect" in r.text
    assert "function initMoveSelect" in r.text
    assert "function selectVal" in r.text
    assert "function openBulkCreate" in r.text
    assert "function saveBulkCreate" in r.text
    assert "/api/create-versions-bulk" in r.text


def test_tempo_page_renders_without_fetching_jira():
    r = client.get("/tempo")
    assert r.status_code == 200
    body = r.text
    assert "Tempo" in body
    assert 'id="tempo-from"' in body
    assert 'id="tempo-add-issue"' in body
    assert 'id="tempo-issue-suggest"' in body
    assert 'id="tempo-issue-status"' in body
    assert 'id="tempo-add-hours"' in body
    assert 'id="tempo-add-minutes"' in body
    assert '<textarea id="tempo-add-comment"' in body
    assert 'class="tempo-add-btn"' in body
    assert 'id="tempo-results"' in body
    assert "<th>Actions</th>" in body
    assert "/static/js/tempo.js" in body
    assert "⏱️" in body
    assert 'id="tempo-add-date" type="date">' in body
    assert 'value="2026-08-05"' not in body
    assert "Move Selected Date Range" not in body
    assert 'id="tempo-move-btn"' not in body


def test_tempo_js_served():
    r = client.get("/static/js/tempo.js")
    assert r.status_code == 200
    assert "loadTempo" in r.text
    assert "addTempo" in r.text
    assert "startTempoEdit" in r.text
    assert "saveTempoEdit" in r.text
    assert "tempo-edit-btn" in r.text
    assert "method:'PUT'" in r.text
    assert "minutes" in r.text
    assert "validateTempoIssue" in r.text
    assert "/api/tempo-worklogs" in r.text
    assert "/api/tempo-worklog" in r.text
    assert "/api/issue-exists/" in r.text
    assert "/api/ticket-suggest" in r.text
    assert "selectTempoIssue" in r.text
    assert "tempoCurrentWorkWeek" in r.text
    assert "initTempoDefaults" in r.text
    assert "initTempo();" in r.text
    assert "Search by key or summary" in r.text
    assert "Issue key was not found" in r.text
    assert "/api/tempo-move" not in r.text
    assert "MOVE_TEMPO_DATES" not in r.text


def test_tempo_worklogs_endpoint_wiring(monkeypatch):
    monkeypatch.setattr(jc, "tempo_worklogs_payload", lambda date_from, date_to, offset_days=-7: {
        "ok": True,
        "user": {"name": "lynn.li", "displayName": "Lynn Li"},
        "totals": {"hours": 2.5, "count": 2},
        "daily": [{"date": "2026-07-20", "hours": 2.5, "count": 2}],
        "worklogs": [{"issue": "YOBO-1", "id": "1", "hours": 2.5}],
        "offsetDays": offset_days,
    }, raising=False)

    r = client.get("/api/tempo-worklogs?from=2026-07-20&to=2026-07-20&offsetDays=0")

    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert data["daily"][0]["hours"] == 2.5
    assert data["offsetDays"] == 0


def test_tempo_worklog_collection_fetches_issues_concurrently(monkeypatch):
    issues = [
        {"key": f"YOBO-{i}", "fields": {"summary": f"Issue {i}"}}
        for i in range(1, 5)
    ]

    monkeypatch.setattr(jc, "_tempo_search_issues", lambda date_from, date_to: issues)
    monkeypatch.setattr(jc, "api_get", lambda path: {"name": "lynn.li", "displayName": "Lynn Li"})

    def fake_issue_worklogs(issue_key):
        time.sleep(0.08)
        return [{
            "id": issue_key.rsplit("-", 1)[1],
            "started": "2026-08-07T10:00:00.000+0000",
            "timeSpentSeconds": 900,
            "author": {"name": "lynn.li"},
            "comment": issue_key,
        }]

    monkeypatch.setattr(jc, "_tempo_issue_worklogs", fake_issue_worklogs)

    started = time.perf_counter()
    result = jc.tempo_worklogs_payload("2026-08-07", "2026-08-07", 0)
    elapsed = time.perf_counter() - started

    assert result["totals"]["count"] == 4
    assert result["totals"]["hours"] == 1.0
    assert [row["issue"] for row in result["worklogs"]] == ["YOBO-1", "YOBO-2", "YOBO-3", "YOBO-4"]
    assert elapsed < 0.22


def test_tempo_move_endpoint_requires_confirmation():
    r = client.post("/api/tempo-move", json={
        "from": "2026-07-20",
        "to": "2026-07-20",
        "offsetDays": -7,
    })

    assert r.status_code == 500
    assert r.json()["ok"] is False
    assert "confirmation" in r.json()["error"].lower()


def test_tempo_move_endpoint_wiring(monkeypatch):
    seen = {}

    def fake_move(payload):
        seen["payload"] = payload
        return {"ok": True, "updated": 1, "hours": 1.0, "backup": "/tmp/tempo.json"}

    monkeypatch.setattr(jc, "do_tempo_move", fake_move, raising=False)

    r = client.post("/api/tempo-move", json={
        "from": "2026-07-20",
        "to": "2026-07-20",
        "offsetDays": -7,
        "confirm": "MOVE_TEMPO_DATES",
    })

    assert r.status_code == 200
    assert r.json()["updated"] == 1
    assert seen["payload"]["from"] == "2026-07-20"


def test_tempo_add_worklog_endpoint_wiring(monkeypatch):
    seen = {}

    def fake_add(payload):
        seen["payload"] = payload
        return {"ok": True, "issue": "YOBO-127", "id": "60001", "hours": 1.5}

    monkeypatch.setattr(jc, "do_add_tempo_worklog", fake_add, raising=False)

    r = client.post("/api/tempo-worklog", json={
        "issue": "YOBO-127",
        "date": "2026-08-05",
        "time": "09:30",
        "hours": 1.5,
        "minutes": 15,
        "comment": "Planning",
    })

    assert r.status_code == 200
    assert r.json()["id"] == "60001"
    assert seen["payload"]["issue"] == "YOBO-127"
    assert seen["payload"]["minutes"] == 15


def test_add_tempo_worklog_accepts_minutes_without_hours(monkeypatch):
    seen = {}

    class Resp:
        status_code = 201

        def raise_for_status(self):
            pass

        def json(self):
            return {"id": "60002", "started": "2026-08-05T09:30:00.000+0000"}

    def fake_post(url, json=None, timeout=0):
        seen.update(url=url, body=json, timeout=timeout)
        return Resp()

    monkeypatch.setattr(jc.SESSION, "post", fake_post)

    result = jc.do_add_tempo_worklog({
        "issue": "YOBO-127",
        "date": "2026-08-05",
        "time": "09:30",
        "hours": 0,
        "minutes": 15,
        "comment": "Quick check",
    })

    assert result["ok"] is True
    assert result["hours"] == 0.25
    assert seen["body"]["timeSpentSeconds"] == 900


def test_tempo_update_worklog_endpoint_wiring(monkeypatch):
    seen = {}

    def fake_update(payload):
        seen["payload"] = payload
        return {"ok": True, "issue": "YOBO-127", "id": "60002", "hours": 1.25}

    monkeypatch.setattr(jc, "do_update_tempo_worklog", fake_update, raising=False)

    r = client.put("/api/tempo-worklog", json={
        "issue": "YOBO-127",
        "id": "60002",
        "date": "2026-08-05",
        "time": "10:15",
        "hours": 1,
        "minutes": 15,
        "comment": "Updated work",
    })

    assert r.status_code == 200
    assert r.json()["id"] == "60002"
    assert seen["payload"]["time"] == "10:15"
    assert seen["payload"]["minutes"] == 15


def test_update_tempo_worklog_writes_existing_worklog(monkeypatch):
    seen = {}

    class Resp:
        status_code = 200

        def raise_for_status(self):
            pass

    def fake_put(url, json=None, timeout=0):
        seen.update(url=url, body=json, timeout=timeout)
        return Resp()

    monkeypatch.setattr(jc.SESSION, "put", fake_put)

    result = jc.do_update_tempo_worklog({
        "issue": "YOBO-127",
        "id": "60002",
        "date": "2026-08-05",
        "time": "10:15",
        "hours": 1,
        "minutes": 15,
        "comment": "Updated work",
        "visibility": {"type": "group", "value": "jira-users"},
    })

    assert result["ok"] is True
    assert result["hours"] == 1.25
    assert "/rest/api/2/issue/YOBO-127/worklog/60002?adjustEstimate=leave" in seen["url"]
    assert seen["body"]["started"] == "2026-08-05T10:15:00.000+0000"
    assert seen["body"]["timeSpentSeconds"] == 4500
    assert seen["body"]["comment"] == "Updated work"
    assert seen["body"]["visibility"]["value"] == "jira-users"

def test_hot_api_routes_offload_blocking_jira_calls():
    with open(os.path.join(ROOT, "app", "routes", "api.py"), encoding="utf-8") as f:
        src = f.read()
    assert "run_in_threadpool" in src
    assert "await _jira(jc.do_set_fixversion" in src
    assert "await _jira(jc.do_transition" in src
    assert "await _jira(jc.issue_detail" in src


def test_startup_does_not_block_on_jira_cache_warmup(monkeypatch):
    started = {"value": False}

    class FakeThread:
        def __init__(self, target=None, daemon=False):
            self.target = target
            self.daemon = daemon

        def start(self):
            started["value"] = True

    monkeypatch.setattr(app_main.db, "init_db", lambda: None)
    monkeypatch.setattr(app_main.jc, "warm_caches", lambda *a, **k: (_ for _ in ()).throw(AssertionError("inline warmup")))
    monkeypatch.setattr(app_main.threading, "Thread", FakeThread)

    app_main._startup()

    assert started["value"] is True


def test_jira_search_uses_lightweight_list_fields(monkeypatch):
    seen = {}

    def capture_api_get(path):
        seen["path"] = path
        return {"issues": []}

    monkeypatch.setattr(jc, "api_get", capture_api_get)

    jc.jira_search("project = YOBO ORDER BY updated DESC", 200)

    query = urllib.parse.urlsplit(seen["path"]).query
    fields = urllib.parse.parse_qs(query)["fields"][0].split(",")
    assert "summary" in fields
    assert "status" in fields
    assert "customfield_10606" not in fields
    assert "description" not in fields
    assert "versions" not in fields


def test_jira_session_does_not_retry_non_idempotent_post_requests():
    retry = getattr(jc._adapter, "max_retries", None)
    if retry is None:
        pytest.skip("urllib3 Retry is unavailable")

    assert retry.allowed_methods is not None
    assert "POST" not in retry.allowed_methods
    assert "GET" in retry.allowed_methods


def test_version_options_endpoint_returns_fresh_dropdown_options():
    r = client.get("/api/version-options?fresh=1&selected=Merchant%20Portal%201.25")
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert "Merchant Portal 1.25" in data["changeOptions"]
    assert 'value="Merchant Portal 1.25" selected' in data["filterOptions"]


def test_component_options_endpoint_returns_fresh_dropdown_options():
    r = client.get("/api/component-options?fresh=1&selected=API")
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert '<option value="__NONE__">— No component —</option>' in data["filterOptions"]
    assert 'value="API" selected' in data["filterOptions"]
    assert 'value="UI"' in data["options"]
    assert "__NONE__" not in data["options"]

    empty = client.get("/api/component-options?selected=__NONE__").json()
    assert '<option value="__NONE__" selected>— No component —</option>' in empty["filterOptions"]


def test_component_filter_preselects_no_component_from_jql():
    ctx = rendering.build_context(
        "project = YOBO AND component is EMPTY ORDER BY updated DESC", 200
    )
    assert '<option value="__NONE__" selected>— No component —</option>' in ctx["comp_filter_opts"]
    assert "component is EMPTY" in ctx["jql"]


def test_component_filter_preselects_empty_and_named_components_from_jql():
    ctx = rendering.build_context(
        'project = YOBO AND (component is EMPTY OR component in ("API")) ORDER BY updated DESC', 200
    )
    assert '<option value="__NONE__" selected>— No component —</option>' in ctx["comp_filter_opts"]
    assert '<option value="API" selected>API</option>' in ctx["comp_filter_opts"]


def test_assignable_user_options_skip_inactive_users(monkeypatch):
    def fake_users(path):
        assert "/user/assignable/search" in path
        return [
            {"name": "active.user", "displayName": "Active User", "active": True},
            {"name": "inactive.user", "displayName": "Inactive User", "active": False},
            {"name": "marked.inactive", "displayName": "Marked Inactive [X]", "active": True},
        ]

    monkeypatch.setattr(jc, "api_get", fake_users)
    jc._UCACHE["t"] = 0.0
    jc._UCACHE["list"] = None

    html = jc.assignable_users()

    assert "Active User" in html
    assert "Inactive User" not in html
    assert "Marked Inactive" not in html


def test_reporter_endpoint_wiring(monkeypatch):
    seen = {}

    def fake_reporter(payload):
        seen["payload"] = payload
        return {"ok": True, "now": "Alice A", "name": "alice"}

    monkeypatch.setattr(jc, "do_set_reporter", fake_reporter, raising=False)

    r = client.post("/api/reporter", json={"key": "YOBO-1", "reporter": "alice"})

    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert seen["payload"] == {"key": "YOBO-1", "reporter": "alice"}


def test_do_set_reporter_writes_reporter_field(monkeypatch, tmp_path):
    seen = {}

    def fake_put(path, body):
        seen["path"] = path
        seen["body"] = body
        return 204

    monkeypatch.setattr(jc, "api_put", fake_put)
    monkeypatch.setattr(jc, "assignable_user_pairs", lambda: [("alice", "Alice A")])
    monkeypatch.setattr(jc, "EDIT_LOG", str(tmp_path / "edit.log"))

    result = jc.do_set_reporter({"key": "YOBO-7", "reporter": "alice"})

    assert result == {"ok": True, "now": "Alice A", "name": "alice"}
    assert seen["path"] == "/rest/api/2/issue/YOBO-7"
    assert seen["body"] == {"fields": {"reporter": {"name": "alice"}}}


def test_component_list_endpoint_returns_components():
    r = client.get("/api/components")
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert [c["name"] for c in data["components"]] == ["API", "UI"]


def test_create_component_endpoint_wiring(monkeypatch):
    seen = {}

    def fake_create(payload):
        seen["payload"] = payload
        return {"ok": True, "component": {"id": "123", "name": payload["name"]}}

    monkeypatch.setattr(jc, "do_create_component", fake_create, raising=False)

    r = client.post("/api/create-component", json={
        "name": "Merchant Portal",
        "description": "Merchant UI work",
    })

    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert seen["payload"]["name"] == "Merchant Portal"
    assert seen["payload"]["description"] == "Merchant UI work"


def test_do_create_component_posts_to_jira_and_clears_cache(monkeypatch, tmp_path):
    seen = {}

    class Resp:
        status_code = 201

        def json(self):
            return {"id": "123", "name": "Merchant Portal"}

    def fake_post(url, json=None, timeout=0):
        seen.update(url=url, body=json, timeout=timeout)
        return Resp()

    jc._CCACHE["t"] = 123.0
    jc._CCACHE["list"] = ["stale"]
    monkeypatch.setattr(jc.SESSION, "post", fake_post)
    monkeypatch.setattr(jc, "EDIT_LOG", str(tmp_path / "edit.log"))

    result = jc.do_create_component({"name": " Merchant Portal ", "description": " Product work "})

    assert result["ok"] is True
    assert seen["url"].endswith("/rest/api/2/component")
    assert seen["body"] == {
        "name": "Merchant Portal",
        "project": PROJECT,
        "description": "Product work",
    }
    assert jc._CCACHE["list"] is None


def test_version_cache_invalidation_clears_stored_values():
    jc._AVOCACHE["t"] = 123.0
    jc._AVOCACHE["html"] = "<option>stale</option>"
    jc._AVMCACHE["t"] = 123.0
    jc._AVMCACHE["list"] = [("stale", False)]

    jc.invalidate_version_caches()

    assert jc._AVOCACHE["html"] is None
    assert jc._AVMCACHE["list"] is None


def test_delete_version_uses_remove_and_swap_endpoint(monkeypatch, tmp_path):
    seen = {}

    class Resp:
        status_code = 204
        text = ""

    def fake_post(url, json=None, timeout=0):
        seen["url"] = url
        seen["body"] = json
        return Resp()

    monkeypatch.setattr(jc.SESSION, "post", fake_post)
    monkeypatch.setattr(jc, "EDIT_LOG", str(tmp_path / "edit.log"))

    result = jc.do_delete_version({"id": "11101"})

    assert result["ok"] is True
    assert seen["url"].endswith("/rest/api/2/version/11101/removeAndSwap")
    assert seen["body"] == {}


def test_delete_version_can_move_fix_issues_to_another_version(monkeypatch, tmp_path):
    seen = {}

    class Resp:
        status_code = 204
        text = ""

    def fake_post(url, json=None, timeout=0):
        seen["url"] = url
        seen["body"] = json
        return Resp()

    monkeypatch.setattr(jc.SESSION, "post", fake_post)
    monkeypatch.setattr(jc, "EDIT_LOG", str(tmp_path / "edit.log"))

    result = jc.do_delete_version({"id": "11101", "moveFixIssuesTo": "11102"})

    assert result["ok"] is True
    assert seen["url"].endswith("/rest/api/2/version/11101/removeAndSwap")
    assert seen["body"] == {"moveFixIssuesTo": 11102}


def test_create_versions_bulk_skips_existing_and_duplicate_names(monkeypatch, tmp_path):
    posted = []

    def fake_get(path):
        assert path == f"/rest/api/2/project/{PROJECT}/versions"
        return [{"name": "Agent 1.2", "archived": False, "released": False}]

    class Resp:
        status_code = 201
        text = ""

        def __init__(self, idx):
            self.idx = idx

        def json(self):
            return {"id": str(9000 + self.idx)}

    def fake_post(url, json=None, timeout=0):
        posted.append(json)
        return Resp(len(posted))

    monkeypatch.setattr(jc, "api_get", fake_get)
    monkeypatch.setattr(jc.SESSION, "post", fake_post)
    monkeypatch.setattr(jc, "EDIT_LOG", str(tmp_path / "edit.log"))

    result = jc.do_create_versions_bulk({
        "names": ["Agent 1.2", "Agent 1.3", "Agent 1.3", "CRM 1.4"],
        "releaseDate": "2026-09-30",
        "released": False,
    })

    assert result["ok"] is True
    assert result["counts"] == {"created": 2, "skipped": 2, "failed": 0, "total": 4}
    assert [p["name"] for p in posted] == ["Agent 1.3", "CRM 1.4"]
    assert all(p["project"] == PROJECT for p in posted)
    assert all(p["releaseDate"] == "2026-09-30" for p in posted)
    assert result["rows"][0]["note"] == "already exists"
    assert result["rows"][2]["note"] == "duplicate in paste"


def test_create_versions_bulk_endpoint_wiring(monkeypatch):
    monkeypatch.setattr(jc, "do_create_versions_bulk", lambda p: {
        "ok": True,
        "counts": {"created": len(p["names"]), "skipped": 0, "failed": 0, "total": len(p["names"])},
        "rows": [{"name": name, "ok": True, "created": True} for name in p["names"]],
    })

    r = client.post("/api/create-versions-bulk", json={"names": ["Agent 1.3", "CRM 1.4"]})

    assert r.status_code == 200
    assert r.json()["counts"]["created"] == 2


def test_unknown_path_404():
    assert client.get("/nope").status_code == 404


def test_fixversion_endpoint_wiring(monkeypatch):
    calls = {}
    def fake_set(payload):
        calls["payload"] = payload
        return {"ok": True, "now": payload["name"], "old": payload.get("old", "")}
    monkeypatch.setattr(jc, "do_set_fixversion", fake_set)
    r = client.post("/api/fixversion", json={"key": "YOBO-1", "name": "Merchant Portal 1.25", "old": ""})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "now": "Merchant Portal 1.25", "old": ""}
    assert calls["payload"]["key"] == "YOBO-1"


def test_fixversion_endpoint_error_is_500(monkeypatch):
    monkeypatch.setattr(jc, "do_set_fixversion", lambda p: {"ok": False, "error": "boom"})
    r = client.post("/api/fixversion", json={"key": "X", "name": "Y"})
    assert r.status_code == 500
    assert r.json()["ok"] is False


def test_create_issue_endpoint_wiring(monkeypatch):
    monkeypatch.setattr(jc, "do_create_issue", lambda p: {"ok": True, "key": "YOBO-9"})
    r = client.post("/api/create-issue", json={"summary": "hi"})
    assert r.status_code == 200
    assert r.json()["key"] == "YOBO-9"


def test_create_epic_sends_epic_name_field(monkeypatch):
    seen = {}

    class Resp:
        status_code = 201

        def json(self):
            return {"key": "YOBO-10"}

    def fake_post(url, json=None, timeout=0):
        seen.update(url=url, body=json, timeout=timeout)
        return Resp()

    monkeypatch.setattr(jc.SESSION, "post", fake_post)

    result = jc.do_create_issue({"summary": "Daily insight message", "issuetype": "Epic", "priority": "2 - High"})

    assert result == {"ok": True, "key": "YOBO-10"}
    assert seen["body"]["fields"]["customfield_10103"] == "Daily insight message"
    assert seen["body"]["fields"]["priority"] == {"name": "2 - High"}


def test_create_issue_recovers_after_read_timeout(monkeypatch):
    def fake_post(url, json=None, timeout=0):
        raise requests.exceptions.ReadTimeout("slow jira")

    def fake_get(path):
        assert "created+%3E%3D+-30m" in path
        return {"issues": [{"key": "YOBO-22", "fields": {
            "summary": "Recovered ticket",
            "issuetype": {"name": "Story"},
        }}]}

    monkeypatch.setattr(jc.SESSION, "post", fake_post)
    monkeypatch.setattr(jc, "api_get", fake_get)

    result = jc.do_create_issue({"summary": "Recovered ticket", "issuetype": "Story"})

    assert result["ok"] is True
    assert result["key"] == "YOBO-22"
    assert "warning" in result


def test_create_issue_timeout_without_recovery_does_not_retry(monkeypatch):
    calls = []

    def fake_post(url, json=None, timeout=0):
        calls.append(url)
        raise requests.exceptions.ReadTimeout("slow jira")

    monkeypatch.setattr(jc.SESSION, "post", fake_post)
    monkeypatch.setattr(jc, "api_get", lambda path: {"issues": []})

    result = jc.do_create_issue({"summary": "Unknown ticket", "issuetype": "Task"})

    assert result["ok"] is False
    assert result["timeout"] is True
    assert len(calls) == 1


def test_summary_lookup_endpoint_wiring(monkeypatch):
    monkeypatch.setattr(jc, "lookup_summary_statuses", lambda p: {
        "ok": True,
        "rows": [{"lineNo": 1, "input": "Login page crashes", "matchType": "exact", "resolved": True,
                  "key": "YOBO-1", "summary": "Login page crashes", "status": "In Progress",
                  "assignee": "Alice A", "url": "https://jira.example/browse/YOBO-1"}],
        "stats": {"resolved": 1, "missing": 0, "ambiguous": 0, "errors": 0},
    })
    r = client.post("/api/summary-lookup", json={"text": "Login page crashes"})
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert data["rows"][0]["key"] == "YOBO-1"


def test_summary_lookup_keeps_all_ambiguous_candidates(monkeypatch):
    issues = []
    for idx in range(6):
        issues.append({
            "key": f"YOBO-{idx + 1}",
            "fields": {
                "summary": f"Ambiguous CRM UUID match {idx + 1}",
                "status": {"name": "In Progress"},
                "assignee": {"displayName": f"User {idx + 1}"},
                "fixVersions": [{"name": "Merchant Portal 1.28"}],
            },
        })

    monkeypatch.setattr(jc, "jira_search", lambda jql, maxr=200: {"issues": issues})

    row = jc._lookup_one_issue((1, "Ambiguous CRM UUID match"), max_candidates=50)

    assert row["matchType"] == "ambiguous"
    assert row["matchCount"] == 6
    assert len(row["candidates"]) == 6


def test_summary_lookup_retries_punctuation_normalized_query(monkeypatch):
    calls = []
    issue = {
        "key": "YOBO-3180",
        "fields": {
            "summary": "DEV env - Mission control section 5 data -Liquid death default not showing",
            "status": {"name": "Assigned"},
            "assignee": {"displayName": "Stanley Ma"},
            "fixVersions": [{"name": "Merchant Portal 1.29"}],
        },
    }

    def fake_search(jql, maxr=200):
        calls.append(jql)
        if "-Liquid" in jql:
            return {"issues": []}
        return {"issues": [issue]}

    monkeypatch.setattr(jc, "jira_search", fake_search)

    row = jc._lookup_one_issue((1, "DEV env - Mission control section 5 data -Liquid death default not showing"))

    assert len(calls) == 2
    assert row["matchType"] == "exact"
    assert row["key"] == "YOBO-3180"


def test_summary_lookup_retries_without_jira_text_stop_words(monkeypatch):
    calls = []
    issue = {
        "key": "YOBO-3261",
        "fields": {
            "summary": "When switching orgs, do NOT display the org ID",
            "status": {"name": "In Progress"},
            "assignee": {"displayName": "Ethan Cheng"},
            "fixVersions": [{"name": "Merchant Portal 1.30"}],
        },
    }

    def fake_search(jql, maxr=200):
        calls.append(jql)
        if "switching orgs display org ID" in jql:
            return {"issues": [issue]}
        return {"issues": []}

    monkeypatch.setattr(jc, "jira_search", fake_search)

    row = jc._lookup_one_issue((1, "When switching orgs, do NOT display the org ID"))

    assert len(calls) == 3
    assert "switching orgs display org ID" in calls[2]
    assert row["matchType"] == "exact"
    assert row["key"] == "YOBO-3261"


def test_summary_lookup_fuzzy_matches_renamed_ticket(monkeypatch):
    calls = []
    issue = {
        "key": "YOBO-3596",
        "fields": {
            "summary": "Welcome invited users on their first WhatsApp chat with Yobo",
            "status": {"name": "New"},
            "assignee": None,
            "fixVersions": [{"name": "Merchant Portal 1.34"}],
        },
    }

    def fake_search(jql, maxr=200):
        calls.append(jql)
        if " OR " in jql and 'summary ~ "welcome invited users"' in jql:
            return {"issues": [issue]}
        return {"issues": []}

    monkeypatch.setattr(jc, "jira_search", fake_search)

    row = jc._lookup_one_issue((1, "Welcome invited users into their existing business on WhatsApp"))

    assert len(calls) == 3
    assert row["matchType"] == "partial"
    assert row["resolved"] is True
    assert row["key"] == "YOBO-3596"
    assert row["note"].startswith("similar renamed-summary match")


def test_summary_lookup_fuzzy_rejects_weak_candidate(monkeypatch):
    issue = {
        "key": "YOBO-99",
        "fields": {
            "summary": "Invite administrators to review monthly business reports",
            "status": {"name": "New"},
            "assignee": None,
            "fixVersions": [],
        },
    }

    def fake_search(jql, maxr=200):
        return {"issues": [issue]} if " OR " in jql else {"issues": []}

    monkeypatch.setattr(jc, "jira_search", fake_search)

    row = jc._lookup_one_issue((1, "Welcome invited users into their existing business on WhatsApp"))

    assert row["matchType"] == "missing"
    assert row["resolved"] is False


def test_summary_lookup_recovers_from_jql_special_character_error(monkeypatch):
    calls = []
    issue = {
        "key": "YOBO-3201",
        "fields": {
            "summary": "{{offer.expiresInDays}} logic issue",
            "status": {"name": "New"},
            "assignee": None,
            "fixVersions": [{"name": "Merchant Portal 1.30"}],
        },
    }

    class Resp:
        status_code = 400
        text = "invalid text query"

    def fake_search(jql, maxr=200):
        calls.append(jql)
        if "{{offer" in jql:
            err = jc.requests.exceptions.HTTPError("400 Client Error")
            err.response = Resp()
            raise err
        return {"issues": [issue]}

    monkeypatch.setattr(jc, "jira_search", fake_search)

    row = jc._lookup_one_issue((1, "{{offer.expiresInDays}} logic issue"))

    assert len(calls) == 2
    assert "offer expiresInDays logic issue" in calls[1]
    assert row["matchType"] == "exact"
    assert row["key"] == "YOBO-3201"


def test_issue_detail_includes_editable_fields(monkeypatch):
    def fake_issue_get(path):
        assert path == (
            "/rest/api/2/issue/YOBO-7?"
            "fields=description,attachment,comment,summary,issuelinks,status,priority,"
            "issuetype,assignee,fixVersions,components,created,creator&expand=changelog"
        )
        return {
            "key": "YOBO-7",
            "fields": {
                "summary": "Editable modal issue",
                "description": "Details",
                "attachment": [],
                "comment": {"comments": [{
                    "author": {"displayName": "Commenter"},
                    "created": "2026-08-02T10:00:00.000+0000",
                    "body": "Please check this",
                }]},
                "issuelinks": [],
                "status": {"name": "In Progress"},
                "priority": {"name": "2 - High"},
                "issuetype": {"name": "Story"},
                "assignee": {"name": "alice", "displayName": "Alice A"},
                "fixVersions": [{"name": "Merchant Portal 1.25"}],
                "components": [{"name": "API"}, {"name": "UI"}],
                "created": "2026-08-01T09:00:00.000+0000",
                "creator": {"displayName": "Creator"},
            },
            "changelog": {"histories": [{
                "author": {"displayName": "Stanley Ma"},
                "created": "2026-08-03T11:00:00.000+0000",
                "items": [{"field": "status", "fromString": "New", "toString": "In Progress"}],
            }]},
        }

    monkeypatch.setattr(jc, "api_get", fake_issue_get)

    data = jc.issue_detail("YOBO-7")

    assert data["ok"] is True
    assert data["fields"] == {
        "status": "In Progress",
        "priority": "2 - High",
        "type": "Story",
        "assignee": {"name": "alice", "display": "Alice A"},
        "fixVersion": "Merchant Portal 1.25",
        "components": ["API", "UI"],
    }
    assert [a["kind"] for a in data["activity"]] == ["change", "comment", "created"]
    assert data["activity"][0]["author"] == "Stanley Ma"
    assert data["activity"][0]["items"][0]["field"] == "status"


def _mock_transition_status(monkeypatch, transition_menus, calls, initial="New"):
    destinations = {t["id"]: t["to"]["name"]
                    for menu in transition_menus for t in menu["transitions"]}
    monkeypatch.setattr(jc, "_issue_status",
                        lambda key: destinations[calls[-1]] if calls else initial)
    monkeypatch.setattr(jc, "_transition_snapshot", lambda key: {
        "status": destinations[calls[-1]] if calls else initial,
        "assignee": "lynn.li", "updated": str(len(calls))})


def test_transition_to_new_uses_blocked_reset_path(monkeypatch):
    calls = []
    transition_menus = [
        {"transitions": [
            {"id": "191", "name": "Blocked", "to": {"name": "Blocked"}},
            {"id": "211", "name": "Cancelled", "to": {"name": "Cancelled"}},
        ]},
        {"transitions": [
            {"id": "311", "name": "Unblocked", "to": {"name": "New"}},
        ]},
    ]

    _mock_transition_status(monkeypatch, transition_menus, calls, initial="Cancelled")

    def fake_get(path):
        assert path == "/rest/api/2/issue/YOBO-7/transitions"
        return transition_menus.pop(0)

    class Resp:
        status_code = 204
        text = ""

    def fake_post(url, json=None, timeout=0):
        calls.append(json["transition"]["id"])
        return Resp()

    monkeypatch.setattr(jc, "api_get", fake_get)
    monkeypatch.setattr(jc.SESSION, "post", fake_post)

    data = jc.do_transition({"key": "YOBO-7", "status": "New"})

    assert data["ok"] is True
    assert data["now"] == "New"
    assert data["path"] == ["Blocked", "New"]
    assert calls == ["191", "311"]


def test_transition_to_new_reports_partial_reset_failure(monkeypatch):
    calls = []
    transition_menus = [
        {"transitions": [
            {"id": "191", "name": "Blocked", "to": {"name": "Blocked"}},
        ]},
        {"transitions": [
            {"id": "211", "name": "Cancelled", "to": {"name": "Cancelled"}},
        ]},
    ]

    _mock_transition_status(monkeypatch, transition_menus, calls, initial="Cancelled")

    monkeypatch.setattr(jc, "api_get", lambda path: transition_menus.pop(0))

    class Resp:
        status_code = 204
        text = ""

    def fake_post(url, json=None, timeout=0):
        calls.append(json["transition"]["id"])
        return Resp()

    monkeypatch.setattr(jc.SESSION, "post", fake_post)

    data = jc.do_transition({"key": "YOBO-7", "status": "New"})

    assert data["ok"] is False
    assert data["now"] == "Blocked"
    assert "Moved to Blocked" in data["error"]
    assert calls == ["191"]


def test_transition_to_done_refuses_reset_to_new(monkeypatch):
    calls = []
    transition_menus = [
        {"transitions": [
            {"id": "191", "name": "Blocked", "to": {"name": "Blocked"}},
            {"id": "311", "name": "Cancelled", "to": {"name": "Cancelled"}},
        ]},
    ]

    _mock_transition_status(monkeypatch, transition_menus, calls, initial="New")

    def fake_get(path):
        assert path == "/rest/api/2/issue/YOBO-7/transitions"
        return transition_menus.pop(0)

    class Resp:
        status_code = 204
        text = ""

    def fake_post(url, json=None, timeout=0):
        calls.append(json["transition"]["id"])
        return Resp()

    monkeypatch.setattr(jc, "api_get", fake_get)
    monkeypatch.setattr(jc.SESSION, "post", fake_post)

    data = jc.do_transition({"key": "YOBO-7", "status": "Done"})

    assert data["ok"] is False
    assert "no safe forward transition path to Done" in data["error"]
    assert calls == []


def test_transition_to_done_uses_direct_transition(monkeypatch):
    calls = []
    transition_menus = [
        {"transitions": [
            {"id": "171", "name": "Close", "to": {"name": "Done"}},
            {"id": "191", "name": "Block", "to": {"name": "Blocked"}},
        ]},
    ]

    _mock_transition_status(monkeypatch, transition_menus, calls, initial="New")

    def fake_get(path):
        assert path == "/rest/api/2/issue/YOBO-7/transitions"
        return transition_menus.pop(0)

    class Resp:
        status_code = 204
        text = ""

    def fake_post(url, json=None, timeout=0):
        calls.append(json["transition"]["id"])
        return Resp()

    monkeypatch.setattr(jc, "api_get", fake_get)
    monkeypatch.setattr(jc.SESSION, "post", fake_post)

    data = jc.do_transition({"key": "YOBO-7", "status": "Done"})

    assert data["ok"] is True
    assert data["now"] == "Done"
    assert data["path"] == ["Done"]
    assert calls == ["171"]


def test_transition_to_done_can_walk_forward(monkeypatch):
    calls = []
    transition_menus = [
        {"transitions": [
            {"id": "51", "name": "Start Progress", "to": {"name": "In Progress"}},
            {"id": "21", "name": "Reset", "to": {"name": "New"}},
        ]},
        {"transitions": [
            {"id": "81", "name": "Ready for Test", "to": {"name": "Ready for Test"}},
        ]},
        {"transitions": [
            {"id": "171", "name": "Close", "to": {"name": "Done"}},
        ]},
    ]

    _mock_transition_status(monkeypatch, transition_menus, calls, initial="New")

    def fake_get(path):
        assert path == "/rest/api/2/issue/YOBO-7/transitions"
        return transition_menus.pop(0)

    class Resp:
        status_code = 204
        text = ""

    def fake_post(url, json=None, timeout=0):
        calls.append(json["transition"]["id"])
        return Resp()

    monkeypatch.setattr(jc, "api_get", fake_get)
    monkeypatch.setattr(jc.SESSION, "post", fake_post)

    data = jc.do_transition({"key": "YOBO-7", "status": "Done"})

    assert data["ok"] is True
    assert data["now"] == "Done"
    assert data["path"] == ["In Progress", "Ready for Test", "Done"]
    assert calls == ["51", "81", "171"]


def test_transition_to_ready_for_deploy_can_walk_forward(monkeypatch):
    calls = []
    transition_menus = [
        {"transitions": [
            {"id": "31", "name": "Assign", "to": {"name": "Assigned"}},
            {"id": "191", "name": "Block", "to": {"name": "Blocked"}},
            {"id": "211", "name": "Cancel", "to": {"name": "Cancelled"}},
        ]},
        {"transitions": [
            {"id": "51", "name": "Start Progress", "to": {"name": "In Progress"}},
        ]},
        {"transitions": [
            {"id": "61", "name": "Ready for Code Review", "to": {"name": "Ready for Code Review"}},
        ]},
        {"transitions": [
            {"id": "81", "name": "Ready for Test", "to": {"name": "Ready for Test"}},
        ]},
        {"transitions": [
            {"id": "101", "name": "Under Testing", "to": {"name": "Under Testing"}},
        ]},
        {"transitions": [
            {"id": "151", "name": "Ready for Deploy", "to": {"name": "Ready for Deploy"}},
        ]},
    ]

    _mock_transition_status(monkeypatch, transition_menus, calls, initial="New")

    def fake_get(path):
        assert path == "/rest/api/2/issue/YOBO-7/transitions"
        return transition_menus.pop(0)

    class Resp:
        status_code = 204
        text = ""

    def fake_post(url, json=None, timeout=0):
        calls.append(json["transition"]["id"])
        return Resp()

    monkeypatch.setattr(jc, "api_get", fake_get)
    monkeypatch.setattr(jc.SESSION, "post", fake_post)

    data = jc.do_transition({"key": "YOBO-7", "status": "Ready for Deploy"})

    assert data["ok"] is True
    assert data["now"] == "Ready for Deploy"
    assert data["path"] == [
        "Assigned",
        "In Progress",
        "Ready for Code Review",
        "Ready for Test",
        "Under Testing",
        "Ready for Deploy",
    ]
    assert calls == ["31", "51", "61", "81", "101", "151"]


def test_transition_to_prod_tested_can_walk_forward(monkeypatch):
    calls = []
    transition_menus = [
        {"transitions": [
            {"id": "151", "name": "Ready for Deploy", "to": {"name": "Ready for Deploy"}},
        ]},
        {"transitions": [
            {"id": "165", "name": "Prod Tested", "to": {"name": "Prod Tested"}},
        ]},
    ]

    _mock_transition_status(monkeypatch, transition_menus, calls, initial="New")

    def fake_get(path):
        assert path == "/rest/api/2/issue/YOBO-7/transitions"
        return transition_menus.pop(0)

    class Resp:
        status_code = 204
        text = ""

    def fake_post(url, json=None, timeout=0):
        calls.append(json["transition"]["id"])
        return Resp()

    monkeypatch.setattr(jc, "api_get", fake_get)
    monkeypatch.setattr(jc.SESSION, "post", fake_post)

    data = jc.do_transition({"key": "YOBO-7", "status": "Prod Tested"})

    assert data["ok"] is True
    assert data["now"] == "Prod Tested"
    assert data["path"] == ["Ready for Deploy", "Prod Tested"]
    assert calls == ["151", "165"]


def test_version_release_preview_endpoint_wiring(monkeypatch):
    monkeypatch.setattr(jc, "version_release_preview", lambda p: {
        "ok": True,
        "version": p["name"],
        "ready": [{"key": "YOBO-1", "status": "Ready for Deploy"}],
        "review": [{"key": "YOBO-2", "status": "In Progress"}],
        "counts": {"total": 2, "ready": 1, "review": 1},
    })
    r = client.post("/api/version-release-preview", json={"name": "Merchant Portal 1.24"})
    assert r.status_code == 200
    data = r.json()
    assert data["counts"]["ready"] == 1
    assert data["review"][0]["key"] == "YOBO-2"


def test_version_rfd_to_pv_endpoint_wiring(monkeypatch):
    monkeypatch.setattr(jc, "do_version_rfd_to_pv", lambda p: {
        "ok": True,
        "version": p["name"],
        "updated": [{"key": "YOBO-1", "status": "Pending Verification"}],
        "failed": [],
        "review": [],
        "counts": {"updated": 1, "failed": 0, "review": 0, "total": 1},
    })
    r = client.post("/api/version-rfd-to-pv", json={"name": "Merchant Portal 1.24"})
    assert r.status_code == 200
    assert r.json()["updated"][0]["status"] == "Pending Verification"


def test_lookup_summary_statuses(monkeypatch):
    def fake_jira_search(jql, maxr=200):
        if 'summary ~ "Login page crashes on submit"' in jql:
            return {"issues": [{
                "key": "YOBO-1",
                "fields": {
                    "summary": "Login page crashes on submit",
                    "status": {"name": "In Progress"},
                    "assignee": {"displayName": "Alice A"},
                },
            }]}
        if 'summary ~ "Export CSV shows broken encoding"' in jql:
            return {"issues": [{
                "key": "YOBO-2",
                "fields": {
                    "summary": "Export CSV shows broken encoding (v2)",
                    "status": {"name": "Done"},
                    "assignee": None,
                },
            }]}
        if 'summary ~ "Missing ticket"' in jql:
            return {"issues": []}
        return {"issues": []}

    def fake_api_get(path):
        if path == "/rest/api/2/issue/YOBO-9?fields=summary,status,assignee,fixVersions":
            return {
                "key": "YOBO-9",
                "fields": {
                    "summary": "Pasted issue key",
                    "status": {"name": "New"},
                    "assignee": {"displayName": "Bob B"},
                    "fixVersions": [],
                },
            }
        raise AssertionError(f"unexpected api_get path: {path}")

    monkeypatch.setattr(jc, "jira_search", fake_jira_search)
    monkeypatch.setattr(jc, "api_get", fake_api_get)

    data = jc.lookup_summary_statuses({"text": "Login page crashes on submit\nYOBO-9\nMissing ticket"})
    assert data["ok"] is True
    assert [r["matchType"] for r in data["rows"]] == ["exact", "key", "missing"]
    assert data["rows"][0]["status"] == "In Progress"
    assert data["rows"][1]["key"] == "YOBO-9"
    assert data["rows"][2]["note"] == "not found"


def test_version_release_preview_splits_ready_and_review(monkeypatch):
    def fake_search_all(jql, fields):
        assert 'fixVersion = "Merchant Portal 1.24"' in jql
        return [
            {"key": "YOBO-1", "fields": {"summary": "A", "status": {"name": "Ready for Deploy"},
                                         "assignee": {"displayName": "Alice A"}}},
            {"key": "YOBO-2", "fields": {"summary": "B", "status": {"name": "Under Testing"},
                                         "assignee": None}},
        ]
    monkeypatch.setattr(jc, "_search_all", fake_search_all)
    data = jc.version_release_preview({"name": "Merchant Portal 1.24"})
    assert data["ok"] is True
    assert [r["key"] for r in data["ready"]] == ["YOBO-1"]
    assert [r["key"] for r in data["review"]] == ["YOBO-2"]


def test_version_rfd_to_pv_moves_only_ready(monkeypatch):
    monkeypatch.setattr(jc, "version_release_preview", lambda p: {
        "ok": True,
        "version": p["name"],
        "ready": [{"key": "YOBO-1", "summary": "A", "status": "Ready for Deploy",
                   "assignee": "", "url": "http://jira/browse/YOBO-1"}],
        "review": [{"key": "YOBO-2", "summary": "B", "status": "Under Testing",
                    "assignee": "", "url": "http://jira/browse/YOBO-2"}],
        "counts": {"total": 2, "ready": 1, "review": 1},
    })
    calls = []
    def fake_transition(payload):
        calls.append(payload)
        return {"ok": True, "now": "Pending Verification"}
    monkeypatch.setattr(jc, "do_transition", fake_transition)
    data = jc.do_version_rfd_to_pv({"name": "Merchant Portal 1.24"})
    assert data["ok"] is True
    assert calls == [{"key": "YOBO-1", "status": "Pending Verification"}]
    assert data["updated"][0]["status"] == "Pending Verification"
    assert data["review"][0]["key"] == "YOBO-2"


def test_attach_endpoint_wiring(monkeypatch):
    seen = {}
    def fake_attach(key, filename, data, size=None, content_type=None):
        seen.update(key=key, filename=filename, n=len(data.read()), size=size, content_type=content_type)
        return {"ok": True}
    monkeypatch.setattr(jc, "do_attach", fake_attach)
    r = client.post("/api/attach?key=YOBO-1", content=b"filebytes",
                    headers={"X-Filename": "report%20final.pdf", "X-File-Type": "video/mp4"})
    assert r.status_code == 200
    assert seen["key"] == "YOBO-1"
    assert seen["filename"] == "report final.pdf"  # URL-decoded
    assert seen["n"] == len(b"filebytes")
    assert seen["size"] == len(b"filebytes")
    assert seen["content_type"] == "video/mp4"


def test_do_attach_uses_upload_session_without_json_content_type(monkeypatch):
    seen = {}

    class Resp:
        status_code = 200
        text = ""

    def fake_post(url, files=None, timeout=0):
        seen.update(url=url, files=files, timeout=timeout)
        return Resp()

    monkeypatch.setattr(jc.UPLOAD_SESSION, "post", fake_post)

    result = jc.do_attach("YOBO-1", "screen.png", b"image", size=5)

    assert result == {"ok": True, "size": 5}
    assert seen["url"].endswith("/rest/api/2/issue/YOBO-1/attachments")
    assert seen["files"]["file"][:2] == ("screen.png", b"image")
    assert seen["files"]["file"][2] == "application/octet-stream"
    assert "Content-Type" not in jc.UPLOAD_SESSION.headers


def test_do_attach_recovers_after_read_timeout(monkeypatch):
    def fake_post(url, files=None, timeout=0):
        raise requests.exceptions.ReadTimeout("slow upload")

    def fake_get(path):
        assert path == "/rest/api/2/issue/YOBO-1?fields=attachment"
        return {"fields": {"attachment": [{"filename": "screen.png", "size": 5}]}}

    monkeypatch.setattr(jc.UPLOAD_SESSION, "post", fake_post)
    monkeypatch.setattr(jc, "api_get", fake_get)

    result = jc.do_attach("YOBO-1", "screen.png", b"image", size=5)

    assert result["ok"] is True
    assert result["recovered"] is True


def test_do_attach_retries_gateway_error_and_cleans_html(monkeypatch):
    calls = []

    class Resp:
        def __init__(self, status_code):
            self.status_code = status_code
            self.text = "<html><head><title>502 Bad Gateway</title></head><body><h1>502 Bad Gateway</h1></body></html>"

    def fake_post(url, files=None, timeout=0):
        calls.append(files["file"][0])
        return Resp(502)

    monkeypatch.setattr(jc.UPLOAD_SESSION, "post", fake_post)
    monkeypatch.setattr(jc, "_recover_attachment", lambda key, filename, size=None: False)
    monkeypatch.setattr(jc.time, "sleep", lambda seconds: None)

    result = jc.do_attach("YOBO-1", "screen.png", b"image", size=5)

    assert result["ok"] is False
    assert result["status"] == 502
    assert result["error"] == "Jira returned 502: 502 Bad Gateway. Please retry the attachment upload."
    assert "<html>" not in result["error"]
    assert len(calls) == 3


def test_clean_jira_error_includes_json_messages():
    msg = jc._clean_jira_error(
        '{"errorMessages":["Attachment exceeds upload limit"],"errors":{"file":"video/mp4 rejected"}}',
        400,
    )

    assert msg == "Jira returned 400: Attachment exceeds upload limit video/mp4 rejected"


def test_clean_jira_error_gives_large_file_guidance():
    msg = jc._clean_jira_error(
        "<html><head><title>Request Entity Too Large</title></head></html>",
        413,
    )

    assert "Jira returned 413" in msg
    assert "too large for Jira" in msg
    assert "compress the video" in msg


def test_delete_attachment_client_calls_jira(monkeypatch):
    calls = []

    class Resp:
        status_code = 204
        text = ""

    def fake_delete(url, timeout=0):
        calls.append((url, timeout))
        return Resp()

    monkeypatch.setattr(jc.SESSION, "delete", fake_delete)

    assert jc.do_delete_attachment({"id": "12345"}) == {"ok": True}
    assert calls == [(f"{jc.JIRA_URL}/rest/api/2/attachment/12345", 60)]


def test_delete_attachment_endpoint_wiring(monkeypatch):
    seen = {}

    def fake_delete(payload):
        seen.update(payload)
        return {"ok": True}

    monkeypatch.setattr(jc, "do_delete_attachment", fake_delete)

    r = client.post("/api/delete-attachment", json={"id": "12345", "key": "YOBO-1"})

    assert r.status_code == 200
    assert r.json() == {"ok": True}
    assert seen == {"id": "12345", "key": "YOBO-1"}


def test_db_scaffold_creates_ledger(tmp_path, monkeypatch):
    # init_db is idempotent and creates the _migrations ledger without app tables.
    dbfile = tmp_path / "t.db"
    monkeypatch.setattr(db, "DB_PATH", str(dbfile))
    db.init_db()
    db.init_db()  # second call must not error (idempotent)
    import sqlite3
    conn = sqlite3.connect(str(dbfile))
    tbls = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    conn.close()
    assert "_migrations" in tbls
