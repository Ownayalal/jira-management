"""The Jira REST layer — session, retry, metadata caches, reads and writes.

This is a straight extraction of the logic that used to live in live_server.py;
behaviour is intentionally unchanged (same endpoints, same caches, same audit log).
"""
import re, time, html, datetime, warnings, urllib.parse, json, os, threading
from difflib import SequenceMatcher
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from requests.adapters import HTTPAdapter
try:
    from urllib3.util.retry import Retry
except Exception:
    Retry = None

from .config import JIRA_URL, TOKEN, PROJECT, EDIT_LOG, LOGS_DIR, env_val

warnings.filterwarnings("ignore")

SESSION = requests.Session()   # connection pool -> keep-alive (no per-call TLS handshake)
# Don't route Jira through the local system/VPN proxy (e.g. Clash on 127.0.0.1:1082).
# Combined with a TUN route-exclude for the Jira IP, this makes API calls egress from
# the real (allowlisted) IP instead of the proxy exit node. Session only talks to Jira.
SESSION.trust_env = False
SESSION.headers.update({"Authorization": f"Bearer {TOKEN}", "Accept": "application/json",
                        "Content-Type": "application/json", "Accept-Encoding": "gzip"})
UPLOAD_SESSION = requests.Session()
UPLOAD_SESSION.trust_env = False
UPLOAD_SESSION.headers.update({"Authorization": f"Bearer {TOKEN}", "Accept": "application/json",
                               "Accept-Encoding": "gzip", "X-Atlassian-Token": "no-check"})
if Retry:
    _retry = Retry(
        total=5,
        backoff_factor=0.5,
        status_forcelist=[500, 502, 503, 504],
        allowed_methods=frozenset(["HEAD", "GET", "PUT", "DELETE", "OPTIONS"]),
    )
    _adapter = HTTPAdapter(max_retries=_retry, pool_connections=20, pool_maxsize=20)
    SESSION.mount("https://", _adapter); SESSION.mount("http://", _adapter)
    _upload_adapter = HTTPAdapter(max_retries=_retry, pool_connections=8, pool_maxsize=8)
    UPLOAD_SESSION.mount("https://", _upload_adapter); UPLOAD_SESSION.mount("http://", _upload_adapter)

EPIC_NAME_FIELD = env_val("JIRA_EPIC_NAME_FIELD", "customfield_10103")
LIST_FIELDS = "summary,status,assignee,reporter,priority,issuetype,fixVersions,components,labels,issuelinks,created,updated,duedate,resolution"
DETAIL_FIELDS = "description,attachment,comment,summary,issuelinks,status,priority,issuetype,assignee,fixVersions,components,created,creator"
FIELDS = LIST_FIELDS
STATUS_COLORS = {"New":"#42526e","Ready for Dev":"#a05a00","Assigned":"#5243aa","In Progress":"#0052cc","Ready for Code Review":"#0747a6",
    "Ready for Test":"#6554c0","Under Testing":"#ff8b00","Ready for Deploy":"#00857a","Prod Testing":"#087e9b","Prod Tested":"#007f73",
    "Pending Verification":"#008da6","Blocked":"#c0173e","Done":"#006644","Cancelled":"#97a0af"}
PRI_COLORS = {"1 - Highest":"#cd1317","2 - High":"#d04437","3 - Medium":"#e2900f","4 - Low":"#57a55a","5 - Lowest":"#7a869a"}
TEMPO_CONFIRM = "MOVE_TEMPO_DATES"
STATUS_FALLBACK_COLORS = ["#42526e", "#0052cc", "#6554c0", "#008da6", "#00857a", "#ff8b00", "#c0173e", "#006644", "#97a0af"]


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
    q = urllib.parse.urlencode({"jql": jql, "maxResults": maxr, "fields": LIST_FIELDS})
    return api_get(f"/rest/api/2/search?{q}")


_SCACHE = {"t": 0.0, "list": None}
def project_status_names():
    """Statuses available to this project from Jira metadata, preserving local workflow order first."""
    if _SCACHE["list"] is not None and (time.monotonic() - _SCACHE["t"]) < 600:
        return _SCACHE["list"]
    seen = set()
    names = []
    try:
        data = api_get(f"/rest/api/2/project/{PROJECT}/statuses")
        for issue_type in data or []:
            for status in issue_type.get("statuses") or []:
                nm = (status.get("name") or "").strip()
                if nm and nm not in seen:
                    seen.add(nm); names.append(nm)
    except Exception:
        names = []
    ordered = [s for s in STATUS_COLORS if s in seen]
    extra = sorted(s for s in names if s not in STATUS_COLORS)
    if not ordered and not extra:
        ordered = list(STATUS_COLORS)
    _SCACHE["list"] = ordered + extra
    _SCACHE["t"] = time.monotonic()
    return _SCACHE["list"]


def create_status_names(issue_type):
    """Use actual type-specific metadata; never invent choices on read failure."""
    data = api_get(f"/rest/api/2/project/{PROJECT}/statuses")
    for item in data or []:
        if (item.get("name") or "").casefold() == issue_type.casefold():
            names = {s["name"].strip() for s in item.get("statuses") or [] if s.get("name", "").strip()}
            return [s for s in STATUS_COLORS if s in names] + sorted(names - STATUS_COLORS.keys())
    return []


def status_colors_for(statuses=()):
    out = dict(STATUS_COLORS)
    for i, status in enumerate(statuses or []):
        if status and status not in out:
            out[status] = STATUS_FALLBACK_COLORS[i % len(STATUS_FALLBACK_COLORS)]
    return out


def _parse_day(value):
    if isinstance(value, datetime.date):
        return value
    return datetime.date.fromisoformat(str(value))


def _parse_worklog_started(value):
    return datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%f%z")


def _format_worklog_started(value):
    return value.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + value.strftime("%z")


def _same_jira_user(author, myself):
    candidates = {author.get("name"), author.get("key"), author.get("accountId"), author.get("emailAddress")}
    expected = {myself.get("name"), myself.get("key"), myself.get("accountId"), myself.get("emailAddress")}
    return bool((candidates - {None, ""}) & (expected - {None, ""}))


def _tempo_search_issues(date_from, date_to):
    jql = (
        'worklogAuthor = currentUser() '
        f'AND worklogDate >= "{date_from.isoformat()}" '
        f'AND worklogDate <= "{date_to.isoformat()}" '
        "ORDER BY key"
    )
    issues, start_at = [], 0
    while True:
        q = urllib.parse.urlencode({
            "jql": jql,
            "fields": "key,summary",
            "startAt": start_at,
            "maxResults": 100,
        })
        data = api_get(f"/rest/api/2/search?{q}")
        issues.extend(data.get("issues", []))
        start_at += data.get("maxResults", 0)
        if start_at >= data.get("total", 0):
            return issues


def _tempo_issue_worklogs(issue_key):
    worklogs, start_at = [], 0
    while True:
        data = api_get(f"/rest/api/2/issue/{issue_key}/worklog?startAt={start_at}&maxResults=1000")
        worklogs.extend(data.get("worklogs", []))
        start_at += data.get("maxResults", 0)
        if start_at >= data.get("total", 0):
            return worklogs


def _tempo_collect_worklogs(date_from, date_to, offset_days=-7):
    date_from = _parse_day(date_from)
    date_to = _parse_day(date_to)
    if date_to < date_from:
        raise ValueError("to date must be on or after from date")
    offset_days = int(offset_days)
    myself = api_get("/rest/api/2/myself")
    issues = _tempo_search_issues(date_from, date_to)
    rows = []

    def collect_issue(issue):
        key = issue["key"]
        summary = (issue.get("fields") or {}).get("summary") or ""
        issue_rows = []
        for wl in _tempo_issue_worklogs(key):
            started = wl.get("started")
            if not started or not _same_jira_user(wl.get("author") or {}, myself):
                continue
            old_dt = _parse_worklog_started(started)
            old_day = old_dt.date()
            if date_from <= old_day <= date_to:
                new_dt = old_dt + datetime.timedelta(days=offset_days)
                seconds = wl.get("timeSpentSeconds") or 0
                issue_rows.append({
                    "issue": key,
                    "issueUrl": f"{JIRA_URL}/browse/{key}",
                    "summary": summary,
                    "id": str(wl["id"]),
                    "oldStarted": started,
                    "newStarted": _format_worklog_started(new_dt),
                    "date": old_day.isoformat(),
                    "targetDate": new_dt.date().isoformat(),
                    "seconds": seconds,
                    "hours": round(seconds / 3600, 2),
                    "comment": wl.get("comment") or "",
                    "visibility": wl.get("visibility"),
                    "raw": wl,
                })
        return issue_rows

    if issues:
        workers = min(8, len(issues))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for future in as_completed(pool.submit(collect_issue, issue) for issue in issues):
                rows.extend(future.result())
    rows.sort(key=lambda r: (r["oldStarted"], r["issue"], r["id"]))
    return myself, issues, rows


def _tempo_daily(rows):
    days = {}
    for row in rows:
        day = days.setdefault(row["date"], {"date": row["date"], "count": 0, "seconds": 0, "hours": 0.0})
        day["count"] += 1
        day["seconds"] += row["seconds"]
    out = []
    for day in sorted(days.values(), key=lambda d: d["date"]):
        day["hours"] = round(day["seconds"] / 3600, 2)
        out.append(day)
    return out


