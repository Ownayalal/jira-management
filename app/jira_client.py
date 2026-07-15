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
# Don't route Jira through the local system/VPN proxy (e.g. Clash on 127.0.0.1:1082).
# Combined with a TUN route-exclude for the Jira IP, this makes API calls egress from
# the real (allowlisted) IP instead of the proxy exit node. Session only talks to Jira.
SESSION.trust_env = False
SESSION.headers.update({"Authorization": f"Bearer {TOKEN}", "Accept": "application/json",
                        "Content-Type": "application/json", "Accept-Encoding": "gzip"})
if Retry:
    _retry = Retry(total=5, backoff_factor=0.5, status_forcelist=[500, 502, 503, 504], allowed_methods=None)
    _adapter = HTTPAdapter(max_retries=_retry, pool_connections=20, pool_maxsize=20)
    SESSION.mount("https://", _adapter); SESSION.mount("http://", _adapter)

AI_STATUS_FIELD = "customfield_10606"   # "AI Status" (free-text) — used for the AI-triage tab
FIELDS = "summary,description,status,assignee,reporter,priority,issuetype,fixVersions,versions,components,labels,created,updated,duedate,resolution," + AI_STATUS_FIELD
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
        _CCACHE["list"] = names_; _CCACHE["t"] = time.monotonic()
        return names_
    except Exception:
        return _CCACHE["list"] or []   # transient failure: return last good value, don't cache empty


def component_options(selected=()):
    """<option>s for components; marks any in `selected` as selected (for the filter)."""
    sel = set(selected)
    return "".join(f'<option value="{esc(n)}"{" selected" if n in sel else ""}>{esc(n)}</option>'
                   for n in component_names())


_UCACHE = {"t": 0.0, "list": None}
def assignable_user_pairs():
    """[(username, displayName)] for users assignable on this project, sorted by name (600s cache)."""
    if _UCACHE["list"] is not None and (time.monotonic() - _UCACHE["t"]) < 600:
        return _UCACHE["list"]
    try:
        us = api_get(f"/rest/api/2/user/assignable/search?project={PROJECT}&maxResults=1000")
        seen, pairs = set(), []
        for u in sorted(us, key=lambda x: (x.get("displayName") or "").lower()):
            nm = u.get("name") or u.get("accountId") or ""
            if not nm or nm in seen:
                continue
            seen.add(nm)
            pairs.append((nm, u.get("displayName") or nm))
        _UCACHE["list"] = pairs; _UCACHE["t"] = time.monotonic()
        return pairs
    except Exception:
        return _UCACHE["list"] or []   # transient failure: keep last good value, don't cache empty


def assignable_users():
    """<option>s (value=username) for the create modal — nothing pre-selected. Output is unchanged from before."""
    return "".join(f'<option value="{esc(nm)}">{esc(dn)}</option>' for nm, dn in assignable_user_pairs())


def assignee_filter_options(selected=""):
    """<option>s for the assignee FILTER: an Unassigned sentinel + all users, pre-selecting `selected`."""
    out = f'<option value="__UNASSIGNED__"{" selected" if selected == "__UNASSIGNED__" else ""}>— Unassigned —</option>'
    for nm, dn in assignable_user_pairs():
        out += f'<option value="{esc(nm)}"{" selected" if nm == selected else ""}>{esc(dn)}</option>'
    return out


_TCACHE = {"t": 0.0, "list": None}
def issue_type_names():
    """List of the project's (non-subtask) issue type names (600s cache)."""
    if _TCACHE["list"] is not None and (time.monotonic() - _TCACHE["t"]) < 600:
        return _TCACHE["list"]
    try:
        pr = api_get(f"/rest/api/2/project/{PROJECT}")
        names_ = [t["name"] for t in pr.get("issueTypes", []) if not t.get("subtask")] or ["Story"]
        _TCACHE["list"] = names_; _TCACHE["t"] = time.monotonic()
        return names_
    except Exception:
        return _TCACHE["list"] or ["Story", "Task", "Bug"]


