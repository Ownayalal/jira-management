"""The Jira REST layer — session, retry, metadata caches, reads and writes.

This is a straight extraction of the logic that used to live in live_server.py;
behaviour is intentionally unchanged (same endpoints, same caches, same audit log).
"""
import re, time, html, datetime, warnings, urllib.parse
import requests
from requests.adapters import HTTPAdapter
try:
    from urllib3.util.retry import Retry
except Exception:
    Retry = None

from .config import JIRA_URL, TOKEN, PROJECT, EDIT_LOG

warnings.filterwarnings("ignore")

SESSION = requests.Session()   # connection pool -> keep-alive (no per-call TLS handshake)
SESSION.headers.update({"Authorization": f"Bearer {TOKEN}", "Accept": "application/json",
                        "Content-Type": "application/json", "Accept-Encoding": "gzip"})
if Retry:
    _retry = Retry(total=5, backoff_factor=0.5, status_forcelist=[500, 502, 503, 504], allowed_methods=None)
    _adapter = HTTPAdapter(max_retries=_retry, pool_connections=20, pool_maxsize=20)
    SESSION.mount("https://", _adapter); SESSION.mount("http://", _adapter)

FIELDS = "summary,description,status,assignee,reporter,priority,issuetype,fixVersions,versions,components,labels,created,updated,duedate,resolution"
STATUS_COLORS = {"New":"#42526e","Assigned":"#5243aa","In Progress":"#0052cc","Ready for Code Review":"#0747a6",
    "Ready for Test":"#6554c0","Under Testing":"#ff8b00","Ready for Deploy":"#00857a","Pending Verification":"#008da6",
    "Done":"#006644","Cancelled":"#97a0af"}
PRI_COLORS = {"1 - Highest":"#cd1317","2 - High":"#d04437","3 - Medium":"#e2900f","4 - Low":"#57a55a","5 - Lowest":"#7a869a"}


def api_get(path):
    r = SESSION.get(f"{JIRA_URL}{path}", timeout=60)
    r.raise_for_status()
    return r.json()


def api_put(path, body):
    # Idempotent (sets the same fixVersion), so pooled retries are safe.
    r = SESSION.put(f"{JIRA_URL}{path}", json=body, timeout=60)
    r.raise_for_status()
    return r.status_code


def jira_search(jql, maxr=200):
    q = urllib.parse.urlencode({"jql": jql, "maxResults": maxr, "fields": FIELDS})
    return api_get(f"/rest/api/2/search?{q}")


_FCACHE = {"t": 0.0, "list": None}
def favourite_filters():
    """The user's starred Jira filters (name + jql), cached 600s."""
    if _FCACHE["list"] is not None and (time.monotonic() - _FCACHE["t"]) < 600:
        return _FCACHE["list"]
    try:
        data = api_get("/rest/api/2/filter/favourite")
        favs = [{"name": f.get("name", "?"), "jql": f.get("jql", "")} for f in data if f.get("jql")]
    except Exception:
        favs = []
    _FCACHE["list"] = favs; _FCACHE["t"] = time.monotonic()
    return favs


def _vkey(n):
    # All-string key (numeric chunks zero-padded) so mixed names never crash the sort.
    return [f"{int(x):06d}" if x.isdigit() else x for x in re.split(r"[.\s]", n)]


_AVCACHE = {"t": 0.0, "list": None}
def all_versions():
    """All non-archived version names (any product), 600s cache."""
    if _AVCACHE["list"] is not None and (time.monotonic() - _AVCACHE["t"]) < 600:
        return _AVCACHE["list"]
    vs = [v["name"] for v in api_get(f"/rest/api/2/project/{PROJECT}/versions") if not v.get("archived")]
    _AVCACHE["list"] = vs; _AVCACHE["t"] = time.monotonic()
    return vs