def _tempo_backup(rows, payload, myself):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = os.path.join(LOGS_DIR, f"tempo-worklog-move-{stamp}.json")
    body = {
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "jira_url": JIRA_URL,
        "user": {
            "name": myself.get("name"),
            "key": myself.get("key"),
            "emailAddress": myself.get("emailAddress"),
        },
        "args": payload,
        "moves": rows,
    }
    with open(path, "w") as f:
        json.dump(body, f, indent=2, sort_keys=True)
    return path


def tempo_worklogs_payload(date_from, date_to, offset_days=-7):
    myself, issues, rows = _tempo_collect_worklogs(date_from, date_to, offset_days)
    seconds = sum(r["seconds"] for r in rows)
    return {
        "ok": True,
        "user": {"name": myself.get("name"), "displayName": myself.get("displayName") or myself.get("name")},
        "issuesMatched": len(issues),
        "offsetDays": int(offset_days),
        "totals": {"count": len(rows), "seconds": seconds, "hours": round(seconds / 3600, 2)},
        "daily": _tempo_daily(rows),
        "worklogs": [{k: v for k, v in row.items() if k != "raw"} for row in rows],
    }


def _tempo_update_worklog(row):
    payload = {
        "comment": row["comment"],
        "started": row["newStarted"],
        "timeSpentSeconds": row["seconds"],
    }
    if row.get("visibility"):
        payload["visibility"] = row["visibility"]
    r = SESSION.put(
        f"{JIRA_URL}/rest/api/2/issue/{row['issue']}/worklog/{row['id']}?adjustEstimate=leave",
        json=payload,
        timeout=60,
    )
    r.raise_for_status()


def _tempo_started_from_parts(day, clock):
    _parse_day(day)
    clock = (clock or "09:00").strip()
    if not re.match(r"^\d{2}:\d{2}$", clock):
        raise ValueError("time must be HH:MM")
    return f"{day}T{clock}:00.000+0000"


def do_add_tempo_worklog(payload):
    issue = (payload.get("issue") or "").strip().upper()
    if not re.match(r"^[A-Z][A-Z0-9]+-\d+$", issue):
        return {"ok": False, "error": "Issue key is required, e.g. YOBO-127"}
    day = (payload.get("date") or "").strip()
    try:
        _parse_day(day)
    except Exception:
        return {"ok": False, "error": "Date is required in YYYY-MM-DD format"}
    try:
        hours = float(payload.get("hours") or 0)
    except Exception:
        return {"ok": False, "error": "Hours must be a number"}
    try:
        minutes = int(payload.get("minutes") or 0)
    except Exception:
        return {"ok": False, "error": "Minutes must be a whole number"}
    if hours < 0:
        return {"ok": False, "error": "Hours cannot be negative"}
    if minutes < 0 or minutes > 59:
        return {"ok": False, "error": "Minutes must be between 0 and 59"}
    seconds = int(round(hours * 3600)) + (minutes * 60)
    if seconds <= 0:
        return {"ok": False, "error": "Enter hours or minutes greater than 0"}
    try:
        started = _tempo_started_from_parts(day, payload.get("time"))
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    body = {
        "comment": (payload.get("comment") or "").strip(),
        "started": started,
        "timeSpentSeconds": seconds,
    }
    r = SESSION.post(
        f"{JIRA_URL}/rest/api/2/issue/{issue}/worklog?adjustEstimate=leave",
        json=body,
        timeout=60,
    )
    r.raise_for_status()
    data = r.json()
    return {
        "ok": True,
        "issue": issue,
        "id": str(data.get("id") or ""),
        "started": data.get("started") or started,
        "hours": round(seconds / 3600, 2),
        "seconds": seconds,
    }


def do_update_tempo_worklog(payload):
    issue = (payload.get("issue") or "").strip().upper()
    worklog_id = str(payload.get("id") or "").strip()
    if not re.match(r"^[A-Z][A-Z0-9]+-\d+$", issue):
        return {"ok": False, "error": "Issue key is required, e.g. YOBO-127"}
    if not re.match(r"^\d+$", worklog_id):
        return {"ok": False, "error": "Worklog id is required"}
    day = (payload.get("date") or "").strip()
    try:
        _parse_day(day)
    except Exception:
        return {"ok": False, "error": "Date is required in YYYY-MM-DD format"}
    try:
        hours = float(payload.get("hours") or 0)
    except Exception:
        return {"ok": False, "error": "Hours must be a number"}
    try:
        minutes = int(payload.get("minutes") or 0)
    except Exception:
        return {"ok": False, "error": "Minutes must be a whole number"}
    if hours < 0:
        return {"ok": False, "error": "Hours cannot be negative"}
    if minutes < 0 or minutes > 59:
        return {"ok": False, "error": "Minutes must be between 0 and 59"}
    seconds = int(round(hours * 3600)) + (minutes * 60)
    if seconds <= 0:
        return {"ok": False, "error": "Enter hours or minutes greater than 0"}
    try:
        started = _tempo_started_from_parts(day, payload.get("time"))
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    body = {
        "comment": (payload.get("comment") or "").strip(),
        "started": started,
        "timeSpentSeconds": seconds,
    }
    if payload.get("visibility"):
        body["visibility"] = payload["visibility"]
    r = SESSION.put(
        f"{JIRA_URL}/rest/api/2/issue/{issue}/worklog/{worklog_id}?adjustEstimate=leave",
        json=body,
        timeout=60,
    )
    r.raise_for_status()
    return {
        "ok": True,
        "issue": issue,
        "id": worklog_id,
        "started": started,
        "hours": round(seconds / 3600, 2),
        "seconds": seconds,
    }


def do_tempo_move(payload):
    if (payload.get("confirm") or "") != TEMPO_CONFIRM:
        return {"ok": False, "error": f"Missing confirmation phrase: {TEMPO_CONFIRM}"}
    date_from = _parse_day(payload.get("from"))
    date_to = _parse_day(payload.get("to"))
    offset_days = int(payload.get("offsetDays", -7))
    myself, issues, rows = _tempo_collect_worklogs(date_from, date_to, offset_days)
    public_rows = [{k: v for k, v in row.items() if k != "raw"} for row in rows]
    backup = _tempo_backup(public_rows, {
        "from": date_from.isoformat(),
        "to": date_to.isoformat(),
        "offsetDays": offset_days,
        "confirm": payload.get("confirm"),
    }, myself)
    for row in rows:
        _tempo_update_worklog(row)
    seconds = sum(r["seconds"] for r in rows)
    return {
        "ok": True,
        "updated": len(rows),
        "hours": round(seconds / 3600, 2),
        "issuesMatched": len(issues),
        "backup": backup,
        "daily": _tempo_daily(public_rows),
    }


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


_AVMCACHE = {"t": 0.0, "list": None}
def all_versions_meta():
    """[(name, released_bool)] for non-archived versions, 600s cache — powers grouped filters."""
    if _AVMCACHE["list"] is not None and (time.monotonic() - _AVMCACHE["t"]) < 600:
        return _AVMCACHE["list"]
    try:
        vs = [(v["name"], bool(v.get("released"))) for v in api_get(f"/rest/api/2/project/{PROJECT}/versions")
              if not v.get("archived")]
        _AVMCACHE["list"] = vs; _AVMCACHE["t"] = time.monotonic()
        return vs
    except Exception:
        return _AVMCACHE["list"] or []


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
    """<option>s for real components; marks any in `selected` as selected."""
    sel = set(selected)
    return "".join(f'<option value="{esc(n)}"{" selected" if n in sel else ""}>{esc(n)}</option>'
                   for n in component_names())


def component_filter_options(selected=()):
    """Component-filter options, including a sentinel for issues with no component."""
    sel = set(selected)
    empty = " selected" if "__NONE__" in sel else ""
    return f'<option value="__NONE__"{empty}>— No component —</option>' + component_options(sel)


def invalidate_component_caches():
    _CCACHE["t"] = 0.0
    _CCACHE["list"] = None


def component_options_payload(fresh=False, selected=()):
    """Freshable option fragments for all component controls on the list page."""
    if fresh:
        invalidate_component_caches()
    selected = selected or []
    opts = component_options()
    return {"ok": True, "options": opts, "filterOptions": component_filter_options(selected)}


def list_components_full():
    """Every project component, fresh, for the manage-components modal."""
    try:
        comps = api_get(f"/rest/api/2/project/{PROJECT}/components")
    except Exception:
        comps = []
    out = []
    for comp in comps:
        out.append({
            "id": comp.get("id"),
            "name": comp.get("name") or "",
            "description": comp.get("description") or "",
            "lead": ((comp.get("lead") or {}).get("displayName")
                     or (comp.get("lead") or {}).get("name") or ""),
        })
    return sorted(out, key=lambda c: c["name"].lower())


