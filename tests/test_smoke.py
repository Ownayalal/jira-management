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
import sys
import urllib.parse

import pytest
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
    raise AssertionError(f"unexpected api_get path: {path}")


def _clear_caches(mod):
    for name in ("_VCACHE", "_AVCACHE", "_AVMCACHE", "_AVOCACHE", "_CCACHE", "_UCACHE", "_TCACHE", "_AUCACHE", "_FCACHE"):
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
# from live_server's unreleased-Merchant-Portal-only lists. All remaining fragments still match.
FRAGMENT_KEYS = ["chips", "opts", "qvbtns", "maxopts",
                 "comp_filter_opts", "comp_opts", "user_opts", "type_opts",
                 "errbanner", "clear_cta", "countinfo"]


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
    assert 'id="desc-open-tab"' in body
    assert '<div id="summaryLookupModal" class="modal-bg">' in body
    assert 'id="summaryLookupModal" class="modal-bg" onclick=' not in body
    assert 'id="nt-link-type"' in body
    assert 'id="nt-link-target"' in body
    assert 'id="nt-link-list"' in body
    assert '<option value="Blocked">Blocked</option>' in body
    assert '"Blocked": "#c0173e"' in body or '"Blocked":"#c0173e"' in body


def test_max_is_clamped():
    r = client.get("/?max=999999")
    assert r.status_code == 200
    assert 'value="1000" selected' in r.text  # clamped to the max option


def test_static_css_served():
    r = client.get("/static/css/app.css")
    assert r.status_code == 200
    assert "text/css" in r.headers["content-type"]
    assert ":root" in r.text
    assert "#toast" in r.text and "z-index:1000" in r.text
    assert "select.lnk-type" in r.text
    assert ".ts-wrapper.lnk-type" in r.text
    assert ".modal-detail" in r.text
    assert ".act-change{display:flex" in r.text


def test_static_js_served():
    r = client.get("/static/js/app.js")
    assert r.status_code == 200
    assert "const rows=" in r.text
    assert "noteDescModalClosed" in r.text
    assert "visibleCheckedRows" in r.text
    assert "initBulkSelects" in r.text
    assert "runProgressList" in r.text
    assert "_groupResolvedByStatus" in r.text
    assert "setLookupCopy" in r.text
    assert "syncVersionOptions" in r.text
    assert "syncComponentOptions" in r.text
    assert "summary-lookup-table" in r.text
    assert "openDescEditTab" in r.text
    assert "ticketEdit:" in r.text
    assert "function initModalSelect" in r.text
    assert "modalTSinit" not in r.text
    assert "function setupNewLinks" in r.text
    assert "function addNewLink" in r.text
    assert "/api/link-issue" in r.text
    assert "link(s) created" in r.text
    assert "function _lookupCandidateCard" in r.text
    assert "lookup-candidate-grid" in r.text
    assert "lookup-ambiguous-detail" in r.text
    assert "function renderActivity" in r.text
    assert "desc-activity" in r.text
    assert "function ensureRequiredStatuses" in r.text
    assert '"Blocked":"#c0173e"' in r.text
    assert "function statusTransitionHint" in r.text
    assert "reset through Blocked automatically" in r.text
    assert "function applyRowStatus" in r.text
    assert "function statusSortIndex" in r.text
    assert "dataset.status" in r.text
    assert "sortCellValue" in r.text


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
    assert "teLoadCached" in r.text
    assert "Jira returned an empty description" in r.text


def test_versions_page_selects_use_tomselect():
    r = client.get("/versions")
    assert r.status_code == 200
    body = r.text
    assert "/static/vendor/tom-select.complete.min.js" in body
    assert 'id="vprod"' in body
    assert 'id="vstatus"' in body


def test_versions_js_initializes_tomselect_dropdowns():
    r = client.get("/static/js/versions.js")
    assert r.status_code == 200
    assert "function initVersionSelects" in r.text
    assert "new TomSelect" in r.text
    assert "function initMoveSelect" in r.text
    assert "function selectVal" in r.text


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
    assert 'id="tempo-results"' in body
    assert "/static/js/tempo.js" in body
    assert "Move Selected Date Range" not in body
    assert 'id="tempo-move-btn"' not in body


def test_tempo_js_served():
    r = client.get("/static/js/tempo.js")
    assert r.status_code == 200
    assert "loadTempo" in r.text
    assert "addTempo" in r.text
    assert "minutes" in r.text
    assert "validateTempoIssue" in r.text
    assert "/api/tempo-worklogs" in r.text
    assert "/api/tempo-worklog" in r.text
    assert "/api/issue-exists/" in r.text
    assert "/api/ticket-suggest" in r.text
    assert "selectTempoIssue" in r.text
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
    assert 'value="API" selected' in data["filterOptions"]
    assert 'value="UI"' in data["options"]


def test_version_cache_invalidation_clears_stored_values():
    jc._AVOCACHE["t"] = 123.0
    jc._AVOCACHE["html"] = "<option>stale</option>"
    jc._AVMCACHE["t"] = 123.0
    jc._AVMCACHE["list"] = [("stale", False)]

    jc.invalidate_version_caches()

    assert jc._AVOCACHE["html"] is None
    assert jc._AVMCACHE["list"] is None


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

    result = jc.do_create_issue({"summary": "Daily insight message", "issuetype": "Epic"})

    assert result == {"ok": True, "key": "YOBO-10"}
    assert seen["body"]["fields"]["customfield_10103"] == "Daily insight message"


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
    def fake_attach(key, filename, data, size=None):
        seen.update(key=key, filename=filename, n=len(data.read()), size=size)
        return {"ok": True}
    monkeypatch.setattr(jc, "do_attach", fake_attach)
    r = client.post("/api/attach?key=YOBO-1", content=b"filebytes",
                    headers={"X-Filename": "report%20final.pdf"})
    assert r.status_code == 200
    assert seen["key"] == "YOBO-1"
    assert seen["filename"] == "report final.pdf"  # URL-decoded
    assert seen["n"] == len(b"filebytes")
    assert seen["size"] == len(b"filebytes")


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
