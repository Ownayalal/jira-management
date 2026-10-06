#!/usr/bin/env python3
"""Local Jira live-view + EDIT server. Renders issues fresh per request and lets you
edit fix versions (single + bulk), filter by JQL / quick views / fix version, and save views.
Config: JIRA_URL / JIRA_TOKEN from environment or a project-local .env file.
Localhost only — the token stays server-side and is never sent to the browser.
Open http://127.0.0.1:8765/"""
import os, re, json, html, time, datetime, warnings, urllib.parse, threading
import requests
from requests.adapters import HTTPAdapter
try:
    from urllib3.util.retry import Retry
except Exception:
    Retry = None
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
warnings.filterwarnings("ignore")

HOST, PORT = "127.0.0.1", 8765
PROJECT = os.environ.get("JIRA_PROJECT", "YOBO")
BASE = os.path.dirname(os.path.abspath(__file__))
# .env lives next to this file; fall back to the legacy ~/.jira-claude/env if present.
CFG = os.path.join(BASE, ".env")
if not os.path.exists(CFG):
    CFG = os.path.expanduser("~/.jira-claude/env")
os.makedirs(os.path.join(BASE, "logs"), exist_ok=True)
EDIT_LOG = os.path.join(BASE, "logs", "page_edits_log.tsv")

def load_env():
    # Real environment variables win; otherwise parse the .env file.
    if os.environ.get("JIRA_URL") and os.environ.get("JIRA_TOKEN"):
        return os.environ["JIRA_URL"].rstrip("/"), os.environ["JIRA_TOKEN"]
    env = {}
    with open(CFG) as f:
        for line in f:
            line = line.strip()
            if line.startswith("export "): line = line[7:]
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env["JIRA_URL"].rstrip("/"), env["JIRA_TOKEN"]

JIRA_URL, TOKEN = load_env()
SESSION = requests.Session()   # connection pool -> keep-alive (no per-call TLS handshake)
SESSION.headers.update({"Authorization": f"Bearer {TOKEN}", "Accept": "application/json",
                        "Content-Type": "application/json", "Accept-Encoding": "gzip"})
if Retry:
    _retry = Retry(
        total=5,
        backoff_factor=0.5,
        status_forcelist=[500, 502, 503, 504],
        allowed_methods=frozenset(["HEAD", "GET", "PUT", "DELETE", "OPTIONS"]),
    )
    _adapter = HTTPAdapter(max_retries=_retry, pool_connections=20, pool_maxsize=20)
    SESSION.mount("https://", _adapter); SESSION.mount("http://", _adapter)

FIELDS = "summary,description,status,assignee,reporter,priority,issuetype,fixVersions,versions,components,labels,created,updated,duedate,resolution"
STATUS_COLORS = {"New":"#42526e","Assigned":"#5243aa","In Progress":"#0052cc","Ready for Code Review":"#0747a6",
    "Ready for Test":"#6554c0","Under Testing":"#ff8b00","Ready for Deploy":"#00857a","Pending Verification":"#008da6",
    "Prod Tested":"#007f73","Blocked":"#c0173e","Done":"#006644","Cancelled":"#97a0af"}
PRI_COLORS = {"1 - Highest":"#cd1317","2 - High":"#d04437","3 - Medium":"#e2900f","4 - Low":"#57a55a","5 - Lowest":"#7a869a"}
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
    q = urllib.parse.urlencode({"jql": jql, "maxResults": maxr, "fields": FIELDS})
    return api_get(f"/rest/api/2/search?{q}")

_SCACHE = {"t": 0.0, "list": None}
def project_status_names():
    if _SCACHE["list"] is not None and (time.monotonic() - _SCACHE["t"]) < 600:
        return _SCACHE["list"]
    seen = set(); names = []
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
    _SCACHE["list"] = ordered + extra; _SCACHE["t"] = time.monotonic()
    return _SCACHE["list"]

def status_colors_for(statuses=()):
    out = dict(STATUS_COLORS)
    for i, status in enumerate(statuses or []):
        if status and status not in out:
            out[status] = STATUS_FALLBACK_COLORS[i % len(STATUS_FALLBACK_COLORS)]
    return out

_FCACHE = {"t": 0.0, "list": None}
def favourite_filters():
    """The user's starred Jira filters (name + jql), cached 60s."""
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
    """All non-archived version names (any product), 60s cache."""
    if _AVCACHE["list"] is not None and (time.monotonic() - _AVCACHE["t"]) < 600:
        return _AVCACHE["list"]
    vs = [v["name"] for v in api_get(f"/rest/api/2/project/{PROJECT}/versions") if not v.get("archived")]
    _AVCACHE["list"] = vs; _AVCACHE["t"] = time.monotonic()
    return vs

_VCACHE = {"t": 0.0, "html": None}
def project_versions():
    """Unreleased Merchant Portal versions only, for the edit dropdown (60s cache)."""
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
    """Sorted list of every component name in the project (60s cache)."""
    if _CCACHE["list"] is not None and (time.monotonic() - _CCACHE["t"]) < 600:
        return _CCACHE["list"]
    try:
        names = sorted(c["name"] for c in api_get(f"/rest/api/2/project/{PROJECT}/components"))
    except Exception:
        names = []
    _CCACHE["list"] = names; _CCACHE["t"] = time.monotonic()
    return names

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

_UCACHE = {"t": 0.0, "html": None}
def assignable_users():
    """<option>s (value=username) for users assignable on this project (60s cache)."""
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
    """<option>s for the project's (non-subtask) issue types; defaults to Task (60s cache)."""
    if _TCACHE["html"] is not None and (time.monotonic() - _TCACHE["t"]) < 600:
        return _TCACHE["html"]
    try:
        pr = api_get(f"/rest/api/2/project/{PROJECT}")
        names = [t["name"] for t in pr.get("issueTypes", []) if not t.get("subtask")] or ["Story"]
    except Exception:
        names = ["Story", "Task", "Bug"]
    default = "Story" if "Story" in names else names[0]
    out = "".join(f'<option value="{esc(n)}"{" selected" if n == default else ""}>{esc(n)}</option>' for n in names)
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

def ordered_statuses(statuses):
    wanted = set(statuses)
    project_statuses = project_status_names()
    order = list(STATUS_COLORS) + [s for s in project_statuses if s not in STATUS_COLORS]
    known = [status for status in order if status in wanted]
    extra = sorted(status for status in wanted if status not in order)
    return known + extra