_UCACHE = {"t": 0.0, "list": None}
def assignable_user_pairs():
    """[(username, displayName)] for users assignable on this project, sorted by name (600s cache)."""
    if _UCACHE["list"] is not None and (time.monotonic() - _UCACHE["t"]) < 600:
        return _UCACHE["list"]
    try:
        us = api_get(f"/rest/api/2/user/assignable/search?project={PROJECT}&maxResults=1000")
        seen, pairs = set(), []
        for u in sorted(us, key=lambda x: (x.get("displayName") or "").lower()):
            display = u.get("displayName") or ""
            if u.get("active") is False or re.search(r"\s+\[x\]$", display, re.I):
                continue
            nm = u.get("name") or u.get("accountId") or ""
            if not nm or nm in seen:
                continue
            seen.add(nm)
            pairs.append((nm, display or nm))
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
                rel_attr = "1" if released else "0"
                out += f'<optgroup label="{esc(label)}">' + "".join(f'<option value="{esc(n)}" data-released="{rel_attr}">{esc(n)}</option>' for n in names_) + "</optgroup>"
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
    key = payload["key"]; name = payload.get("name") or ""; old = payload.get("old", "")
    clear = (not name) or name == "__NONE__"        # "__NONE__"/empty → remove the fix version
    api_put(f"/rest/api/2/issue/{key}", {"fields": {"fixVersions": [] if clear else [{"name": name}]}})
    with open(EDIT_LOG, "a") as f:
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        f.write(f"{ts}\t{key}\tfixVersion\t[{old}]\t->\t[{'(none)' if clear else name}]\n")
    return {"ok": True, "now": "" if clear else name, "old": old}


def do_set_components(payload):
    """Replace an issue's components with the given list (empty list clears them)."""
    key = payload.get("key")
    if not key:
        return {"ok": False, "error": "missing issue key"}
    comps = payload.get("components") or []
    if isinstance(comps, str):
        comps = [comps]
    comps = [c for c in comps if c]
    api_put(f"/rest/api/2/issue/{key}", {"fields": {"components": [{"name": c} for c in comps]}})
    with open(EDIT_LOG, "a") as f:
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        f.write(f"{ts}\t{key}\tcomponents\t->\t[{', '.join(comps) or '(none)'}]\n")
    return {"ok": True, "now": ", ".join(comps)}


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


def _recover_created_issue(summary, issue_type=None):
    """Find a ticket Jira may have created before the client hit a read timeout."""
    if not summary:
        return None
    jql = f"project = {PROJECT} AND created >= -30m AND summary ~ {_jql_quote(summary)} ORDER BY created DESC"
    q = urllib.parse.urlencode({"jql": jql, "maxResults": 10, "fields": "summary,issuetype,created"})
    try:
        issues = api_get(f"/rest/api/2/search?{q}").get("issues", [])
    except Exception:
        return None
    want_type = (issue_type or "").strip().lower()
    for issue in issues:
        fields = issue.get("fields") or {}
        got_summary = (fields.get("summary") or "").strip()
        got_type = ((fields.get("issuetype") or {}).get("name") or "").strip().lower()
        if got_summary == summary and (not want_type or got_type == want_type):
            return issue.get("key")
    return None


def _finish_created_issue(key, target, warning="", verify=False):
    """Once created, always preserve the key, including failed status/audit reads."""
    result = {"ok": True, "key": key}
    warnings = [warning] if warning else []
    move = None
    if target:
        try:
            move = do_transition({"key": key, "status": target})
        except Exception as exc:
            move = {"ok": False, "error": str(exc)}
    if target or verify:
        try:
            result["currentStatus"] = _issue_status(key) or None
        except Exception:
            result["currentStatus"] = None
        if target:
            applied = bool(move.get("ok") and result["currentStatus"]
                           and result["currentStatus"].casefold() == target.casefold())
            result.update(requestedStatus=target, statusApplied=applied)
            if not applied:
                reason = move.get("error") or "The requested status could not be verified."
                warnings.append(f"Ticket created, but the move to {target} did not complete: {reason} Open this existing ticket; do not create another.")
        if not result["currentStatus"]:
            warnings.append("The ticket's current status could not be verified. Open the existing ticket to check it.")
    if warnings:
        result["warning"] = " ".join(warnings)
    return result


def do_create_issue(payload):
    summary = (payload.get("summary") or "").strip()
    if not summary:
        return {"ok": False, "error": "Summary is required."}
    issue_type = payload.get("issuetype") or "Task"
    target = (payload.get("status") or "").strip()
    if target:
        if target.casefold() == "ready for dev" and payload.get("requirementsFinal") is not True:
            return {"ok": False, "error": "Review the description and acceptance criteria and resolve open decisions before selecting Ready for Dev."}
        if target.casefold() == "ready for dev" and not (payload.get("description") or "").strip():
            return {"ok": False, "error": "A description with final requirements and acceptance criteria is required for Ready for Dev."}
        try:
            choices = create_status_names(issue_type)
        except Exception:
            return {"ok": False, "error": "Could not validate status options. Retry loading them, or create in Jira's default status."}
        canonical = next((s for s in choices if s.casefold() == target.casefold()), None)
        if not canonical:
            return {"ok": False, "error": f"Status {target} is not available for {issue_type}. Reload the status options."}
        target = canonical
    fields = {"project": {"key": PROJECT}, "summary": summary,
              "issuetype": {"name": issue_type}}
    if str(issue_type).lower() == "epic" and EPIC_NAME_FIELD:
        fields[EPIC_NAME_FIELD] = (payload.get("epicName") or summary).strip()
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
    if payload.get("priority"):
        fields["priority"] = {"name": payload["priority"]}
    try:
        r = SESSION.post(f"{JIRA_URL}/rest/api/2/issue", json={"fields": fields}, timeout=(10, 180))
    except requests.exceptions.Timeout:
        key = _recover_created_issue(summary, issue_type)
        if key:
            return _finish_created_issue(key, target,
                "Jira timed out after creating the ticket; recovered it by exact summary search.",
                verify=payload.get("verifyStatus") is True)
        return {"ok": False, "timeout": True,
                "error": "Jira timed out while creating the ticket. It may still have been created, so search before retrying."}
    if r.status_code >= 300:
        return {"ok": False, "status": r.status_code, "error": r.text[:400]}
    key = r.json().get("key")
    if not key:
        return {"ok": False, "error": "Jira accepted creation but returned no issue key. Search before retrying; the ticket may exist."}
    warning = ""
    try:
        with open(EDIT_LOG, "a") as f:
            ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
            f.write(f"{ts}\t{key}\tCREATE\t{fields['issuetype']['name']}\t{summary}\n")
    except OSError:
        warning = "Ticket created, but the local audit log could not be written."
    return _finish_created_issue(key, target, warning, verify=payload.get("verifyStatus") is True)


def do_duplicate_issue(payload):
    """Create a copy of an issue: summary (prefixed), description, all fix versions,
    all components, and the issue type. Status/assignee/priority are intentionally not copied."""
    key = payload.get("key")
    if not key:
        return {"ok": False, "error": "missing issue key"}
    prefix = payload.get("prefix", "Copy of ")
    data = api_get(f"/rest/api/2/issue/{key}?fields=summary,description,issuetype,fixVersions,components")
    f = data.get("fields", {})
    summary = (prefix + (f.get("summary") or ""))[:255]
    fields = {"project": {"key": PROJECT}, "summary": summary,
              "issuetype": {"name": (f.get("issuetype") or {}).get("name") or "Task"}}
    if f.get("description"):
        fields["description"] = f["description"]
    fvs = [{"name": v["name"]} for v in (f.get("fixVersions") or []) if v.get("name")]
    if fvs:
        fields["fixVersions"] = fvs
    comps = [{"name": c["name"]} for c in (f.get("components") or []) if c.get("name")]
    if comps:
        fields["components"] = comps
    r = SESSION.post(f"{JIRA_URL}/rest/api/2/issue", json={"fields": fields}, timeout=60)
    if r.status_code >= 300:
        return {"ok": False, "status": r.status_code, "error": r.text[:400]}
    newkey = r.json().get("key")
    with open(EDIT_LOG, "a") as fh:
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        fh.write(f"{ts}\t{newkey}\tDUPLICATE\tfrom {key}\t{summary}\n")
    return {"ok": True, "key": newkey, "summary": summary, "source": key}


def do_attach(key, filename, data, size=None, content_type=None):
    # Use the upload session, not SESSION: multipart must not inherit application/json.
    if not key:
        return {"ok": False, "error": "missing issue key"}
    upload_name = filename or "upload.bin"
    upload_type = content_type or "application/octet-stream"
    last = None
    for attempt in range(3):
        if hasattr(data, "seek"):
            data.seek(0)
        try:
            r = UPLOAD_SESSION.post(f"{JIRA_URL}/rest/api/2/issue/{key}/attachments",
                                    files={"file": (upload_name, data, upload_type)}, timeout=(30, 900))
        except requests.exceptions.Timeout:
            if _recover_attachment(key, upload_name, size):
                return {"ok": True, "size": size, "recovered": True,
                        "warning": "Jira timed out after receiving the attachment; recovered it from the issue."}
            last = {"ok": False, "timeout": True, "size": size,
                    "error": "Jira timed out while uploading the attachment. Large videos can take several minutes; it may still appear on the ticket."}
        except requests.exceptions.RequestException as e:
            if _recover_attachment(key, upload_name, size):
                return {"ok": True, "size": size, "recovered": True,
                        "warning": "Jira connection dropped after receiving the attachment; recovered it from the issue."}
            last = {"ok": False, "size": size, "retry": True, "error": _clean_upload_exception(e)}
        else:
            if r.status_code < 300:
                return {"ok": True, "size": size}
            if r.status_code in (502, 503, 504) and _recover_attachment(key, upload_name, size):
                return {"ok": True, "size": size, "recovered": True,
                        "warning": f"Jira returned {r.status_code}, but the attachment is present on the issue."}
            last = {"ok": False, "status": r.status_code, "error": _clean_jira_error(r.text, r.status_code), "size": size}
        if attempt < 2 and (last.get("timeout") or last.get("retry") or last.get("status") in (502, 503, 504)):
            time.sleep(0.8 * (attempt + 1))
            continue
        break
    return last or {"ok": False, "error": "Attachment upload failed.", "size": size}