_VCACHE = {"t": 0.0, "html": None}
def project_versions():
    """Unreleased Merchant Portal versions only, for the edit dropdown (600s cache)."""
    if _VCACHE["html"] is not None and (time.monotonic() - _VCACHE["t"]) < 600:
        return _VCACHE["html"]
    vs = api_get(f"/rest/api/2/project/{PROJECT}/versions")
    vs = [v for v in vs if not v.get("archived") and not v.get("released")
          and v["name"].startswith("Merchant Portal")]
    names_sorted = sorted((v["name"] for v in vs), key=_vkey)
    out = "".join(f'<option value="{esc(n)}">{esc(n)}</option>' for n in names_sorted)
    _VCACHE["html"] = out; _VCACHE["t"] = time.monotonic()
    return out


_CCACHE = {"t": 0.0, "list": None}
def component_names():
    """Sorted list of every component name in the project (600s cache)."""
    if _CCACHE["list"] is not None and (time.monotonic() - _CCACHE["t"]) < 600:
        return _CCACHE["list"]
    try:
        names_ = sorted(c["name"] for c in api_get(f"/rest/api/2/project/{PROJECT}/components"))
    except Exception:
        names_ = []
    _CCACHE["list"] = names_; _CCACHE["t"] = time.monotonic()
    return names_


def component_options(selected=()):
    """<option>s for components; marks any in `selected` as selected (for the filter)."""
    sel = set(selected)
    return "".join(f'<option value="{esc(n)}"{" selected" if n in sel else ""}>{esc(n)}</option>'
                   for n in component_names())


_UCACHE = {"t": 0.0, "html": None}
def assignable_users():
    """<option>s (value=username) for users assignable on this project (600s cache)."""
    if _UCACHE["html"] is not None and (time.monotonic() - _UCACHE["t"]) < 600:
        return _UCACHE["html"]
    try:
        us = api_get(f"/rest/api/2/user/assignable/search?project={PROJECT}&maxResults=1000")
        seen, opts = set(), []
        for u in sorted(us, key=lambda x: (x.get("displayName") or "").lower()):
            nm = u.get("name") or u.get("accountId") or ""
            if not nm or nm in seen:
                continue
            seen.add(nm)
            opts.append(f'<option value="{esc(nm)}">{esc(u.get("displayName") or nm)}</option>')
        out = "".join(opts)
    except Exception:
        out = ""
    _UCACHE["html"] = out; _UCACHE["t"] = time.monotonic()
    return out


_TCACHE = {"t": 0.0, "html": None}
def project_issue_types():
    """<option>s for the project's (non-subtask) issue types; defaults to Story (600s cache)."""
    if _TCACHE["html"] is not None and (time.monotonic() - _TCACHE["t"]) < 600:
        return _TCACHE["html"]
    try:
        pr = api_get(f"/rest/api/2/project/{PROJECT}")
        names_ = [t["name"] for t in pr.get("issueTypes", []) if not t.get("subtask")] or ["Story"]
    except Exception:
        names_ = ["Story", "Task", "Bug"]
    default = "Story" if "Story" in names_ else names_[0]
    out = "".join(f'<option value="{esc(n)}"{" selected" if n == default else ""}>{esc(n)}</option>' for n in names_)
    _TCACHE["html"] = out; _TCACHE["t"] = time.monotonic()
    return out


_AUCACHE = {"t": 0.0, "html": None}
def all_unreleased_version_options():
    """<optgroup> options for EVERY unreleased (non-archived) version, grouped by product — for the create form."""
    if _AUCACHE["html"] is not None and (time.monotonic() - _AUCACHE["t"]) < 600:
        return _AUCACHE["html"]
    try:
        vs = [v["name"] for v in api_get(f"/rest/api/2/project/{PROJECT}/versions")
              if not v.get("archived") and not v.get("released")]
        groups = {}
        for n in vs:
            g = re.sub(r"\s+[0-9].*$", "", n) or "Other"
            groups.setdefault(g, []).append(n)
        out = ""
        for g in sorted(groups):
            out += f'<optgroup label="{esc(g)}">'
            out += "".join(f'<option value="{esc(n)}">{esc(n)}</option>' for n in sorted(groups[g], key=_vkey))
            out += "</optgroup>"
    except Exception:
        out = ""
    _AUCACHE["html"] = out; _AUCACHE["t"] = time.monotonic()
    return out


