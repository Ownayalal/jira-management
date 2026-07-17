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

import pytest
from fastapi.testclient import TestClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import jira_client as jc
from app import rendering, db
from app.main import app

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
    for name in ("_VCACHE", "_AVCACHE", "_CCACHE", "_UCACHE", "_TCACHE", "_AUCACHE", "_FCACHE"):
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
FRAGMENT_KEYS = ["chips", "opts", "vfopts", "qvbtns", "maxopts",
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
    # scalar auto-escaping is active (Jinja), page is not blank
    assert 'Create ticket' in body
    assert 'Paste list' in body


def test_max_is_clamped():
    r = client.get("/?max=999999")
    assert r.status_code == 200
    assert 'value="1000" selected' in r.text  # clamped to the max option


def test_static_css_served():
    r = client.get("/static/css/app.css")
    assert r.status_code == 200
    assert "text/css" in r.headers["content-type"]
    assert ":root" in r.text


def test_static_js_served():
    r = client.get("/static/js/app.js")
    assert r.status_code == 200
    assert "const rows=" in r.text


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
        if path == "/rest/api/2/issue/YOBO-9?fields=summary,status,assignee":
            return {
                "key": "YOBO-9",
                "fields": {
                    "summary": "Pasted issue key",
                    "status": {"name": "New"},
                    "assignee": {"displayName": "Bob B"},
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
    def fake_attach(key, filename, data):
        seen.update(key=key, filename=filename, n=len(data))
        return {"ok": True}
    monkeypatch.setattr(jc, "do_attach", fake_attach)
    r = client.post("/api/attach?key=YOBO-1", content=b"filebytes",
                    headers={"X-Filename": "report%20final.pdf"})
    assert r.status_code == 200
    assert seen["key"] == "YOBO-1"
    assert seen["filename"] == "report final.pdf"  # URL-decoded
    assert seen["n"] == len(b"filebytes")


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