def _clean_jira_error(text, status=None):
    text = text or ""
    msg = ""
    try:
        payload = json.loads(text)
        messages = payload.get("errorMessages") or []
        errors = payload.get("errors") or {}
        if isinstance(errors, dict):
            messages.extend(str(v) for v in errors.values() if v)
        elif errors:
            messages.append(str(errors))
        msg = " ".join(str(m) for m in messages if m).strip()
    except Exception:
        msg = ""
    title = re.search(r"<title>\s*(.*?)\s*</title>", text, re.I | re.S)
    h1 = re.search(r"<h1>\s*(.*?)\s*</h1>", text, re.I | re.S)
    if not msg and (title or h1):
        msg = title.group(1) if title else h1.group(1)
        msg = re.sub(r"\s+", " ", html.unescape(msg)).strip()
    if not msg:
        msg = re.sub(r"<[^>]+>", " ", text)
        msg = re.sub(r"\s+", " ", html.unescape(msg)).strip()
    lower = msg.lower()
    if status == 413 or "request entity too large" in lower or "too large" in lower:
        detail = msg or "Request Entity Too Large"
        return f"Jira returned {status}: {detail}. The file is too large for Jira; compress the video or upload it elsewhere and paste the link."
    if status == 415 or "unsupported media" in lower:
        detail = msg or "Unsupported Media Type"
        return f"Jira returned {status}: {detail}. Jira did not accept this file type."
    if status in (502, 503, 504):
        detail = msg or f"gateway error {status}"
        return f"Jira returned {status}: {detail}. Please retry the attachment upload."
    detail = msg[:800] if msg else f"HTTP {status}"
    return f"Jira returned {status}: {detail}" if status else detail


def _clean_upload_exception(exc):
    msg = re.sub(r"\s+", " ", str(exc or "")).strip()
    if not msg:
        msg = exc.__class__.__name__
    return f"Attachment upload connection failed: {msg[:300]}"


def _recover_attachment(key, filename, size=None):
    if not key or not filename:
        return False
    try:
        data = api_get(f"/rest/api/2/issue/{key}?fields=attachment")
    except Exception:
        return False
    attachments = ((data.get("fields") or {}).get("attachment") or [])
    for att in reversed(attachments):
        if att.get("filename") != filename:
            continue
        if size is not None and att.get("size") not in (None, int(size)):
            continue
        return True
    return False


def do_delete_attachment(payload):
    """Delete an existing Jira attachment by id."""
    att_id = str(payload.get("id") or "").strip()
    if not att_id or not att_id.isdigit():
        return {"ok": False, "error": "missing attachment id"}
    r = SESSION.delete(f"{JIRA_URL}/rest/api/2/attachment/{att_id}", timeout=60)
    if r.status_code >= 300:
        return {"ok": False, "status": r.status_code, "error": r.text[:300]}
    with open(EDIT_LOG, "a") as f:
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        f.write(f"{ts}\t{payload.get('key') or '-'}\tDELETE_ATTACHMENT\t{att_id}\t{payload.get('filename') or ''}\n")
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


def _transition_match(transitions, target):
    return next((t for t in transitions if ((t.get("to") or {}).get("name") or "").lower() == target.lower()), None)


def _transition_names(transitions):
    return ", ".join(((t.get("to") or {}).get("name") or "?") for t in transitions) or "(none)"


def _transition_target(t):
    return ((t.get("to") or {}).get("name") or "").strip()


def _issue_status(key):
    data = api_get(f"/rest/api/2/issue/{key}?fields=status")
    return ((data.get("fields") or {}).get("status") or {}).get("name") or ""


_STATUS_CONTEXT = threading.local()
_STATUS_LOCKS = {}
_STATUS_LOCKS_GUARD = threading.Lock()


class _StatusConflict(Exception):
    pass


def _transition_snapshot(key):
    fields = api_get(f"/rest/api/2/issue/{key}?fields=status,assignee,updated").get("fields") or {}
    return {"status": (fields.get("status") or {}).get("name") or "",
            "assignee": (fields.get("assignee") or {}).get("name"),
            "updated": fields.get("updated")}


def _check_transition_state(key):
    context = getattr(_STATUS_CONTEXT, "value", None)
    if context is None:
        return None
    actual = _transition_snapshot(key)
    if actual != context["expected"]:
        raise _StatusConflict("The issue changed while this move was running. Stopped to preserve the other edit; refresh before retrying.")
    return actual


def _record_transition_state(key, expected_status, expected_assignee):
    context = getattr(_STATUS_CONTEXT, "value", None)
    if context is None:
        return
    actual = _transition_snapshot(key)
    if (actual["status"].casefold() != expected_status.casefold()
            or actual["assignee"] != expected_assignee):
        raise _StatusConflict("The issue's status or assignment changed unexpectedly. Stopped without overwriting it.")
    context["expected"] = actual


def _write_transition_assignee(key, assignee):
    before = _check_transition_state(key)
    try:
        api_put(f"/rest/api/2/issue/{key}", {"fields": {"assignee": {"name": assignee} if assignee else None}})
    except Exception:
        # A lost response can still mean the write applied. Reconcile before cleanup.
        actual = _transition_snapshot(key)
        if actual["status"] == before["status"] and actual["assignee"] == assignee:
            _STATUS_CONTEXT.value["expected"] = actual
        raise
    _record_transition_state(key, before["status"], assignee)


def _restore_pickup_assignee(key):
    context = getattr(_STATUS_CONTEXT, "value", None)
    pickup = context.get("pickup") if context else None
    if not pickup:
        return
    actual = _check_transition_state(key)
    if actual["assignee"] == pickup["original"]:
        context["pickup"] = None
        return
    if actual["assignee"] != "lynn.li":
        raise _StatusConflict("Assignment changed during pickup; the new assignee was preserved.")
    _write_transition_assignee(key, pickup["original"])
    context["pickup"] = None


def _prepare_lynn_pickup(key):
    context = getattr(_STATUS_CONTEXT, "value", None)
    actor = api_get("/rest/api/2/myself").get("name")
    if context is None or actor != "lynn.li":
        return {"ok": False, "error": "Automatic pickup is enabled only for Lynn's Jira account (lynn.li)."}
    snapshot = _check_transition_state(key)
    if snapshot["status"] != "Ready for Dev" or snapshot["assignee"] == actor:
        return {"ok": False, "error": "Jira is not offering pickup even with the current assignment; no further assignment changes were made."}
    context["pickup"] = {"original": snapshot["assignee"]}
    _write_transition_assignee(key, actor)
    menu = _transition_menu(key)
    if not _transition_match(menu, "Assigned"):
        return {"ok": False, "error": "Jira still does not offer the Assigned step after self-assignment. The original assignee will be restored."}
    return {"ok": True, "menu": menu}


def _apply_transition_id(key, transition_id, expected_status=None):
    before = _check_transition_state(key)
    r = SESSION.post(f"{JIRA_URL}/rest/api/2/issue/{key}/transitions",
                     json={"transition": {"id": transition_id}}, timeout=60)
    if r.status_code >= 300:
        return {"ok": False, "status": r.status_code, "error": r.text[:300]}
    if expected_status:
        try:
            now = _issue_status(key)
        except Exception as exc:
            return {"ok": False, "now": None, "error": f"Jira accepted the transition, but its resulting status could not be verified. Refresh the issue before retrying: {exc}"}
        if now.casefold() != expected_status.casefold():
            return {"ok": False, "now": now,
                    "error": f"Jira accepted the transition to {expected_status}, but the issue is still in {now or 'an unknown status'}."}
        if before:
            _record_transition_state(key, now, before["assignee"])
            if before["status"] == "Ready for Dev" and now == "Assigned":
                _restore_pickup_assignee(key)
        return {"ok": True, "now": now}
    return {"ok": True}


def _transition_menu(key):
    return api_get(f"/rest/api/2/issue/{key}/transitions").get("transitions", [])


def _apply_transition_step(key, transition):
    """Keep the caller's verified path when a request or conflict check raises."""
    try:
        return _apply_transition_id(key, transition["id"], _transition_target(transition))
    except Exception as exc:
        try:
            now = _issue_status(key)
        except Exception:
            now = None
        return {"ok": False, "now": now, "error": str(exc)}


def _transition_to_new_via_blocked(key, transitions, current=""):
    return _transition_to_status_via_reset(key, "New", transitions, current)


DONE_FORWARD_PATH = [
    "Ready for Dev",
    "Assigned",
    "In Progress",
    "Ready for Code Review",
    "Ready for Test",
    "Under Testing",
    "Ready for Deploy",
    "Prod Testing",
    "Prod Tested",
    "Pending Verification",
    "Done",
]


def _is_backward_status_move(current, target):
    order = {name.casefold(): i for i, name in enumerate(["New"] + DONE_FORWARD_PATH)}
    return (current.casefold() in order and target.casefold() in order
            and order[target.casefold()] < order[current.casefold()])