def project_issue_types():
    """<option>s for the create modal; defaults to Story. (Output unchanged from before.)"""
    names_ = issue_type_names()
    default = "Story" if "Story" in names_ else names_[0]
    return "".join(f'<option value="{esc(n)}"{" selected" if n == default else ""}>{esc(n)}</option>' for n in names_)


def type_filter_options(selected=()):
    """<option>s for the ticket-TYPE filter (multi), pre-selecting any in `selected`."""
    sel = set(selected)
    return "".join(f'<option value="{esc(n)}"{" selected" if n in sel else ""}>{esc(n)}</option>'
                   for n in issue_type_names())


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
        _AUCACHE["html"] = out; _AUCACHE["t"] = time.monotonic()
        return out
    except Exception:
        return _AUCACHE["html"] or ""


_AVOCACHE = {"t": 0.0, "html": None}
def all_version_options_grouped():
    """<optgroup> options for the version dropdowns (create + edit): EVERY non-archived version,
    grouped FIRST by released-or-not, THEN by component/product. All 'Unreleased · X' groups come
    before all 'Released · X' groups, so the two states are clearly separated."""
    if _AVOCACHE["html"] is not None and (time.monotonic() - _AVOCACHE["t"]) < 600:
        return _AVOCACHE["html"]
    try:
        vs = [v for v in api_get(f"/rest/api/2/project/{PROJECT}/versions") if not v.get("archived")]
        buckets = {}   # (released_bool, product) -> [names]
        for v in vs:
            n = v["name"]; prod = re.sub(r"\s+[0-9].*$", "", n) or "Other"
            buckets.setdefault((bool(v.get("released")), prod), []).append(n)
        out = ""
        for released in (False, True):                       # Unreleased section first, then Released
            for prod in sorted(p for (r, p) in buckets if r == released):
                label = ("Released · " if released else "Unreleased · ") + prod
                names_ = sorted(buckets[(released, prod)], key=_vkey)
                out += f'<optgroup label="{esc(label)}">' + "".join(f'<option value="{esc(n)}">{esc(n)}</option>' for n in names_) + "</optgroup>"
        _AVOCACHE["html"] = out; _AVOCACHE["t"] = time.monotonic()
        return out
    except Exception:
        return _AVOCACHE["html"] or ""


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


def do_set_summary(payload):
    key = payload.get("key"); summary = (payload.get("summary") or "").strip()
    if not key:
        return {"ok": False, "error": "missing issue key"}
    if not summary:
        return {"ok": False, "error": "Summary cannot be empty."}
    old = payload.get("old", "")
    api_put(f"/rest/api/2/issue/{key}", {"fields": {"summary": summary}})
    with open(EDIT_LOG, "a") as f:
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        f.write(f"{ts}\t{key}\tsummary\t[{old}]\t->\t[{summary}]\n")
    return {"ok": True, "now": summary, "old": old}


def do_set_description(payload):
    key = payload.get("key")
    if not key:
        return {"ok": False, "error": "missing issue key"}
    desc = payload.get("description")
    if desc is None:
        desc = ""
    api_put(f"/rest/api/2/issue/{key}", {"fields": {"description": desc}})
    with open(EDIT_LOG, "a") as f:
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        f.write(f"{ts}\t{key}\tdescription\t->\t[{len(desc)} chars]\n")
    return {"ok": True}


def do_transition(payload):
    """Move an issue to a target status via a single workflow transition (if one exists directly)."""
    key = payload.get("key"); target = (payload.get("status") or "").strip()
    if not key or not target:
        return {"ok": False, "error": "missing key or status"}
    data = api_get(f"/rest/api/2/issue/{key}/transitions")
    trans = data.get("transitions", [])
    match = next((t for t in trans if ((t.get("to") or {}).get("name") or "").lower() == target.lower()), None)
    if not match:
        avail = ", ".join(((t.get("to") or {}).get("name") or "?") for t in trans) or "(none)"
        return {"ok": False, "error": f"No direct transition to '{target}' from here. Available: {avail}"}
    r = SESSION.post(f"{JIRA_URL}/rest/api/2/issue/{key}/transitions",
                     json={"transition": {"id": match["id"]}}, timeout=60)
    if r.status_code >= 300:
        return {"ok": False, "status": r.status_code, "error": r.text[:300]}
    with open(EDIT_LOG, "a") as f:
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        f.write(f"{ts}\t{key}\tstatus\t->\t[{target}]\n")
    return {"ok": True, "now": target}