def esc(x): return html.escape(str(x)) if x is not None else ""
def fmt_dt(s):
    if not s: return ""
    try: return datetime.datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").strftime("%Y-%m-%d %H:%M")
    except Exception: return esc(s[:16])
def names(lst, key="name"): return ", ".join(esc(i.get(key,"")) for i in (lst or []))
def user(u): return esc(u["displayName"]) if u else "—"


# ── writes ────────────────────────────────────────────────────────────────
def do_set_fixversion(payload):
    key = payload["key"]; name = payload["name"]; old = payload.get("old", "")
    # Single write call. Trust HTTP 204; the page already knows the old value.
    api_put(f"/rest/api/2/issue/{key}", {"fields": {"fixVersions": [{"name": name}]}})
    with open(EDIT_LOG, "a") as f:
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        f.write(f"{ts}\t{key}\tfixVersion\t[{old}]\t->\t[{name}]\n")
    return {"ok": True, "now": name, "old": old}


def do_set_fixversion_bulk(payload):
    name = payload["name"]; keys = payload.get("keys", [])
    results = []
    for k in keys:
        try:
            r = do_set_fixversion({"key": k, "name": name}); results.append({"key": k, **r})
        except requests.exceptions.HTTPError as e:
            results.append({"key": k, "ok": False, "status": e.response.status_code, "error": e.response.text[:200]})
        except Exception as e:
            results.append({"key": k, "ok": False, "error": str(e)})
    return {"ok": all(r.get("ok") for r in results), "results": results}


def do_create_issue(payload):
    summary = (payload.get("summary") or "").strip()
    if not summary:
        return {"ok": False, "error": "Summary is required."}
    fields = {"project": {"key": PROJECT}, "summary": summary,
              "issuetype": {"name": payload.get("issuetype") or "Task"}}
    desc = (payload.get("description") or "").strip()
    if desc:
        fields["description"] = desc
    if payload.get("fixVersion"):
        fields["fixVersions"] = [{"name": payload["fixVersion"]}]
    comps = payload.get("components") or []
    if isinstance(comps, str):
        comps = [comps]
    comps = [c for c in comps if c]
    if comps:
        fields["components"] = [{"name": c} for c in comps]
    if payload.get("assignee"):
        fields["assignee"] = {"name": payload["assignee"]}
    r = SESSION.post(f"{JIRA_URL}/rest/api/2/issue", json={"fields": fields}, timeout=60)
    if r.status_code >= 300:
        return {"ok": False, "status": r.status_code, "error": r.text[:400]}
    key = r.json().get("key")
    with open(EDIT_LOG, "a") as f:
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        f.write(f"{ts}\t{key}\tCREATE\t{fields['issuetype']['name']}\t{summary}\n")
    return {"ok": True, "key": key}


def do_attach(key, filename, data):
    # Own request (not SESSION): must NOT send the session's application/json header;
    # requests sets the multipart Content-Type itself when files= is used.
    if not key:
        return {"ok": False, "error": "missing issue key"}
    headers = {"Authorization": f"Bearer {TOKEN}", "X-Atlassian-Token": "no-check", "Accept": "application/json"}
    r = requests.post(f"{JIRA_URL}/rest/api/2/issue/{key}/attachments", headers=headers,
                      files={"file": (filename or "upload.bin", data)}, timeout=120)
    if r.status_code >= 300:
        return {"ok": False, "status": r.status_code, "error": r.text[:300]}
    return {"ok": True}


# ── cache warming (called at app startup) ───────────────────────────────────
_META_FNS = (project_versions, all_versions, component_names, assignable_users,
             project_issue_types, all_unreleased_version_options)
def warm_caches(force=False):
    """Prime the metadata caches so page renders never wait on these calls."""
    if force:
        for c in (_VCACHE, _AVCACHE, _CCACHE, _UCACHE, _TCACHE, _AUCACHE):
            c["t"] = 0.0
    for fn in _META_FNS:
        try: fn()
        except Exception: pass