def _transition_to_status_via_reset(key, target, transitions, current):
    """Reset at most once, preserving assignment, then follow the permitted path."""
    path = []
    now, menu = current, transitions
    for destination in ("Blocked", "New"):
        if destination == "Blocked" and now.casefold() == "blocked":
            continue
        step = _transition_match(menu, target) or _transition_match(menu, destination)
        if not step:
            prefix = f"Moved to {' -> '.join(path)}, but " if path else ""
            return {"ok": False, "now": now, "path": path,
                    "error": f"{prefix}no permitted reset step to {destination} was available. Jira offers from {now}: {_transition_names(menu)}"}
        result = _apply_transition_step(key, step)
        if not result.get("ok"):
            return {**result, "now": result.get("now", now), "path": path}
        now = result["now"]
        path.append(now)
        if now.casefold() == target.casefold():
            return {"ok": True, "now": now, "path": path}
        try:
            menu = _transition_menu(key)
        except Exception as exc:
            return {"ok": False, "now": now, "path": path,
                    "error": f"Moved to {' -> '.join(path)}, but the next Jira transitions could not be loaded: {exc}"}
    result = _transition_to_status_via_forward_path(key, target, menu, now, allow_pickup=False)
    return {**result, "path": path + result.get("path", [])}


def _next_forward_transition(transitions, target, visited):
    rank = {name.lower(): i for i, name in enumerate(DONE_FORWARD_PATH)}
    target_rank = rank.get(target.lower())
    if target_rank is None:
        return None
    candidates = []
    current_rank = max((rank.get(s, -1) for s in visited), default=-1)
    for t in transitions:
        name = _transition_target(t)
        low = name.lower()
        if low in rank and current_rank < rank[low] <= target_rank and low not in visited and low != target.lower():
            candidates.append((rank[low], t))
    return min(candidates, key=lambda item: item[0])[1] if candidates else None


def _transition_to_status_via_forward_path(key, target, transitions, current="", allow_pickup=True):
    path = []
    visited = {current.casefold()} if current else set()
    menu = transitions
    for _ in range(len(DONE_FORWARD_PATH) + 1):
        direct = _transition_match(menu, target)
        if direct:
            res = _apply_transition_step(key, direct)
            if not res.get("ok"):
                return {"ok": False, "now": res.get("now", path[-1] if path else current), "path": path,
                        "status": res.get("status"), "error": res.get("error") or f"{target} transition failed"}
            return {"ok": True, "now": res["now"], "path": path + [res["now"]]}

        nxt = _next_forward_transition(menu, target, visited)
        if allow_pickup and not nxt and (path[-1] if path else current) == "Ready for Dev":
            pickup = _prepare_lynn_pickup(key)
            if pickup.get("ok"):
                menu = pickup["menu"]
                direct = _transition_match(menu, target)
                nxt = direct or _next_forward_transition(menu, target, visited)
            elif getattr(_STATUS_CONTEXT, "value", None):
                return {"ok": False, "now": "Ready for Dev", "path": path, "error": pickup["error"]}
        if not nxt:
            now = path[-1] if path else current
            prefix = f"Moved to {' -> '.join(path)}, but " if path else ""
            return {"ok": False, "now": now, "path": path,
                    "error": f"{prefix}no safe forward transition path to {target} was available. Jira offers from {now or 'the current status'}: {_transition_names(menu)}"}
        name = _transition_target(nxt)
        res = _apply_transition_step(key, nxt)
        if not res.get("ok"):
            return {"ok": False, "now": res.get("now", path[-1] if path else current), "path": path,
                    "status": res.get("status"), "error": res.get("error") or f"{name} transition failed"}
        path.append(name)
        visited.add(name.lower())
        if name.casefold() == target.casefold():
            return {"ok": True, "now": name, "path": path}
        try:
            menu = _transition_menu(key)
        except Exception as exc:
            return {"ok": False, "now": name, "path": path,
                    "error": f"Moved to {name}, but the next Jira transitions could not be loaded: {exc}"}
    return {"ok": False, "now": path[-1] if path else None,
            "error": f"Stopped after too many transitions while trying to reach {target}. Path: {' -> '.join(path)}"}


def _do_transition(payload):
    """Move an issue to a target status.

    Jira only allows valid workflow transitions. For target New, use a path
    through Blocked when Jira does not expose a direct transition. For forward
    workflow moves, walk only through known forward progress statuses. Backward
    moves may reset through Blocked and New once, preserving assignment. Never
    use Cancelled or Done as an intermediate reset shortcut.
    """
    key = payload.get("key"); target = (payload.get("status") or "").strip()
    if not key or not target:
        return {"ok": False, "error": "missing key or status"}
    current = _issue_status(key)
    if current.casefold() == target.casefold():
        return {"ok": True, "now": current, "path": []}
    trans = _transition_menu(key)
    match = _transition_match(trans, target)
    if not match:
        if target.lower() == "new":
            result = _transition_to_new_via_blocked(key, trans, current)
            if not result.get("ok"):
                return result
            path = result.get("path") or ["New"]
        elif target.lower() in {s.lower() for s in DONE_FORWARD_PATH}:
            if current.casefold() == "blocked" or _is_backward_status_move(current, target):
                result = _transition_to_status_via_reset(key, target, trans, current)
            else:
                result = _transition_to_status_via_forward_path(key, target, trans, current)
            if not result.get("ok"):
                return result
            path = result.get("path") or [target]
        else:
            return {"ok": False, "now": current, "path": [], "error": f"No direct transition to '{target}' from here. Available: {_transition_names(trans)}"}
    else:
        result = _apply_transition_id(key, match["id"], _transition_target(match))
        if not result.get("ok"):
            return result
        path = [target]
    with open(EDIT_LOG, "a") as f:
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        f.write(f"{ts}\t{key}\tstatus\t->\t[{target}]\n")
    return {"ok": True, "now": result["now"], "path": path}


def do_transition(payload):
    """Serialize local moves and stop on observed external edits; preserve ownership."""
    key = payload.get("key")
    if not key or not (payload.get("status") or "").strip():
        return {"ok": False, "error": "missing key or status"}
    with _STATUS_LOCKS_GUARD:
        lock = _STATUS_LOCKS.setdefault(key, threading.Lock())
    if not lock.acquire(blocking=False):
        return {"ok": False, "error": "Another status move for this issue is already running. Wait for it to finish."}
    result = None
    try:
        _STATUS_CONTEXT.value = {"expected": _transition_snapshot(key), "pickup": None}
        result = _do_transition(payload)
    except Exception as exc:
        try:
            now = _issue_status(key)
        except Exception:
            now = None
        result = {"ok": False, "now": now, "error": str(exc)}
    finally:
        try:
            _restore_pickup_assignee(key)
        except Exception as exc:
            result = {**(result or {}), "ok": False,
                      "error": ((result or {}).get("error") or "Status move stopped")
                               + f" Original assignment could not be restored safely: {exc}"}
        _STATUS_CONTEXT.value = None
        lock.release()
    return result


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


def do_set_reporter(payload):
    """Set an issue's reporter. Jira usually requires Modify Reporter permission."""
    key = payload.get("key")
    if not key:
        return {"ok": False, "error": "missing issue key"}
    name = (payload.get("reporter") or "").strip()
    if not name:
        return {"ok": False, "error": "Reporter is required."}
    api_put(f"/rest/api/2/issue/{key}", {"fields": {"reporter": {"name": name}}})
    now = next((dn for nm, dn in assignable_user_pairs() if nm == name), name)
    with open(EDIT_LOG, "a") as f:
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        f.write(f"{ts}\t{key}\treporter\t->\t[{name}]\n")
    return {"ok": True, "now": now, "name": name}


def do_set_priority(payload):
    """Set an issue's priority (e.g. '2 - High')."""
    key = payload.get("key"); name = (payload.get("priority") or "").strip()
    if not key or not name:
        return {"ok": False, "error": "missing key or priority"}
    api_put(f"/rest/api/2/issue/{key}", {"fields": {"priority": {"name": name}}})
    with open(EDIT_LOG, "a") as f:
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        f.write(f"{ts}\t{key}\tpriority\t->\t[{name}]\n")
    return {"ok": True, "now": name}


def do_set_type(payload):
    """Change an issue's type (e.g. Story → Task). Non-subtask types only."""
    key = payload.get("key"); target = (payload.get("type") or "").strip()
    if not key or not target:
        return {"ok": False, "error": "missing key or type"}
    api_put(f"/rest/api/2/issue/{key}", {"fields": {"issuetype": {"name": target}}})
    with open(EDIT_LOG, "a") as f:
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        f.write(f"{ts}\t{key}\ttype\t->\t[{target}]\n")
    return {"ok": True, "now": target}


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
    data = api_get(f"/rest/api/2/issue/{key}?fields={DETAIL_FIELDS}&expand=changelog")
    f = data.get("fields", {})
    atts = [{"id": a.get("id"), "filename": a.get("filename"), "mime": a.get("mimeType") or "",
             "size": a.get("size")} for a in (f.get("attachment") or [])]
    comments = [{"author": (c.get("author") or {}).get("displayName") or "?",
                 "created": c.get("created") or "", "body": c.get("body") or ""}
                for c in ((f.get("comment") or {}).get("comments") or [])]
    links = []
    for l in (f.get("issuelinks") or []):
        t = l.get("type") or {}
        other, rel = (l.get("outwardIssue"), t.get("outward")) if l.get("outwardIssue") \
            else (l.get("inwardIssue"), t.get("inward"))
        if not other:
            continue
        of = other.get("fields") or {}
        links.append({"id": l.get("id"), "rel": rel or t.get("name") or "linked",
                      "key": other.get("key"), "summary": of.get("summary") or "",
                      "status": (of.get("status") or {}).get("name") or ""})
    assignee = f.get("assignee") or {}
    fix_versions = [v.get("name", "") for v in (f.get("fixVersions") or []) if v.get("name")]
    comps = [c.get("name", "") for c in (f.get("components") or []) if c.get("name")]
    editable = {
        "status": ((f.get("status") or {}).get("name") or ""),
        "priority": ((f.get("priority") or {}).get("name") or ""),
        "type": ((f.get("issuetype") or {}).get("name") or ""),
        "assignee": {"name": assignee.get("name") or assignee.get("accountId") or "",
                     "display": assignee.get("displayName") or ""},
        "fixVersion": ", ".join(fix_versions),
        "components": comps,
    }
    activity = _issue_activity(f, data.get("changelog") or {}, comments)
    return {"ok": True, "key": key, "summary": f.get("summary") or "",
            "description": f.get("description") or "", "attachments": atts,
            "comments": comments, "links": links, "fields": editable, "activity": activity}