def do_set_assignee(payload):
    """Assign an issue to a user (empty/'__UNASSIGNED__' → unassign)."""
    key = payload.get("key")
    if not key:
        return {"ok": False, "error": "missing issue key"}
    name = (payload.get("assignee") or "").strip()
    unassign = (name == "" or name == "__UNASSIGNED__")
    api_put(f"/rest/api/2/issue/{key}",
            {"fields": {"assignee": None if unassign else {"name": name}}})
    # resolve display name for the response (best-effort)
    now = "" if unassign else next((dn for nm, dn in assignable_user_pairs() if nm == name), name)
    with open(EDIT_LOG, "a") as f:
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        f.write(f"{ts}\t{key}\tassignee\t->\t[{name or 'unassigned'}]\n")
    return {"ok": True, "now": now, "name": ("" if unassign else name)}


def issue_exists(key):
    """Cheap existence check (fetches only the key field) — lets the search add a
    `key =` clause safely, since a non-existent key would 400 the whole JQL."""
    if not key:
        return False
    try:
        api_get(f"/rest/api/2/issue/{key}?fields=key")
        return True
    except requests.exceptions.HTTPError as e:
        if e.response is not None and e.response.status_code == 404:
            return False
        raise


def issue_detail(key):
    """Description + attachments + comments for one issue — powers the description modal
    (inline images, comments). Attachments carry the id our /api/attachment proxy needs."""
    if not key:
        return {"ok": False, "error": "missing issue key"}
    data = api_get(f"/rest/api/2/issue/{key}?fields=description,attachment,comment,summary")
    f = data.get("fields", {})
    atts = [{"id": a.get("id"), "filename": a.get("filename"), "mime": a.get("mimeType") or "",
             "size": a.get("size")} for a in (f.get("attachment") or [])]
    comments = [{"author": (c.get("author") or {}).get("displayName") or "?",
                 "created": c.get("created") or "", "body": c.get("body") or ""}
                for c in ((f.get("comment") or {}).get("comments") or [])]
    return {"ok": True, "key": key, "summary": f.get("summary") or "",
            "description": f.get("description") or "", "attachments": atts, "comments": comments}


def add_comment(payload):
    """Post a comment to an issue."""
    key = payload.get("key"); body = (payload.get("body") or "").strip()
    if not key:
        return {"ok": False, "error": "missing issue key"}
    if not body:
        return {"ok": False, "error": "empty comment"}
    r = SESSION.post(f"{JIRA_URL}/rest/api/2/issue/{key}/comment", json={"body": body}, timeout=60)
    if r.status_code >= 300:
        return {"ok": False, "status": r.status_code, "error": r.text[:300]}
    c = r.json()
    return {"ok": True, "comment": {"author": (c.get("author") or {}).get("displayName") or "?",
                                    "created": c.get("created") or "", "body": c.get("body") or ""}}


def attachment_bytes(att_id):
    """Fetch an attachment's raw bytes (+ content-type) via our authenticated session,
    so the browser can display Jira-protected images. Returns (bytes, content_type) or None."""
    if not att_id or not str(att_id).isdigit():
        return None
    meta = api_get(f"/rest/api/2/attachment/{att_id}")
    url = meta.get("content")
    if not url:
        return None
    # Jira may return the content URL on a different scheme (http vs our https base);
    # trust only same-host URLs, then fetch via our configured base so auth + TLS match.
    parts = urllib.parse.urlsplit(url)
    if parts.netloc and parts.netloc != urllib.parse.urlsplit(JIRA_URL).netloc:
        return None
    r = SESSION.get(JIRA_URL + parts.path + (("?" + parts.query) if parts.query else ""), timeout=120)
    if r.status_code >= 300:
        return None
    ctype = meta.get("mimeType") or r.headers.get("Content-Type") or ""
    if not ctype or ctype == "application/octet-stream":
        import mimetypes
        ctype = mimetypes.guess_type(meta.get("filename") or "")[0] or "application/octet-stream"
    return r.content, ctype