def render(jql, maxr):
    try:
        vopts = project_versions()
    except Exception:
        vopts = ""
    # Options for the "New ticket" form (each guarded so a hiccup never blanks the page).
    try: comp_opts = component_options()          # clean (nothing pre-selected) — for the create modal
    except Exception: comp_opts = ""
    # Which components are already filtered in the current JQL? Pre-select them in the filter dropdown.
    _mc = re.search(r'component\s+in\s*\(([^)]*)\)', jql, re.I)
    if _mc:
        comp_sel = re.findall(r'"([^"]+)"', _mc.group(1))
    else:
        _mc1 = re.search(r'component\s*=\s*"([^"]+)"', jql, re.I)
        comp_sel = [_mc1.group(1)] if _mc1 else []
    if re.search(r'component\s+is\s+EMPTY', jql, re.I):
        comp_sel.insert(0, "__NONE__")
    try: comp_filter_opts = component_filter_options(comp_sel)   # pre-selected — for the filter
    except Exception: comp_filter_opts = ""
    # Global summary search — pre-fill the box + "include description" from the current JQL.
    _mgs = re.search(r'summary\s*~\s*"([^"]+)"', jql, re.I)
    gsearch_val = esc(_mgs.group(1)) if _mgs else ""
    gsdesc_checked = " checked" if re.search(r'description\s*~', jql, re.I) else ""
    try: user_opts = assignable_users()
    except Exception: user_opts = ""
    try: type_opts = project_issue_types()
    except Exception: type_opts = '<option value="Story" selected>Story</option>'
    try: create_ver_opts = all_unreleased_version_options()
    except Exception: create_ver_opts = ""
    pri_edit_opts = "".join(f'<option value="{esc(p)}">{esc(p)}</option>' for p in PRI_COLORS)
    try: project_statuses = project_status_names()
    except Exception: project_statuses = list(STATUS_COLORS)
    status_colors = status_colors_for(project_statuses)
    err = ""; issues = []; total = 0
    try:
        data = jira_search(jql, maxr); issues = data["issues"]; total = data.get("total", len(issues))
    except requests.exceptions.HTTPError as e:
        err = f"JQL error ({e.response.status_code}): " + (e.response.text[:400] if e.response is not None else "")
    except Exception as e:
        err = f"Jira fetch failed: {e}"
    from collections import Counter
    cnt = Counter(i["fields"]["status"]["name"] for i in issues)
    chips = "".join(f'<span class="chip" style="background:{status_colors.get(s,"#42526e")}">{esc(s)} <b>{cnt[s]}</b></span>' for s in ordered_statuses(cnt))
    rows = []
    for it in issues:
        f = it["fields"]; k = it["key"]; st = f["status"]["name"]
        pri = (f.get("priority") or {}).get("name","")
        desc = f.get("description") or ""
        desc_cell = f'<details><summary>view</summary><pre>{esc(desc)}</pre></details>' if desc else '<span class="muted">—</span>'
        curfix = names(f.get("fixVersions"))
        fixcell = (f'<span class="curfix">{esc(curfix) or "<span class=muted>—</span>"}</span>'
                   f'<select class="fixsel" data-key="{esc(k)}" data-cur="{esc(curfix)}" onchange="changeFix(this)">'
                   f'<option value="">⤳ change…</option>{vopts}</select>')
        rows.append(f"""<tr data-status="{esc(st)}"><td class="sel"><input type="checkbox" class="rowsel" data-key="{esc(k)}"></td><td class="key"><a href="{JIRA_URL}/browse/{k}" target="_blank">{k}</a></td>
        <td>{esc((f.get('issuetype') or {}).get('name',''))}</td><td class="summary">{esc(f.get('summary',''))}</td>
        <td><span class="badge" style="background:{status_colors.get(st,'#42526e')}">{esc(st)}</span></td>
        <td><span class="pri" style="color:{PRI_COLORS.get(pri,'#7a869a')}">{esc(pri)}</span></td>
        <td>{user(f.get('assignee'))}</td><td>{user(f.get('reporter'))}</td>
        <td>{names(f.get('components')) or '<span class=muted>—</span>'}</td>
        <td>{', '.join(esc(l) for l in f.get('labels',[])) or '<span class=muted>—</span>'}</td>
        <td class="fixv">{fixcell}</td>
        <td>{esc((f.get('resolution') or {}).get('name','') or '—')}</td>
        <td class="date">{fmt_dt(f.get('created'))}</td><td class="date">{fmt_dt(f.get('updated'))}</td>
        <td class="date">{fmt_dt(f.get('duedate')) or '<span class=muted>—</span>'}</td><td class="desc">{desc_cell}</td></tr>""")
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    opts = "".join(f'<option value="{esc(s)}">{esc(s)} ({cnt[s]})</option>' for s in ordered_statuses(set(cnt) | set(project_statuses)))
    capped = total > len(issues)
    countinfo = "query error" if err else (f"{len(issues)} shown" + (f" of {total} — capped, raise limit" if capped else ""))
    QV = [("All · newest first", "project = YOBO ORDER BY created DESC"),
          ("Unassigned New", "project = YOBO AND status = New AND assignee is EMPTY ORDER BY created DESC"),
          ("My open", "project = YOBO AND assignee = currentUser() AND resolution = Unresolved ORDER BY updated DESC"),
          ("Updated recently", "project = YOBO ORDER BY updated DESC")]
    qvbtns = "".join(f'<a class="qv" href="/?jql={urllib.parse.quote(j)}&max={maxr}" onclick="showLoading()">{esc(n)}</a>' for n, j in QV)
    maxopts = "".join(f'<option value="{m}"{" selected" if m==maxr else ""}>{m}</option>' for m in (100, 200, 500, 1000))
    errbanner = f'<div class="errbar">{esc(err)}</div>' if err else ""
    # Fix-version filter dropdown: option value = version name; pre-select the one in the current JQL.
    _mfv = re.search(r'fixVersion\s*=\s*"([^"]+)"', jql, re.I)
    cur_fv = _mfv.group(1) if _mfv else ("__NONE__" if re.search(r'fixVersion\s+is\s+EMPTY', jql, re.I) else "")
    try:
        vgroups = {}
        for n in all_versions():
            g = re.sub(r"\s+[0-9].*$", "", n) or "Other"
            vgroups.setdefault(g, []).append(n)
        vfopts = f'<option value="__NONE__"{" selected" if cur_fv == "__NONE__" else ""}>— No fix version —</option>'
        for g in sorted(vgroups):
            vfopts += f'<optgroup label="{esc(g)}">'
            for n in sorted(vgroups[g], key=_vkey):
                vfopts += f'<option value="{esc(n)}"{" selected" if n == cur_fv else ""}>{esc(n)}</option>'
            vfopts += "</optgroup>"
    except Exception:
        vfopts = ""
    # "Clear filters" CTA — only when a fix-version or component filter is currently applied.
    _allq = urllib.parse.quote("project = YOBO ORDER BY created DESC")
    clear_cta = (f'<a class="clearbtn" href="/?jql={_allq}&max={maxr}" onclick="showLoading()"><i data-lucide="x"></i>Clear filters</a>'
                 if (cur_fv or comp_sel or gsearch_val) else "")
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>YoboLabs — Jira Live</title>
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='88'>🍰</text></svg>">
<link rel="stylesheet" href="/static/vendor/tom-select.min.css">
<style>
@import url('https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,600..800&display=swap');
:root{{
  --bg:#fefafc;--surface:#fff;--ink:#4a3a43;--ink-soft:#93818c;--muted:#cdc1c8;
  --line:#fbf0f6;--line-2:#f7e6ef;--pink:#f89cc4;--pink-deep:#f07fb0;--pink-ink:#cd6c98;
  --pink-soft:#fef2f8;--pink-softer:#fef8fb;--ring:rgba(248,156,196,.32);--ok:#0f9d6e;
  --shadow-sm:0 1px 2px rgba(74,58,67,.03);--shadow:0 10px 30px -14px rgba(240,127,176,.22),0 2px 6px rgba(74,58,67,.03);
}}
*{{box-sizing:border-box}}
body{{margin:0;font:13px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;color:var(--ink);
  background:radial-gradient(1100px 520px at 100% -8%,#fdeef6 0%,transparent 55%),radial-gradient(820px 460px at -6% -4%,#fef4f9 0%,transparent 52%),var(--bg);
  background-attachment:fixed;-webkit-font-smoothing:antialiased}}
a{{color:var(--pink-deep)}}
header{{padding:18px 26px 15px;background:rgba(255,255,255,.82);backdrop-filter:saturate(1.2) blur(10px);
  border-bottom:1px solid var(--line);position:sticky;top:0;z-index:5}}
h1{{margin:0 0 5px;font-family:"Bricolage Grotesque",-apple-system,sans-serif;font-size:22px;font-weight:800;letter-spacing:-.02em;
  color:var(--pink-ink);display:flex;align-items:center;gap:10px}}
h1 .live{{font-family:-apple-system,BlinkMacSystemFont,sans-serif;color:#fff;background:linear-gradient(135deg,var(--pink),var(--pink-deep));
  font-size:10px;font-weight:700;letter-spacing:.04em;padding:3px 10px;border-radius:7px;box-shadow:0 4px 12px -4px var(--ring)}}
.meta{{color:var(--ink-soft);font-size:12px}}.meta a{{text-decoration:none;font-weight:600}}
.chips{{margin-top:12px;display:flex;flex-wrap:wrap;gap:6px}}
.chip{{color:#fff;padding:3px 11px;border-radius:7px;font-size:11px;font-weight:600;box-shadow:var(--shadow-sm)}}.chip b{{font-weight:800;opacity:.9}}
.controls{{margin-top:14px;display:flex;gap:10px;flex-wrap:wrap;align-items:center}}
input,select,button{{font-family:inherit}}
.controls input[type=search],.controls select,.controls input[type=text]{{padding:8px 11px;border:1px solid var(--line-2);border-radius:9px;font-size:13px;background:var(--surface);color:var(--ink);transition:border-color .15s,box-shadow .15s}}
input:focus,select:focus{{outline:none;border-color:var(--pink);box-shadow:0 0 0 3px var(--ring)}}
#q{{min-width:250px}}
button{{padding:8px 15px;border:0;border-radius:9px;background:linear-gradient(135deg,var(--pink),var(--pink-deep));color:#fff;font-size:13px;font-weight:600;cursor:pointer;box-shadow:0 6px 16px -8px var(--ring);transition:transform .12s,box-shadow .12s,filter .12s}}
button:hover{{transform:translateY(-1px);box-shadow:0 10px 22px -8px var(--ring);filter:saturate(1.08)}}
button:active{{transform:translateY(0)}}
.wrap{{overflow-x:auto;padding:0 16px 44px}}
table{{border-collapse:separate;border-spacing:0;width:100%;background:var(--surface);margin-top:14px;font-size:12px;border:1px solid var(--line);border-radius:14px;overflow:hidden;box-shadow:var(--shadow)}}
th,td{{border-bottom:1px solid var(--line);padding:9px 11px;text-align:left;vertical-align:top}}
th{{background:var(--pink-softer);position:sticky;top:0;cursor:pointer;white-space:nowrap;font-size:10px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;color:var(--pink-ink);border-bottom:1px solid var(--line-2)}}
th:hover{{background:var(--pink-soft)}}
tbody tr{{transition:background .12s}}
tbody tr:nth-child(even) td{{background:var(--pink-softer)}}
tbody tr:hover td{{background:var(--pink-soft)}}
tbody tr:last-child td{{border-bottom:0}}
td.key a{{font-weight:700;color:var(--pink-deep);text-decoration:none;white-space:nowrap}}td.key a:hover{{text-decoration:underline}}
td.summary{{min-width:240px;color:var(--ink)}}
td.fixv{{white-space:nowrap}}td.fixv .curfix{{font-weight:700;color:var(--pink-ink);display:block;margin-bottom:4px}}
select.fixsel{{font-size:11px;padding:4px 6px;border:1px solid var(--line-2);border-radius:7px;max-width:160px;background:var(--surface);color:var(--ink-soft)}}
td.date{{white-space:nowrap;color:var(--muted)}}
.badge{{color:#fff;padding:3px 9px;border-radius:7px;font-size:11px;font-weight:600;white-space:nowrap;display:inline-block;box-shadow:var(--shadow-sm)}}
.pri{{font-weight:700;white-space:nowrap}}.muted{{color:var(--muted)}}
td.desc{{max-width:320px}}
td.desc pre{{white-space:pre-wrap;word-break:break-word;margin:6px 0 0;font:12px/1.45 ui-monospace,Menlo,monospace;background:var(--pink-softer);border:1px solid var(--line);padding:9px;border-radius:8px;max-height:260px;overflow:auto}}
details summary{{cursor:pointer;color:var(--pink-deep);font-weight:600}}
tr.saving{{opacity:.5}}tr.saved td{{animation:flash 1.6s}}@keyframes flash{{from{{background:#e7f9f0}}}}
.bulkbar{{margin-top:12px;display:flex;gap:10px;align-items:center;padding:10px 13px;background:linear-gradient(135deg,var(--pink-soft),var(--pink-softer));border:1px solid var(--line-2);border-radius:11px}}
.bulkbar select{{padding:8px 11px;border:1px solid var(--line-2);border-radius:9px;font-size:13px;background:var(--surface)}}.bulkbar #selcount{{color:var(--pink-ink);font-weight:700}}
td.sel,th.selh{{text-align:center;width:30px}}.rowsel,#selall{{cursor:pointer;width:16px;height:16px;accent-color:var(--pink)}}
.prog{{color:var(--pink-ink);font-size:12px;display:none;align-items:center;gap:6px;font-weight:600}}.prog.on{{display:inline-flex}}
.spin{{width:13px;height:13px;border:2px solid var(--pink-soft);border-top-color:var(--pink);border-radius:50%;display:inline-block;animation:spin .7s linear infinite}}
@keyframes spin{{to{{transform:rotate(360deg)}}}}button:disabled{{opacity:.5;cursor:not-allowed;transform:none;box-shadow:none}}
.fixsel:disabled{{opacity:.5}}td.wait{{position:relative}}
#toast{{position:fixed;bottom:22px;right:22px;z-index:50;display:flex;flex-direction:column;gap:9px}}
.t{{padding:11px 16px;border-radius:10px;color:#fff;font-size:13px;font-weight:500;box-shadow:0 12px 30px -10px rgba(44,31,39,.4)}}.t.ok{{background:linear-gradient(135deg,#12b981,var(--ok))}}.t.err{{background:linear-gradient(135deg,#f0517a,var(--pink-deep))}}
.qvrow{{margin-top:12px;display:flex;flex-wrap:wrap;gap:7px;align-items:center}}.qvrow .lbl{{color:var(--ink-soft);font-size:12px;font-weight:700;margin-right:2px}}
a.qv,.savedview{{display:inline-block;padding:5px 12px;border-radius:8px;background:var(--surface);color:var(--pink-deep);font-size:12px;font-weight:600;text-decoration:none;border:1px solid var(--line-2);transition:background .12s,border-color .12s,transform .12s}}
a.qv:hover,.savedview:hover{{background:var(--pink-soft);border-color:var(--pink);transform:translateY(-1px)}}.savedview b{{margin-left:7px;color:var(--pink-deep);cursor:pointer}}
select.favsel{{padding:6px 11px;border:1px solid var(--line-2);border-radius:9px;font-size:12px;background:var(--surface);color:var(--ink)}}
.savebtn{{background:var(--surface)!important;color:var(--pink-deep)!important;padding:5px 12px;font-size:12px;border:1px solid var(--line-2)!important;box-shadow:none!important;font-weight:600}}
.savebtn:hover{{background:var(--pink-soft)!important;transform:translateY(-1px)}}
.errbar{{margin-top:12px;padding:10px 14px;background:#fdecef;border:1px solid #f7c6d3;color:#a3123e;border-radius:10px;font-size:12px;font-family:ui-monospace,Menlo,monospace;white-space:pre-wrap}}
button{{display:inline-flex;align-items:center;gap:7px;line-height:1}}button svg{{width:15px;height:15px}}.savebtn svg{{width:14px;height:14px}}
th:not(.selh)::after{{content:"↕";margin-left:6px;font-size:9px;opacity:.28;font-weight:400}}
th[data-a="1"]::after{{content:"▲";opacity:.95}}th[data-a="0"]::after{{content:"▼";opacity:.95}}
.bulkbar{{display:none}}.bulkbar.show{{display:flex}}
.ts-wrapper{{min-width:150px}}.bulkbar .ts-wrapper{{min-width:230px}}.ts-wrapper.maxsel{{min-width:56px}}
.ts-control>input{{min-width:0!important}}
.controls input[type=text],.controls input[type=search],.controls .ts-control,.controls button,#q{{height:38px}}
.ts-control{{border:1px solid var(--line-2)!important;border-radius:9px!important;background:var(--surface)!important;color:var(--ink)!important;padding:6px 12px!important;min-height:34px;box-shadow:none!important;font-size:12px;transition:border-color .15s,box-shadow .15s}}
.ts-wrapper.focus .ts-control{{border-color:var(--pink)!important;box-shadow:0 0 0 3px var(--ring)!important}}
/* single-select: the chosen value is plain text, not a nested pill (kills the "double border" look) */
.ts-wrapper.single .ts-control .item{{background:transparent!important;border:0!important;padding:0!important;margin:0!important;color:var(--ink)!important}}
.ts-control>input,.ts-control .item{{color:var(--ink)!important}}
.fixsel-ts .ts-control{{padding:3px 8px!important;min-height:26px;font-size:11px}}
.ts-dropdown{{border:1px solid var(--line-2)!important;border-radius:12px!important;box-shadow:var(--shadow)!important;margin-top:6px;overflow:hidden;font-size:12px}}
.ts-dropdown .option{{padding:8px 12px;color:var(--ink)}}
.ts-dropdown .active{{background:var(--pink-soft)!important;color:var(--pink-ink)!important}}
.ts-dropdown .optgroup-header{{color:var(--pink-ink)!important;font-weight:700;font-size:10px;letter-spacing:.05em;text-transform:uppercase;background:var(--pink-softer)}}
.ts-dropdown .selected{{background:var(--pink-softer)!important}}
.ts-wrapper.compfilter{{min-width:170px;max-width:230px;flex:0 0 auto}}
.compfilter .ts-control{{flex-wrap:nowrap!important;overflow-x:auto!important;overflow-y:hidden!important}}
.compfilter .ts-control .item{{flex:0 0 auto}}
.ts-wrapper.multi .ts-control .item{{background:var(--pink-soft)!important;color:var(--pink-ink)!important;border:0!important;border-radius:6px!important;padding:2px 4px 2px 8px!important;margin:1px 4px 1px 0!important;font-weight:600}}
.ts-wrapper.multi .item .remove{{border-left:1px solid rgba(179,69,120,.25)!important;color:var(--pink-deep)!important;padding:0 6px!important}}
.ts-wrapper.multi .item .remove:hover{{background:rgba(179,69,120,.12)!important}}
.applybtn{{background:var(--surface)!important;color:var(--pink-deep)!important;padding:0 12px!important;height:34px;font-size:12px;border:1px solid var(--line-2)!important;box-shadow:none!important;font-weight:600}}
.applybtn:hover{{background:var(--pink-soft)!important;border-color:var(--pink)!important;transform:translateY(-1px)}}.applybtn svg{{width:14px;height:14px}}
.clearbtn{{display:inline-flex;align-items:center;gap:6px;height:34px;padding:0 12px;border-radius:9px;background:transparent;color:var(--ink-soft);font-size:12px;font-weight:600;text-decoration:none;border:1px solid transparent;transition:background .12s,color .12s,border-color .12s}}
.clearbtn:hover{{background:#fff;color:var(--pink-deep);border-color:var(--line-2)}}.clearbtn svg{{width:14px;height:14px}}
.gsrow{{margin-top:12px;display:flex;gap:10px;align-items:center}}
.gsbox{{flex:1;display:flex;align-items:center;gap:10px;padding:0 14px;height:44px;background:var(--surface);border:1px solid var(--line-2);border-radius:12px;box-shadow:var(--shadow-sm);transition:border-color .15s,box-shadow .15s}}
.gsbox:focus-within{{border-color:var(--pink);box-shadow:0 0 0 3px var(--ring)}}
.gsbox>svg{{width:18px;height:18px;color:var(--pink-ink);flex:none}}
.gsbox input[type=search]{{flex:1;border:0!important;outline:none;background:transparent;font-size:14px;color:var(--ink);min-width:0}}
.gsbox input[type=search]:focus{{box-shadow:none!important;border-color:transparent!important}}
.gsdesc{{display:inline-flex;align-items:center;gap:6px;white-space:nowrap;font-size:12px;font-weight:600;color:var(--ink-soft);cursor:pointer;padding-left:12px;border-left:1px solid var(--line-2)}}
.gsdesc input{{width:15px;height:15px;accent-color:var(--pink);cursor:pointer}}
.gsbtn{{height:44px;padding:0 20px}}
.newbtn{{background:linear-gradient(135deg,var(--pink),var(--pink-deep));color:#fff}}
.modal-bg{{position:fixed;inset:0;background:rgba(58,43,51,.44);backdrop-filter:blur(3px);z-index:60;display:none;align-items:flex-start;justify-content:center;padding:44px 16px;overflow:auto}}
.modal-bg.on{{display:flex}}
.modal{{background:var(--surface);border:1px solid var(--line-2);border-radius:18px;box-shadow:0 30px 80px -20px rgba(58,43,51,.45);width:100%;max-width:620px;overflow:visible;animation:pop .18s ease}}
@keyframes pop{{from{{transform:translateY(10px) scale(.98);opacity:0}}}}
.modal-h{{display:flex;align-items:center;justify-content:space-between;padding:17px 22px;border-bottom:1px solid var(--line);background:linear-gradient(135deg,var(--pink-softer),#fff);border-radius:18px 18px 0 0}}
.modal-t{{font-family:"Bricolage Grotesque",sans-serif;font-weight:800;font-size:17px;color:var(--pink-ink);display:inline-flex;align-items:center;gap:9px}}.modal-t svg{{width:19px;height:19px}}
.modal-x{{background:none!important;color:var(--ink-soft)!important;box-shadow:none!important;padding:5px!important;border-radius:8px}}.modal-x:hover{{background:var(--pink-soft)!important;transform:none}}
.modal-b{{padding:20px 22px;display:flex;flex-direction:column;gap:15px}}
.fld{{display:flex;flex-direction:column;gap:6px}}
.fld>span{{font-size:12px;font-weight:700;color:var(--ink-soft)}}.fld>span em{{color:var(--pink-deep);font-style:normal}}
.fld input[type=text],.fld textarea,.fld select{{padding:9px 12px;border:1px solid var(--line-2);border-radius:10px;font:inherit;font-size:13px;background:var(--surface);color:var(--ink);width:100%;transition:border-color .15s,box-shadow .15s}}
.fld select{{min-height:39px;appearance:none;background-image:linear-gradient(45deg,transparent 50%,var(--ink-soft) 50%),linear-gradient(135deg,var(--ink-soft) 50%,transparent 50%);background-position:calc(100% - 16px) 17px,calc(100% - 11px) 17px;background-size:5px 5px,5px 5px;background-repeat:no-repeat;padding-right:32px}}
.fld textarea{{resize:vertical;min-height:78px;line-height:1.5}}
.fld input[type=text]:focus,.fld textarea:focus,.fld select:focus{{outline:none;border-color:var(--pink);box-shadow:0 0 0 3px var(--ring)}}
.fld input[type=file]{{font-size:12px;color:var(--ink-soft)}}
.fld input[type=file]::file-selector-button{{font:inherit;font-size:12px;font-weight:600;margin-right:10px;padding:7px 12px;border:1px solid var(--line-2);border-radius:9px;background:var(--pink-softer);color:var(--pink-deep);cursor:pointer}}
.fld input[type=file]::file-selector-button:hover{{background:var(--pink-soft)}}
.fld-row{{display:flex;gap:14px}}.fld-row .fld{{flex:1;min-width:0}}
.modal-f{{display:flex;justify-content:flex-end;gap:10px;padding:15px 22px;border-top:1px solid var(--line);background:var(--pink-softer);border-radius:0 0 18px 18px}}
.btn-ghost{{background:var(--surface)!important;color:var(--ink-soft)!important;border:1px solid var(--line-2)!important;box-shadow:none!important;font-weight:600}}.btn-ghost:hover{{background:#fff!important;border-color:var(--pink)!important}}
.modal-sm{{max-width:430px}}#cf-body{{gap:0;font-size:14px;color:var(--ink);line-height:1.6}}
#loadingOverlay{{position:fixed;inset:0;z-index:80;display:none;align-items:center;justify-content:center;background:rgba(255,247,251,.55);backdrop-filter:blur(2px)}}
#loadingOverlay.on{{display:flex}}
.load-card{{display:flex;flex-direction:column;align-items:center;gap:14px;padding:26px 34px;background:var(--surface);border:1px solid var(--line-2);border-radius:16px;box-shadow:var(--shadow);color:var(--pink-ink);font-size:13px;font-weight:600}}
.spin-lg{{width:34px;height:34px;border:3px solid var(--pink-soft);border-top-color:var(--pink);border-radius:50%;animation:spin .7s linear infinite}}
@media(max-width:560px){{.fld-row{{flex-direction:column;gap:15px}}}}
</style></head><body>
<header><h1>YoboLabs — Jira Live <span class="live">● LIVE · EDITABLE</span></h1>
<div class="meta">Fetched <b>{now}</b> · {countinfo} · edits write straight to Jira · <a href="{JIRA_URL}">{esc(JIRA_URL)}</a></div>
{errbanner}
<div class="qvrow"><span class="lbl">Quick views:</span>{qvbtns}
  <span id="savedviews"></span>
  <button type="button" class="savebtn" onclick="saveView()"><i data-lucide="plus"></i>Save current view</button>
  <button type="button" class="newbtn" onclick="openNew()" style="margin-left:auto"><i data-lucide="ticket-plus"></i>New ticket</button></div>
<div class="gsrow">
  <div class="gsbox"><i data-lucide="search"></i>
    <input id="gsearch" type="search" value="{gsearch_val}" placeholder="Search all tickets by summary…" onkeydown="if(event.key==='Enter')globalSearch()">
    <label class="gsdesc" title="Also match the ticket description"><input type="checkbox" id="gsdesc"{gsdesc_checked}> include description</label>
  </div>
  <button type="button" class="gsbtn" onclick="globalSearch()"><i data-lucide="search"></i>Search</button>
</div>
<form class="controls" method="get" action="/" onsubmit="showLoading()">
  <input type="text" name="jql" value="{esc(jql)}" style="min-width:420px;flex:1" placeholder="JQL, e.g. project = YOBO ORDER BY created DESC">
  <label style="display:inline-flex;align-items:center;gap:6px;font-size:12px;font-weight:600;color:var(--ink-soft);white-space:nowrap">Limit <select class="maxsel" name="max">{maxopts}</select></label>
  <button type="submit"><i data-lucide="refresh-cw"></i>Run</button>
</form>
<div class="controls">
  <input id="q" type="search" placeholder="🔍 Search within results (instant)…" oninput="filt()" title="Instantly filters the rows already loaded below — no reload. Type any text (key, summary, assignee…) to narrow the visible list.">
  <select id="statusFilter" onchange="filt()"><option value="">All statuses</option>{opts}</select>
  <select id="fixfilter" class="favsel" onchange="applyFilters()"><option value="">Fix version…</option>{vfopts}</select>
  <select id="compfilter" class="compfilter" multiple>{comp_filter_opts}</select>
  <button type="button" class="applybtn" onclick="applyFilters()"><i data-lucide="filter"></i>Filter</button>
  {clear_cta}
  <span class="count" id="count" style="color:var(--ink-soft);font-size:12px;margin-left:auto"></span>
</div>
<div class="chips">{chips}</div>
<div class="bulkbar" id="bulkbar"><b id="selcount">0 selected</b>
  <select id="bulkver"><option value="">⤳ set fix version to…</option>{vopts}</select>
  <button type="button" id="bulkbtn" onclick="bulkApply()"><i data-lucide="check-check"></i>Apply to selected</button>
  <span id="bulkprog" class="prog"><span class="spin"></span><span id="progtxt"></span></span></div>
</header>
<div class="wrap"><table id="t"><thead><tr>
<th class="selh"><input type="checkbox" id="selall" title="select all visible"></th><th>Key</th><th>Type</th><th>Summary</th><th>Status</th><th>Priority</th><th>Assignee</th><th>Reporter</th>
<th>Components</th><th>Labels</th><th>Fix Version/s (editable)</th><th>Resolution</th><th>Created</th><th>Updated</th><th>Due</th><th>Description</th>
</tr></thead><tbody>{''.join(rows)}</tbody></table></div>
<div id="newModal" class="modal-bg" onclick="if(event.target===this)closeNew()">
  <div class="modal" role="dialog" aria-modal="true" aria-label="Create ticket">
    <div class="modal-h"><span class="modal-t"><i data-lucide="ticket-plus"></i> Create ticket</span><button type="button" class="modal-x" onclick="closeNew()" aria-label="Close"><i data-lucide="x"></i></button></div>
    <div class="modal-b">
      <label class="fld"><span>Summary <em>*</em></span><input id="nt-sum" type="text" maxlength="255" placeholder="Short, descriptive title…"></label>
      <label class="fld"><span>Description</span><textarea id="nt-desc" rows="4" placeholder="Steps, context, acceptance criteria…"></textarea></label>
      <div class="fld-row">
        <label class="fld"><span>Type</span><select id="nt-type">{type_opts}</select></label>
        <label class="fld"><span>Fix version</span><select id="nt-fix"><option value="">— none —</option>{create_ver_opts}</select></label>
      </div>
      <div class="fld-row fld-row-3">
        <label class="fld"><span>Component</span><select id="nt-comp"><option value="">— none —</option>{comp_opts}</select></label>
        <label class="fld"><span>Assignee</span><select id="nt-asg"><option value="">— unassigned —</option>{user_opts}</select></label>
        <label class="fld"><span>Priority</span><select id="nt-pri"><option value="">— default —</option>{pri_edit_opts}</select></label>
      </div>
      <label class="fld"><span>Attachments</span><input id="nt-file" type="file" multiple></label>
    </div>
    <div class="modal-f"><button type="button" class="btn-ghost" onclick="closeNew()">Cancel</button>
      <button type="button" id="nt-submit" onclick="submitNew()"><i data-lucide="check"></i>Create ticket</button></div>
  </div>
</div>
<div id="loadingOverlay"><div class="load-card"><span class="spin-lg"></span><span>Loading…</span></div></div>
<div id="confirmModal" class="modal-bg" onclick="if(event.target===this)confirmResolve(false)">
  <div class="modal modal-sm" role="dialog" aria-modal="true">
    <div class="modal-h"><span class="modal-t" id="cf-title">Confirm</span><button type="button" class="modal-x" onclick="confirmResolve(false)" aria-label="Close"><i data-lucide="x"></i></button></div>
    <div class="modal-b" id="cf-body"></div>
    <div class="modal-f"><button type="button" class="btn-ghost" onclick="confirmResolve(false)">Cancel</button>
      <button type="button" id="cf-ok" onclick="confirmResolve(true)">Confirm</button></div>
  </div>
</div>
<div id="toast"></div>
<script src="/static/vendor/tom-select.complete.min.js"></script>
<script src="/static/vendor/sweetalert2.all.min.js"></script>
<script src="/static/vendor/lucide.min.js"></script>
<script>
const rows=[...document.querySelectorAll('#t tbody tr')],q=document.getElementById('q'),sf=document.getElementById('statusFilter'),c=document.getElementById('count');
const JIRA_BASE="{JIRA_URL}";
function filt(){{const t=q.value.toLowerCase(),s=sf.value;let n=0;rows.forEach(r=>{{const v=(!s||r.dataset.status===s)&&(!t||r.textContent.toLowerCase().includes(t));r.style.display=v?'':'none';if(v)n++}});c.textContent=n+' of '+rows.length}}
document.querySelectorAll('#t th').forEach((th,i)=>th.onclick=()=>{{if(i===0)return;const tb=document.querySelector('#t tbody'),a=th.dataset.a!=='1';th.dataset.a=a?'1':'0';[...tb.querySelectorAll('tr')].sort((x,y)=>{{const p=x.children[i].innerText.trim(),r=y.children[i].innerText.trim();return a?p.localeCompare(r,0,{{numeric:true}}):r.localeCompare(p,0,{{numeric:true}})}}).forEach(r=>tb.appendChild(r))}});
function toast(msg,ok){{const d=document.createElement('div');d.className='t '+(ok?'ok':'err');d.textContent=msg;document.getElementById('toast').appendChild(d);setTimeout(()=>d.remove(),4000)}}
let _confirmCb=null;
function confirmResolve(v){{const m=document.getElementById('confirmModal');if(m)m.classList.remove('on');const cb=_confirmCb;_confirmCb=null;if(cb)cb(v);}}
function confirmDialog(o){{
  return new Promise(res=>{{
    const m=document.getElementById('confirmModal');
    if(!m){{res(confirm((o.title?o.title+'\\n\\n':'')+((o.html||'').replace(/<[^>]+>/g,' '))));return;}}
    document.getElementById('cf-title').textContent=o.title||'Are you sure?';
    document.getElementById('cf-body').innerHTML=o.html||'';
    const ok=document.getElementById('cf-ok');ok.textContent=o.confirm||'Confirm';
    _confirmCb=res;m.classList.add('on');
    if(window.lucide)lucide.createIcons();
    setTimeout(()=>{{try{{ok.focus();}}catch(e){{}}}},40);
  }});
}}
function notify(text,icon){{if(window.Swal){{Swal.fire({{text:text,icon:icon||'info',confirmButtonColor:'#f89cc4'}});}}else{{alert(text);}}}}
async function changeFix(sel){{
  const key=sel.dataset.key,cur=sel.dataset.cur,nv=sel.value;if(!nv)return;
  const ok=await confirmDialog({{title:'Replace fix version of '+key+'?',html:'<div style="font-size:15px;line-height:1.7"><b>'+(cur||'—')+'</b> &rarr; <b style="color:#cd6c98">'+nv+'</b></div><div style="color:#93818c;margin-top:8px;font-size:13px">This writes straight to Jira.</div>',confirm:'Replace'}});
  if(!ok){{if(sel.tomselect)sel.tomselect.clear(true);else sel.value='';return;}}
  const tr=sel.closest('tr');tr.classList.add('saving');
  if(sel.tomselect)sel.tomselect.disable();else sel.disabled=true;
  const anchor=sel.tomselect?sel.tomselect.wrapper:sel;
  const sp=document.createElement('span');sp.className='spin';sp.style.marginLeft='5px';anchor.after(sp);
  fetch('/api/fixversion',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{key:key,name:nv,old:cur}})}})
   .then(r=>r.json()).then(d=>{{
     if(d.ok){{const cf=sel.closest('td').querySelector('.curfix');if(cf)cf.textContent=d.now;sel.dataset.cur=d.now;tr.classList.add('saved');toast(key+'  →  '+d.now+'  ✓',true);}}
     else{{toast(key+' failed: '+(d.error||d.status),false);}}
   }}).catch(e=>toast(key+' error: '+e,false))
   .finally(()=>{{tr.classList.remove('saving');if(sel.tomselect){{sel.tomselect.enable();sel.tomselect.clear(true);}}else{{sel.disabled=false;sel.value='';}}sp.remove();}});
}}
const selall=document.getElementById('selall'),selcount=document.getElementById('selcount');
function updSel(){{const n=document.querySelectorAll('.rowsel:checked').length;selcount.textContent=n+' selected';const bb=document.getElementById('bulkbar');if(bb)bb.classList.toggle('show',n>0);}}
document.querySelectorAll('.rowsel').forEach(cb=>cb.addEventListener('change',updSel));
selall.addEventListener('change',()=>{{rows.forEach(r=>{{if(r.style.display!=='none'){{const cb=r.querySelector('.rowsel');if(cb)cb.checked=selall.checked;}}}});updSel();}});
async function bulkApply(){{
  const ver=document.getElementById('bulkver').value,checked=[...document.querySelectorAll('.rowsel:checked')];
  if(!ver){{notify('Pick a fix version first.','warning');return;}}
  if(!checked.length){{notify('Select at least one item.','warning');return;}}
  const go=await confirmDialog({{title:'Bulk set fix version?',html:'Set fix version to <b style="color:#cd6c98">'+ver+'</b> for <b>'+checked.length+'</b> selected issue(s).<div style="color:#93818c;margin-top:8px;font-size:13px">Writes to Jira (replace mode).</div>',confirm:'Apply to '+checked.length}});
  if(!go)return;
  const btn=document.getElementById('bulkbtn'),prog=document.getElementById('bulkprog'),ptxt=document.getElementById('progtxt');
  btn.disabled=true;prog.classList.add('on');
  const total=checked.length;let done=0,ok=0,fail=0,idx=0;const C=6;
  checked.forEach(cb=>cb.closest('tr').classList.add('saving'));
  async function worker(){{
    while(idx<total){{
      const cb=checked[idx++],key=cb.dataset.key,tr=cb.closest('tr');
      const old=(tr.querySelector('.curfix')||{{}}).textContent||'';
      try{{
        const r=await fetch('/api/fixversion',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{key:key,name:ver,old:old}})}});
        const d=await r.json();tr.classList.remove('saving');
        if(d.ok){{ok++;const cf=tr.querySelector('.curfix');if(cf)cf.textContent=d.now;tr.classList.add('saved');cb.checked=false;}}
        else{{fail++;toast(key+' failed: '+(d.error||d.status),false);}}
      }}catch(e){{fail++;tr.classList.remove('saving');toast(key+' error: '+e,false);}}
      done++;ptxt.textContent='Updating '+done+' / '+total+'…  ('+ok+' ok'+(fail?', '+fail+' failed':'')+')';
    }}
  }}
  await Promise.all(Array.from({{length:Math.min(C,total)}},worker));
  prog.classList.remove('on');ptxt.textContent='';btn.disabled=false;
  if(selall)selall.checked=false;
  toast('Bulk done: '+ok+' updated'+(fail?', '+fail+' failed':'')+' → '+ver,fail===0);updSel();
}}
function loadViews(){{
  const box=document.getElementById('savedviews');box.innerHTML='';
  const v=JSON.parse(localStorage.getItem('jiraViews')||'[]');
  v.forEach((it,i)=>{{const a=document.createElement('a');a.className='savedview';a.href='/?jql='+encodeURIComponent(it.jql)+'&max={maxr}';a.textContent=it.name;
    const x=document.createElement('b');x.textContent='✕';x.title='remove';x.onclick=(e)=>{{e.preventDefault();e.stopPropagation();const arr=JSON.parse(localStorage.getItem('jiraViews')||'[]');arr.splice(i,1);localStorage.setItem('jiraViews',JSON.stringify(arr));loadViews();}};
    a.appendChild(x);box.appendChild(a);}});
}}
async function saveView(){{const jql=document.querySelector('input[name=jql]').value;if(!jql){{notify('Nothing to save.','warning');return;}}
  let name;
  if(window.Swal){{const r=await Swal.fire({{title:'Save current view',input:'text',inputPlaceholder:'Name this view…',showCancelButton:true,confirmButtonText:'Save',confirmButtonColor:'#f89cc4',cancelButtonColor:'#cdc1c8',reverseButtons:true}});name=r.value;}}
  else{{name=prompt('Name this saved view:');}}
  if(!name)return;
  const arr=JSON.parse(localStorage.getItem('jiraViews')||'[]');arr.push({{name:name,jql:jql}});localStorage.setItem('jiraViews',JSON.stringify(arr));loadViews();}}
let modalTSinit=false;
function initModalTS(){{if(modalTSinit||!window.TomSelect)return;modalTSinit=true;['#nt-type','#nt-fix','#nt-comp','#nt-asg','#nt-pri'].forEach(s=>{{const el=document.querySelector(s);if(el){{const ts=new TomSelect(el,{{allowEmptyOption:true,maxOptions:null}});ts.wrapper.classList.add('modal-select-ts');}}}});}}
function openNew(){{document.getElementById('newModal').classList.add('on');initModalTS();setTimeout(()=>{{const s=document.getElementById('nt-sum');if(s)s.focus();}},60);}}
function closeNew(){{document.getElementById('newModal').classList.remove('on');}}
document.addEventListener('keydown',e=>{{if(e.key!=='Escape')return;if(document.getElementById('confirmModal').classList.contains('on'))confirmResolve(false);else if(document.getElementById('newModal').classList.contains('on'))closeNew();}});
async function submitNew(){{
  const g=id=>document.getElementById(id);
  const sum=g('nt-sum').value.trim();
  if(!sum){{notify('Summary is required.','warning');g('nt-sum').focus();return;}}
  const btn=g('nt-submit'),orig=btn.innerHTML;btn.disabled=true;btn.innerHTML='<span class="spin" style="border-color:rgba(255,255,255,.5);border-top-color:#fff"></span> Creating…';
  const comp=g('nt-comp').value;
  const payload={{summary:sum,description:g('nt-desc').value,issuetype:g('nt-type').value,fixVersion:g('nt-fix').value,components:comp?[comp]:[],assignee:g('nt-asg').value,priority:g('nt-pri').value}};
  try{{
    const r=await fetch('/api/create-issue',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(payload)}});
    const d=await r.json();
    if(!d.ok){{toast('Create failed: '+(d.error||d.status),false);btn.disabled=false;btn.innerHTML=orig;return;}}
    const key=d.key,files=g('nt-file').files;let aok=0,afail=0;
    for(const f of files){{
      try{{const ar=await fetch('/api/attach?key='+encodeURIComponent(key),{{method:'POST',headers:{{'X-Filename':encodeURIComponent(f.name)}},body:f}});const ad=await ar.json();ad.ok?aok++:afail++;}}catch(e){{afail++;}}
    }}
    closeNew();
    const amsg=files.length?(' · '+aok+'/'+files.length+' file(s)'+(afail?' ('+afail+' failed)':'')):'';
    toast(key+' created'+amsg+'  ✓',true);
    if(window.Swal){{await Swal.fire({{title:key+' created 🎉',html:'<a href="'+JIRA_BASE+'/browse/'+key+'" target="_blank" style="color:#f07fb0;font-weight:600">Open '+key+' in Jira ↗</a>'+(amsg?'<div style="color:#93818c;margin-top:6px;font-size:13px">'+amsg.replace(/^ · /,'')+'</div>':''),icon:'success',confirmButtonText:'Reload list',confirmButtonColor:'#f89cc4'}});}}
    location.reload();
  }}catch(e){{toast('Create error: '+e,false);btn.disabled=false;btn.innerHTML=orig;}}
}}
loadViews();filt();updSel();
try{{if(window.lucide)lucide.createIcons();}}catch(e){{}}
function mkTS(el,opts){{if(!window.TomSelect||el.tomselect)return null;const ph=(el.options[0]&&el.options[0].value==='')?el.options[0].text:'';return new TomSelect(el,Object.assign({{allowEmptyOption:true,maxOptions:null,placeholder:ph}},opts||{{}}));}}
function showLoading(){{const o=document.getElementById('loadingOverlay');if(o)o.classList.add('on');}}
function _q(s){{return (s||'').replace(/"/g,'');}}
// All filters combine with AND: reads fix version + components + summary search from the controls and composes ONE JQL.
function applyFilters(){{
  const clauses=['project = YOBO'];
  const fvEl=document.getElementById('fixfilter');
  const fv=fvEl?(fvEl.tomselect?fvEl.tomselect.getValue():fvEl.value):'';
  if(fv==='__NONE__')clauses.push('fixVersion is EMPTY');
  else if(fv)clauses.push('fixVersion = "'+_q(fv)+'"');
  const cEl=document.getElementById('compfilter');
  let comps=cEl?(cEl.tomselect?cEl.tomselect.getValue():[...cEl.selectedOptions].map(o=>o.value)):[];
  if(!Array.isArray(comps))comps=comps?[comps]:[];
  if(comps.length)clauses.push('component in ('+comps.map(v=>'"'+_q(v)+'"').join(', ')+')');
  const term=_q((document.getElementById('gsearch').value||'').trim());
  if(term){{const inc=document.getElementById('gsdesc').checked;clauses.push(inc?'(summary ~ "'+term+'" OR description ~ "'+term+'")':'summary ~ "'+term+'"');}}
  showLoading();
  location.href='/?jql='+encodeURIComponent(clauses.join(' AND ')+' ORDER BY updated DESC')+'&max={maxr}';
}}
function globalSearch(){{applyFilters();}}
try{{
  document.querySelectorAll('#statusFilter,#bulkver,.favsel,select[name="max"]').forEach(el=>mkTS(el));
  const cf=document.getElementById('compfilter');
  if(cf&&window.TomSelect&&!cf.tomselect){{
    const cts=new TomSelect(cf,{{plugins:['remove_button'],maxOptions:null,hideSelected:true,placeholder:cf.selectedOptions.length?'':'Component…'}});
    // Auto-apply the moment the picking is done (dropdown closes) or a chip is removed — no separate button click needed.
    cts._applied=(cts.getValue()||[]).slice().sort().join('|');
    const autoComp=()=>{{const c=(cts.getValue()||[]).slice().sort().join('|');if(c!==cts._applied){{cts._applied=c;applyFilters();}}}};
    cts.on('dropdown_close',autoComp);
    cts.on('change',()=>{{if(!cts.isOpen)autoComp();}});
  }}
  // Per-row "change…" pickers → Tom Select too. Capped so a huge result set still loads fast (native fallback above the cap).
  const fs=document.querySelectorAll('.fixsel');
  if(fs.length<=300)fs.forEach(el=>{{const ts=mkTS(el,{{dropdownParent:'body'}});if(ts)ts.wrapper.classList.add('fixsel-ts');}});
}}catch(e){{}}
if(new URLSearchParams(location.search).get('new'))openNew();
</script></body></html>"""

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
    if payload.get("priority"):
        fields["priority"] = {"name": payload["priority"]}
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

STATIC_ROOT = os.path.join(BASE, "static")
STATIC_TYPES = {".js": "application/javascript", ".css": "text/css", ".svg": "image/svg+xml",
                ".map": "application/json", ".woff2": "font/woff2", ".woff": "font/woff"}

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def serve_static(self, path):
        # Serve vendored front-end libs from ./static only; block path traversal.
        rel = urllib.parse.unquote(path[len("/static/"):])
        full = os.path.normpath(os.path.join(STATIC_ROOT, rel))
        if not (full == STATIC_ROOT or full.startswith(STATIC_ROOT + os.sep)) or not os.path.isfile(full):
            self.send_response(404); self.end_headers(); self.wfile.write(b"not found"); return
        with open(full, "rb") as fh:
            data = fh.read()
        ctype = STATIC_TYPES.get(os.path.splitext(full)[1].lower(), "application/octet-stream")
        self.send_response(200); self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "public, max-age=86400")
        self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path.startswith("/static/"):
            return self.serve_static(u.path)
        if u.path not in ("/", "/index.html"):
            self.send_response(404); self.end_headers(); self.wfile.write(b"not found"); return
        qs = urllib.parse.parse_qs(u.query)
        DEFAULT_JQL = 'fixVersion = "Merchant Portal 1.24" AND status != Cancelled ORDER BY status, key'
        jql = qs.get("jql", [DEFAULT_JQL])[0] or DEFAULT_JQL
        try:
            maxr = max(1, min(1000, int(qs.get("max", ["200"])[0])))
        except Exception:
            maxr = 200
        body = render(jql, maxr).encode("utf-8")
        self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_POST(self):
        u = urllib.parse.urlparse(self.path); path = u.path
        if path not in ("/api/fixversion", "/api/fixversion-bulk", "/api/create-issue", "/api/attach"):
            self.send_response(404); self.end_headers(); return
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(n) if n else b""
            if path == "/api/attach":
                # Raw file bytes in the body; filename in header; issue key in query.
                key = urllib.parse.parse_qs(u.query).get("key", [""])[0]
                fn = urllib.parse.unquote(self.headers.get("X-Filename", "upload.bin"))
                result = do_attach(key, fn, body)
            else:
                payload = json.loads(body or b"{}")
                if path == "/api/create-issue":
                    result = do_create_issue(payload)
                elif path.endswith("bulk"):
                    result = do_set_fixversion_bulk(payload)
                else:
                    result = do_set_fixversion(payload)
        except requests.exceptions.HTTPError as e:
            result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
        except Exception as e:
            result = {"ok": False, "error": str(e)}
        out = json.dumps(result).encode()
        self.send_response(200 if result.get("ok") else 500)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)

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

def _cache_refresher():
    # Refresh in the background every 240s (< the 600s TTL) so caches are always warm.
    while True:
        warm_caches(force=True)
        time.sleep(240)

if __name__ == "__main__":
    print(f"Live+editable Jira view on http://{HOST}:{PORT}/")
    threading.Thread(target=_cache_refresher, daemon=True).start()
    ThreadingHTTPServer((HOST, PORT), H).serve_forever()