def _person_name(user):
    return (user or {}).get("displayName") or (user or {}).get("name") or "?"


def _activity_stamp(value):
    return value or ""


def _issue_activity(fields, changelog, comments):
    items = []
    creator = _person_name(fields.get("creator") or {})
    created = fields.get("created") or ""
    if created:
        items.append({"kind": "created", "author": creator, "created": created,
                      "summary": "created this ticket", "items": []})

    for h in (changelog.get("histories") or []):
        changes = []
        for it in (h.get("items") or []):
            field = it.get("field") or "Field"
            old = it.get("fromString")
            new = it.get("toString")
            changes.append({"field": field, "from": old if old not in (None, "") else "",
                            "to": new if new not in (None, "") else ""})
        if not changes:
            continue
        labels = ", ".join(c["field"] for c in changes[:3])
        if len(changes) > 3:
            labels += f" +{len(changes)-3}"
        items.append({"kind": "change", "author": _person_name(h.get("author") or {}),
                      "created": h.get("created") or "", "summary": f"changed {labels}",
                      "items": changes})

    for c in comments:
        body = re.sub(r"\s+", " ", c.get("body") or "").strip()
        if len(body) > 180:
            body = body[:177].rstrip() + "..."
        items.append({"kind": "comment", "author": c.get("author") or "?",
                      "created": c.get("created") or "", "summary": "commented",
                      "body": body, "items": []})

    items.sort(key=lambda x: _activity_stamp(x.get("created")), reverse=True)
    return items


_LTCACHE = {"t": 0.0, "list": None}
def link_types():
    """Directional link phrasings for the picker, e.g. ('Blocks','outward','blocks')."""
    if _LTCACHE["list"] is not None and (time.monotonic() - _LTCACHE["t"]) < 600:
        return _LTCACHE["list"]
    try:
        data = api_get("/rest/api/2/issueLinkType")
        out = []
        for t in data.get("issueLinkTypes", []):
            name, iw, ow = t.get("name"), t.get("inward"), t.get("outward")
            if ow:
                out.append({"type": name, "dir": "outward", "label": ow})
            if iw and iw != ow:
                out.append({"type": name, "dir": "inward", "label": iw})
        _LTCACHE["list"] = out; _LTCACHE["t"] = time.monotonic()
        return out
    except Exception:
        return _LTCACHE["list"] or []


def do_link_issue(payload):
    """Create an issue link. dir='outward' → this <outward> target; dir='inward' → this <inward> target."""
    key = payload.get("key"); target = (payload.get("target") or "").strip().upper()
    typ = payload.get("type") or "Relates"; direction = payload.get("dir") or "outward"
    if not key or not target:
        return {"ok": False, "error": "Both this issue and a target key are required."}
    if target == key:
        return {"ok": False, "error": "Can't link an issue to itself."}
    if direction == "outward":
        body = {"type": {"name": typ}, "outwardIssue": {"key": key}, "inwardIssue": {"key": target}}
    else:
        body = {"type": {"name": typ}, "inwardIssue": {"key": key}, "outwardIssue": {"key": target}}
    r = SESSION.post(f"{JIRA_URL}/rest/api/2/issueLink", json=body, timeout=60)
    if r.status_code >= 300:
        return {"ok": False, "status": r.status_code, "error": r.text[:300]}
    with open(EDIT_LOG, "a") as f:
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        f.write(f"{ts}\t{key}\tLINK\t{typ}/{direction}\t{target}\n")
    return {"ok": True}


def do_unlink_issue(payload):
    """Remove an issue link by its link id."""
    lid = payload.get("id")
    if not lid:
        return {"ok": False, "error": "missing link id"}
    r = SESSION.delete(f"{JIRA_URL}/rest/api/2/issueLink/{lid}", timeout=60)
    if r.status_code >= 300:
        return {"ok": False, "status": r.status_code, "error": r.text[:300]}
    return {"ok": True}


def _lookup_clean_line(line):
    text = re.sub(r"^\s*(?:[-*•]+|\d+[.)])\s+", "", (line or "").strip())
    return re.sub(r"\s+", " ", text).strip()


def _lookup_norm(text):
    text = re.sub(r"[^\w\s]+", " ", text or "")
    return re.sub(r"\s+", " ", text.strip()).casefold()


_LOOKUP_TEXT_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "do", "for", "from",
    "if", "in", "is", "it", "not", "of", "on", "or", "the", "to", "when",
    "with",
}


def _lookup_search_terms(query):
    terms = [query]
    normalized = re.sub(r"[^\w\s]+", " ", query or "")
    normalized = re.sub(r"\s+", " ", normalized).strip()
    if normalized and normalized != query:
        terms.append(normalized)
    compact = " ".join(w for w in normalized.split() if w.casefold() not in _LOOKUP_TEXT_STOP_WORDS)
    if compact and compact not in terms:
        terms.append(compact)
    return terms


def _lookup_words(text):
    normalized = re.sub(r"[^\w\s]+", " ", text or "")
    return [w.casefold() for w in normalized.split()
            if w.casefold() not in _LOOKUP_TEXT_STOP_WORDS]


def _lookup_fuzzy_query(query):
    """Build one bounded Jira query that can find tickets whose summaries were renamed."""
    words = _lookup_words(query)
    if len(words) < 3:
        return ""
    anchors = []
    for size in (3, 2):
        for idx in range(len(words) - size + 1):
            anchor = " ".join(words[idx:idx + size])
            if anchor not in anchors:
                anchors.append(anchor)
        if anchors:
            break
    clauses = " OR ".join(f"summary ~ {_jql_quote(anchor)}" for anchor in anchors[:8])
    return f"project = {PROJECT} AND ({clauses}) ORDER BY updated DESC"


def _lookup_similarity(query, summary):
    query_norm = _lookup_norm(query)
    summary_norm = _lookup_norm(summary)
    query_words = set(_lookup_words(query))
    summary_words = set(_lookup_words(summary))
    common = len(query_words & summary_words)
    if not query_words or not summary_words:
        return 0.0, common, 0.0
    coverage = common / min(len(query_words), len(summary_words))
    dice = (2 * common) / (len(query_words) + len(summary_words))
    sequence = SequenceMatcher(None, query_norm, summary_norm).ratio()
    return (0.55 * sequence) + (0.45 * dice), common, coverage


def _lookup_fuzzy_result(line_no, raw_line, query, issues):
    ranked = []
    for issue in issues:
        snap = _lookup_issue_snapshot(issue)
        score, common, coverage = _lookup_similarity(query, snap["summary"])
        if common >= 3 and coverage >= 0.55 and score >= 0.64:
            ranked.append((score, snap))
    ranked.sort(key=lambda item: item[0], reverse=True)
    if not ranked:
        return None

    best_score, best = ranked[0]
    close = [snap for score, snap in ranked if best_score - score < 0.08]
    if len(close) > 1:
        keys = ", ".join(s["key"] for s in close)
        return {"lineNo": line_no, "input": raw_line, "query": query, "matchType": "ambiguous",
                "resolved": False, "matchCount": len(close),
                "note": f"{len(close)} similar renamed-summary matches: {keys}", "candidates": close}
    return {"lineNo": line_no, "input": raw_line, "query": query, "matchType": "partial", "resolved": True,
            "matchCount": 1, "note": f"similar renamed-summary match ({best_score:.0%})", **best}


def _lookup_issue_snapshot(issue):
    f = issue.get("fields") or {}
    st = (f.get("status") or {}).get("name") or ""
    asg = f.get("assignee") or {}
    key = issue.get("key") or ""
    return {
        "key": key,
        "summary": f.get("summary") or "",
        "status": st,
        "assignee": asg.get("displayName") or asg.get("name") or "",
        "fixVersion": ", ".join(v.get("name", "") for v in (f.get("fixVersions") or [])),
        "url": f"{JIRA_URL}/browse/{key}" if key else "",
    }


def _lookup_summary_query(term):
    return f'project = {PROJECT} AND summary ~ {_jql_quote(term)} ORDER BY updated DESC'


def _jql_quote(text):
    return '"' + (text or "").replace("\\", "\\\\").replace('"', '\\"') + '"'