# ── fix-version management (list / create / edit) ───────────────────────────
def list_versions_full():
    """Every version with id/name/released/archived/releaseDate — for the manage-versions modal (fresh, not cached)."""
    try:
        vs = api_get(f"/rest/api/2/project/{PROJECT}/versions")
    except Exception:
        return []
    return [{"id": v.get("id"), "name": v.get("name"),
             "released": bool(v.get("released")), "archived": bool(v.get("archived")),
             "releaseDate": v.get("releaseDate") or ""} for v in vs]


def version_stats(vid):
    """Ticket counts for one version: total (fixVersion) + resolved/unresolved split → progress bar."""
    if not vid:
        return {"ok": False, "error": "missing version id"}
    rc = api_get(f"/rest/api/2/version/{vid}/relatedIssueCounts")
    uc = api_get(f"/rest/api/2/version/{vid}/unresolvedIssueCount")
    total = int(rc.get("issuesFixedCount") or 0)
    unresolved = int(uc.get("issuesUnresolvedCount") or 0)
    resolved = max(0, total - unresolved)
    return {"ok": True, "total": total, "resolved": resolved, "unresolved": unresolved}


def versions_page_data():
    """All versions grouped by product (name minus trailing version number), newest first,
    for the dedicated /versions page. Counts are fetched lazily by the client per card."""
    try:
        vs = api_get(f"/rest/api/2/project/{PROJECT}/versions")
    except Exception:
        return []
    # Preserve Jira's own version sequence (so manual drag-reorders persist and show through).
    groups = {}
    for v in vs:
        name = v.get("name") or ""
        prod = re.sub(r"\s+[0-9].*$", "", name).strip() or "Other"
        groups.setdefault(prod, []).append({
            "id": v.get("id"), "name": name,
            "released": bool(v.get("released")), "archived": bool(v.get("archived")),
            "releaseDate": v.get("releaseDate") or "",
            "description": v.get("description") or "",
        })
    return [{"product": prod, "versions": groups[prod]} for prod in sorted(groups)]


def do_move_version(payload):
    """Reorder a version in the project sequence. `after` = id of the version it should follow
    (drag-drop); or `position` = First/Last/Earlier/Later."""
    vid = payload.get("id")
    if not vid:
        return {"ok": False, "error": "missing version id"}
    if payload.get("after"):
        body = {"after": f"{JIRA_URL}/rest/api/2/version/{payload['after']}"}
    elif payload.get("position"):
        body = {"position": payload["position"]}
    else:
        return {"ok": False, "error": "need 'after' or 'position'"}
    r = SESSION.post(f"{JIRA_URL}/rest/api/2/version/{vid}/move", json=body, timeout=60)
    if r.status_code >= 300:
        return {"ok": False, "status": r.status_code, "error": r.text[:400]}
    _invalidate_version_caches()
    return {"ok": True}


def workload_data(include_closed=False):
    """Per-assignee ticket counts + status breakdown (active tickets by default).
    One paginated pass over the project; aggregated in-process."""
    jql = f"project = {PROJECT}"
    if not include_closed:
        jql += " AND status not in (Done, Cancelled)"
    start, total, issues = 0, 1, []
    while start < total:
        q = urllib.parse.urlencode({"jql": jql, "maxResults": 1000, "startAt": start,
                                    "fields": "assignee,status"})
        d = api_get(f"/rest/api/2/search?{q}")
        batch = d.get("issues", [])
        total = d.get("total", len(batch))
        if not batch:
            break
        issues.extend(batch)
        start += len(batch)
    agg = {}
    for it in issues:
        f = it["fields"]; a = f.get("assignee")
        nm = (a or {}).get("name") or "__UNASSIGNED__"
        dn = (a or {}).get("displayName") or "Unassigned"
        e = agg.setdefault(nm, {"name": nm, "display": dn, "total": 0, "statuses": {}})
        st = f["status"]["name"]
        e["total"] += 1
        e["statuses"][st] = e["statuses"].get(st, 0) + 1
    # assigned first (by load desc), Unassigned last
    rows = sorted(agg.values(), key=lambda x: (x["name"] == "__UNASSIGNED__", -x["total"]))
    return rows