def _lookup_one_issue(entry, max_candidates=50):
    line_no, raw_line = entry
    query = _lookup_clean_line(raw_line)
    if not query:
        return {"lineNo": line_no, "input": raw_line, "query": "", "matchType": "empty", "resolved": False,
                "note": "blank line"}

    # Accept issue keys too. If the direct fetch fails, fall back to summary search.
    if re.match(r"^[A-Z][A-Z0-9]+-\d+$", query, re.I):
        try:
            data = api_get(f"/rest/api/2/issue/{query.upper()}?fields=summary,status,assignee,fixVersions")
            snap = _lookup_issue_snapshot(data)
            return {"lineNo": line_no, "input": raw_line, "query": query, "matchType": "key", "resolved": True,
                    "matchCount": 1, "note": "issue key", **snap}
        except requests.exceptions.HTTPError as e:
            if e.response is not None and e.response.status_code != 404:
                return {"lineNo": line_no, "input": raw_line, "query": query, "matchType": "error", "resolved": False,
                        "note": e.response.text[:200]}
        except Exception as e:
            return {"lineNo": line_no, "input": raw_line, "query": query, "matchType": "error", "resolved": False,
                    "note": str(e)}

    issues = []
    terms = _lookup_search_terms(query)
    for idx, term in enumerate(terms):
        try:
            data = jira_search(_lookup_summary_query(term), maxr=max_candidates)
            issues = data.get("issues") or []
            if issues:
                break
        except Exception as e:
            if idx < len(terms) - 1:
                continue
            return {"lineNo": line_no, "input": raw_line, "query": query, "matchType": "error", "resolved": False,
                    "note": str(e)}

    if not issues:
        fuzzy_jql = _lookup_fuzzy_query(query)
        if fuzzy_jql:
            try:
                fuzzy_data = jira_search(fuzzy_jql, maxr=max_candidates)
                fuzzy = _lookup_fuzzy_result(line_no, raw_line, query, fuzzy_data.get("issues") or [])
                if fuzzy:
                    return fuzzy
            except Exception as e:
                return {"lineNo": line_no, "input": raw_line, "query": query, "matchType": "error",
                        "resolved": False, "note": str(e)}

    snaps = [_lookup_issue_snapshot(i) for i in issues]
    exact = [s for s in snaps if _lookup_norm(s["summary"]) == _lookup_norm(query)]
    if len(exact) == 1:
        return {"lineNo": line_no, "input": raw_line, "query": query, "matchType": "exact", "resolved": True,
                "matchCount": 1, "note": "exact summary match", **exact[0]}
    if len(exact) > 1:
        cand = ", ".join(s["key"] for s in exact)
        note = f"{len(exact)} exact matches" + (f": {cand}" if cand else "")
        return {"lineNo": line_no, "input": raw_line, "query": query, "matchType": "ambiguous", "resolved": False,
                "matchCount": len(exact), "note": note, "candidates": exact}
    if len(snaps) == 1:
        snap = snaps[0]
        return {"lineNo": line_no, "input": raw_line, "query": query, "matchType": "partial", "resolved": True,
                "matchCount": 1, "note": "partial match", **snap}
    if snaps:
        cand = ", ".join(s["key"] for s in snaps)
        note = f"{len(snaps)} matches" + (f": {cand}" if cand else "")
        return {"lineNo": line_no, "input": raw_line, "query": query, "matchType": "ambiguous", "resolved": False,
                "matchCount": len(snaps), "note": note, "candidates": snaps}
    return {"lineNo": line_no, "input": raw_line, "query": query, "matchType": "missing", "resolved": False,
            "matchCount": 0, "note": "not found"}


def lookup_summary_statuses(payload):
    """Batch lookup: one pasted summary/key per line → return the resolved Jira status."""
    raw = payload.get("text")
    if raw is None:
        raw = payload.get("lines")
    if raw is None:
        raw = ""
    if isinstance(raw, str):
        lines = raw.splitlines()
    elif isinstance(raw, list):
        lines = [str(x) for x in raw]
    else:
        return {"ok": False, "error": "text or lines is required"}

    entries = [(i + 1, line) for i, line in enumerate(lines) if _lookup_clean_line(line)]
    if not entries:
        return {"ok": True, "rows": [], "stats": {"resolved": 0, "missing": 0, "ambiguous": 0, "errors": 0}}

    workers = min(6, len(entries))
    results = [None] * len(entries)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(_lookup_one_issue, entry): idx for idx, entry in enumerate(entries)}
        for fut in as_completed(futs):
            idx = futs[fut]
            try:
                results[idx] = fut.result()
            except Exception as e:
                line_no, raw_line = entries[idx]
                results[idx] = {"lineNo": line_no, "input": raw_line, "query": _lookup_clean_line(raw_line),
                                "matchType": "error", "resolved": False, "note": str(e)}

    stats = {"resolved": 0, "missing": 0, "ambiguous": 0, "errors": 0}
    for row in results:
        mt = row.get("matchType")
        if row.get("resolved"):
            stats["resolved"] += 1
        elif mt == "missing":
            stats["missing"] += 1
        elif mt == "ambiguous":
            stats["ambiguous"] += 1
        elif mt == "error":
            stats["errors"] += 1
    return {"ok": True, "rows": results, "stats": stats}


def _days_in_status(key):
    """How many days an issue has been in its CURRENT status (from its changelog)."""
    try:
        data = api_get(f"/rest/api/2/issue/{key}?fields=status,assignee,summary,created&expand=changelog")
    except Exception:
        return None
    f = data.get("fields", {})
    status = (f.get("status") or {}).get("name") or ""
    asg = f.get("assignee") or {}
    assignee = asg.get("displayName") or asg.get("name") or "Unassigned"
    entered = f.get("created")
    for h in reversed((data.get("changelog") or {}).get("histories") or []):
        if any(it.get("field") == "status" for it in (h.get("items") or [])):
            entered = h.get("created"); break
    days = None
    if entered:
        try:
            dt = datetime.datetime.strptime(entered[:19], "%Y-%m-%dT%H:%M:%S")
            days = max(0, (datetime.datetime.utcnow() - dt).days)
        except Exception:
            days = None
    return {"key": key, "summary": f.get("summary") or "", "status": status,
            "assignee": assignee, "days": days, "since": (entered or "")[:10]}


def status_aging(payload):
    """Resolve pasted summaries/keys → each ticket's days-in-current-status (for grouping by the client)."""
    raw = payload.get("text")
    lines = raw.splitlines() if isinstance(raw, str) else [str(x) for x in (raw or [])]
    entries = [(i + 1, l) for i, l in enumerate(lines) if _lookup_clean_line(l)]
    if not entries:
        return {"ok": True, "rows": [], "unresolved": []}
    resolved, unresolved = [], []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = {pool.submit(_lookup_one_issue, e): e for e in entries}
        for fut in as_completed(futs):
            r = fut.result()
            if r.get("resolved") and r.get("key"):
                resolved.append(r["key"])
            else:
                unresolved.append(r.get("input") or r.get("query") or "")
    seen, keys = set(), []
    for k in resolved:
        if k not in seen:
            seen.add(k); keys.append(k)
    rows = []
    if keys:
        with ThreadPoolExecutor(max_workers=6) as pool:
            for fut in as_completed({pool.submit(_days_in_status, k): k for k in keys}):
                d = fut.result()
                if d:
                    rows.append(d)
    return {"ok": True, "rows": rows, "unresolved": [u for u in unresolved if u]}


def ticket_suggest(q, limit=8):
    """Typeahead for the issue-link picker: match by key and/or summary → [{key, summary, status}]."""
    q = (q or "").strip()
    if not q:
        return []
    out, seen = [], set()
    cand = q.upper() if re.match(r"^[A-Za-z][A-Za-z0-9]*-\d+$", q) else (f"{PROJECT}-{q}" if q.isdigit() else None)
    if cand:
        try:
            if issue_exists(cand):
                d = api_get(f"/rest/api/2/issue/{cand}?fields=summary,status")["fields"]
                out.append({"key": cand, "summary": d.get("summary") or "",
                            "status": (d.get("status") or {}).get("name") or ""}); seen.add(cand)
        except Exception:
            pass
    try:
        data = jira_search(f'project = {PROJECT} AND summary ~ {_jql_quote(q)} ORDER BY updated DESC', maxr=limit)
        for i in data.get("issues", []):
            if i["key"] in seen:
                continue
            out.append({"key": i["key"], "summary": i["fields"].get("summary") or "",
                        "status": (i["fields"].get("status") or {}).get("name") or ""}); seen.add(i["key"])
    except Exception:
        pass
    return out[:limit]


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


def version_stats(vid, name=None):
    """Ticket counts for one version → progress bar. 'done' is based on STATUS = Done, not
    Jira's resolution field (which is left unset in this instance, so it read 0 before)."""
    if not vid:
        return {"ok": False, "error": "missing version id"}
    rc = api_get(f"/rest/api/2/version/{vid}/relatedIssueCounts")
    total = int(rc.get("issuesFixedCount") or 0)
    done = 0
    if name and total:
        q = urllib.parse.urlencode({"jql": f'project = {PROJECT} AND fixVersion = {_jql_quote(name)} '
                                           f'AND status = Done', "maxResults": 0})
        done = int(api_get(f"/rest/api/2/search?{q}").get("total") or 0)
    return {"ok": True, "total": total, "resolved": done, "unresolved": max(0, total - done)}


def _search_all(jql, fields, page_size=1000):
    start, total, issues = 0, 1, []
    while start < total:
        q = urllib.parse.urlencode({"jql": jql, "maxResults": page_size, "startAt": start,
                                    "fields": fields})
        d = api_get(f"/rest/api/2/search?{q}")
        batch = d.get("issues", [])
        total = d.get("total", len(batch))
        if not batch:
            break
        issues.extend(batch)
        start += len(batch)
    return issues


def _version_issue_row(issue):
    f = issue.get("fields") or {}
    st = (f.get("status") or {}).get("name") or ""
    asg = f.get("assignee") or {}
    key = issue.get("key") or ""
    return {
        "key": key,
        "summary": f.get("summary") or "",
        "status": st,
        "assignee": asg.get("displayName") or asg.get("name") or "",
        "url": f"{JIRA_URL}/browse/{key}" if key else "",
    }


def _version_release_rows(version_name):
    if not version_name:
        return []
    jql = f"project = {PROJECT} AND fixVersion = {_jql_quote(version_name)} ORDER BY key ASC"
    return [_version_issue_row(i) for i in _search_all(jql, "summary,status,assignee")]


def version_ready_count(name):
    """Cheap count of Ready-for-Deploy tickets in a fix version — lets the UI disable
    the 'To PV' button when nothing is eligible (no full ticket fetch)."""
    name = (name or "").strip()
    if not name:
        return {"ok": False, "error": "Version name is required."}
    jql = f'project = {PROJECT} AND fixVersion = {_jql_quote(name)} AND status = "Ready for Deploy"'
    d = api_get("/rest/api/2/search?" + urllib.parse.urlencode({"jql": jql, "maxResults": 0}))
    return {"ok": True, "ready": int(d.get("total", 0))}


def version_release_preview(payload):
    """Return tickets in a fix version split into eligible RfD tickets and review-required tickets."""
    version_name = (payload.get("name") or payload.get("version") or "").strip()
    if not version_name:
        return {"ok": False, "error": "Version name is required."}
    rows = _version_release_rows(version_name)
    ready = [r for r in rows if r["status"].lower() == "ready for deploy"]
    review = [r for r in rows if r["status"].lower() != "ready for deploy"]
    return {"ok": True, "version": version_name, "ready": ready, "review": review,
            "counts": {"total": len(rows), "ready": len(ready), "review": len(review)}}


def do_version_rfd_to_pv(payload):
    """Move Ready for Deploy tickets in one fix version to Pending Verification; leave all others untouched."""
    preview = version_release_preview(payload)
    if not preview.get("ok"):
        return preview
    ready = preview["ready"]
    updated, failed = [], []
    if ready:
        workers = min(6, len(ready))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {pool.submit(do_transition, {"key": r["key"], "status": "Pending Verification"}): r
                    for r in ready}
            for fut in as_completed(futs):
                row = futs[fut]
                try:
                    res = fut.result()
                    if res.get("ok"):
                        updated.append({**row, "status": res.get("now") or "Pending Verification"})
                    else:
                        failed.append({**row, "error": res.get("error") or res.get("status") or "transition failed"})
                except Exception as e:
                    failed.append({**row, "error": str(e)})
    updated.sort(key=lambda r: r["key"])
    failed.sort(key=lambda r: r["key"])
    return {"ok": not failed, "version": preview["version"], "updated": updated, "failed": failed,
            "review": preview["review"],
            "counts": {"updated": len(updated), "failed": len(failed), "review": len(preview["review"]),
                       "total": preview["counts"]["total"]}}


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
    invalidate_version_caches()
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
    body = {}
    move_to = payload.get("moveFixIssuesTo")
    if move_to:
        try:
            body["moveFixIssuesTo"] = int(move_to)
        except Exception:
            return {"ok": False, "error": "move target version id is invalid"}
    r = SESSION.post(f"{JIRA_URL}/rest/api/2/version/{vid}/removeAndSwap", json=body, timeout=60)
    if r.status_code >= 300:
        return {"ok": False, "status": r.status_code, "error": r.text[:400]}
    invalidate_version_caches()
    with open(EDIT_LOG, "a") as f:
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        f.write(f"{ts}\t{vid}\tDELETE_VERSION\t\tmove_to={move_to or '-'}\n")
    return {"ok": True}


def invalidate_version_caches():
    for c in (_VCACHE, _AVCACHE, _AVMCACHE, _AVOCACHE, _AUCACHE):
        c["t"] = 0.0
        for k in ("html", "list"):
            if k in c:
                c[k] = None


def fix_version_filter_options(selected=""):
    buckets = {}
    for n, rel in all_versions_meta():
        prod = re.sub(r"\s+[0-9].*$", "", n) or "Other"
        buckets.setdefault((rel, prod), []).append(n)
    out = f'<option value="__NONE__"{" selected" if selected == "__NONE__" else ""}>— No fix version —</option>'
    for released in (False, True):
        for prod in sorted(p for (r, p) in buckets if r == released):
            label = ("Released · " if released else "Unreleased · ") + prod
            out += f'<optgroup label="{esc(label)}">'
            for n in sorted(buckets[(released, prod)], key=_vkey):
                rel_attr = "1" if released else "0"
                out += f'<option value="{esc(n)}"{" selected" if n == selected else ""} data-released="{rel_attr}">{esc(n)}</option>'
            out += "</optgroup>"
    return out


def version_options_payload(fresh=False, selected=""):
    """Freshable option fragments for all fix-version controls on the list page."""
    if fresh:
        invalidate_version_caches()
    grouped = all_version_options_grouped()
    return {"ok": True, "changeOptions": '<option value="__NONE__">— No fix version —</option>' + grouped,
            "createOptions": grouped, "filterOptions": fix_version_filter_options(selected)}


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
    invalidate_version_caches()
    with open(EDIT_LOG, "a") as f:
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        f.write(f"{ts}\t-\tCREATE_VERSION\t\t{name}\n")
    return {"ok": True, "version": r.json()}


def _bulk_version_names(payload):
    raw = payload.get("names")
    if raw is None:
        raw = payload.get("text", "")
    if isinstance(raw, str):
        candidates = raw.splitlines()
    else:
        candidates = raw or []
    names_ = []
    seen = set()
    for item in candidates:
        name = str(item or "").strip()
        if not name:
            continue
        key = name.lower()
        if key in seen:
            names_.append({"name": name, "ok": True, "skipped": True, "note": "duplicate in paste"})
            continue
        seen.add(key)
        names_.append({"name": name})
    return names_


def do_create_versions_bulk(payload):
    """Create multiple versions one-by-one; Jira has no bulk create endpoint."""
    rows = _bulk_version_names(payload)
    pending = [r for r in rows if not r.get("skipped")]
    if not pending:
        return {"ok": False, "error": "Add at least one version name.", "rows": rows,
                "counts": {"created": 0, "skipped": len([r for r in rows if r.get("skipped")]), "failed": 0, "total": len(rows)}}
    if len(pending) > 100:
        return {"ok": False, "error": "Bulk create is limited to 100 new version names at a time.", "rows": rows,
                "counts": {"created": 0, "skipped": len([r for r in rows if r.get("skipped")]), "failed": 0, "total": len(rows)}}
    try:
        existing = {v.get("name", "").strip().lower() for v in api_get(f"/rest/api/2/project/{PROJECT}/versions")}
    except Exception:
        existing = set()
    released = bool(payload.get("released"))
    release_date = (payload.get("releaseDate") or "").strip()
    created = failed = 0
    for row in rows:
        name = row["name"]
        if row.get("skipped"):
            continue
        if name.lower() in existing:
            row.update({"ok": True, "skipped": True, "note": "already exists"})
            continue
        body = {"name": name, "project": PROJECT, "released": released}
        if release_date:
            body["releaseDate"] = release_date
        if payload.get("description"):
            body["description"] = payload["description"]
        r = SESSION.post(f"{JIRA_URL}/rest/api/2/version", json=body, timeout=60)
        if r.status_code >= 300:
            failed += 1
            row.update({"ok": False, "status": r.status_code, "error": r.text[:400]})
            continue
        created += 1
        try:
            version = r.json()
        except Exception:
            version = {}
        existing.add(name.lower())
        row.update({"ok": True, "created": True, "id": version.get("id")})
    skipped = len([r for r in rows if r.get("skipped")])
    if created:
        invalidate_version_caches()
        with open(EDIT_LOG, "a") as f:
            ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
            f.write(f"{ts}\t-\tCREATE_VERSION_BULK\t\tcreated={created} skipped={skipped} failed={failed}\n")
    return {"ok": failed == 0, "rows": rows,
            "counts": {"created": created, "skipped": skipped, "failed": failed, "total": len(rows)}}


def do_create_component(payload):
    name = (payload.get("name") or "").strip()
    if not name:
        return {"ok": False, "error": "Component name is required."}
    body = {"name": name, "project": PROJECT}
    desc = (payload.get("description") or "").strip()
    if desc:
        body["description"] = desc
    r = SESSION.post(f"{JIRA_URL}/rest/api/2/component", json=body, timeout=60)
    if r.status_code >= 300:
        return {"ok": False, "status": r.status_code, "error": r.text[:400]}
    invalidate_component_caches()
    with open(EDIT_LOG, "a") as f:
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        f.write(f"{ts}\t-\tCREATE_COMPONENT\t\t{name}\n")
    return {"ok": True, "component": r.json()}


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
    invalidate_version_caches()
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