def do_delete_version(payload):
    """Delete a version. Optionally re-point its issues' fixVersion to another version first."""
    vid = payload.get("id")
    if not vid:
        return {"ok": False, "error": "missing version id"}
    params = {}
    move_to = payload.get("moveFixIssuesTo")
    if move_to:
        params["moveFixIssuesTo"] = f"{JIRA_URL}/rest/api/2/version/{move_to}"
    q = ("?" + urllib.parse.urlencode(params)) if params else ""
    r = SESSION.delete(f"{JIRA_URL}/rest/api/2/version/{vid}{q}", timeout=60)
    if r.status_code >= 300:
        return {"ok": False, "status": r.status_code, "error": r.text[:400]}
    _invalidate_version_caches()
    with open(EDIT_LOG, "a") as f:
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        f.write(f"{ts}\t{vid}\tDELETE_VERSION\t\tmove_to={move_to or '-'}\n")
    return {"ok": True}


def _invalidate_version_caches():
    for c in (_VCACHE, _AVCACHE, _AUCACHE):
        c["t"] = 0.0


def do_create_version(payload):
    name = (payload.get("name") or "").strip()
    if not name:
        return {"ok": False, "error": "Version name is required."}
    body = {"name": name, "project": PROJECT, "released": bool(payload.get("released"))}
    if payload.get("releaseDate"):
        body["releaseDate"] = payload["releaseDate"]
    if payload.get("description"):
        body["description"] = payload["description"]
    r = SESSION.post(f"{JIRA_URL}/rest/api/2/version", json=body, timeout=60)
    if r.status_code >= 300:
        return {"ok": False, "status": r.status_code, "error": r.text[:400]}
    _invalidate_version_caches()
    with open(EDIT_LOG, "a") as f:
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        f.write(f"{ts}\t-\tCREATE_VERSION\t\t{name}\n")
    return {"ok": True, "version": r.json()}


def do_update_version(payload):
    vid = payload.get("id")
    if not vid:
        return {"ok": False, "error": "missing version id"}
    body = {}
    for k in ("name", "released", "archived", "releaseDate", "description"):
        if k in payload and payload[k] is not None:
            body[k] = payload[k]
    if "name" in body:
        body["name"] = (body["name"] or "").strip()
        if not body["name"]:
            return {"ok": False, "error": "Version name cannot be empty."}
    r = SESSION.put(f"{JIRA_URL}/rest/api/2/version/{vid}", json=body, timeout=60)
    if r.status_code >= 300:
        return {"ok": False, "status": r.status_code, "error": r.text[:400]}
    _invalidate_version_caches()
    with open(EDIT_LOG, "a") as f:
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        f.write(f"{ts}\t{vid}\tUPDATE_VERSION\t\t{body}\n")
    return {"ok": True, "version": r.json()}


# ── cache warming (called at app startup) ───────────────────────────────────
_META_FNS = (project_versions, all_versions, component_names, assignable_users,
             project_issue_types, all_unreleased_version_options, all_version_options_grouped)
def warm_caches(force=False):
    """Prime the metadata caches so page renders never wait on these calls."""
    if force:
        for c in (_VCACHE, _AVCACHE, _CCACHE, _UCACHE, _TCACHE, _AUCACHE, _AVOCACHE):
            c["t"] = 0.0
    for fn in _META_FNS:
        try: fn()
        except Exception: pass
