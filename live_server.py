#!/usr/bin/env python3
"""Local Jira live-view + EDIT server. Renders issues fresh per request and lets you
edit fix versions (single + bulk), filter by JQL / quick views / fix version, and save views.
Config: JIRA_URL / JIRA_TOKEN from environment or a project-local .env file.
Localhost only — the token stays server-side and is never sent to the browser.
Open http://127.0.0.1:8765/"""
import os, re, json, html, time, datetime, warnings, urllib.parse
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
    """The user's starred Jira filters (name + jql), cached 60s."""
    if _FCACHE["list"] is not None and (time.monotonic() - _FCACHE["t"]) < 60:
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
    if _AVCACHE["list"] is not None and (time.monotonic() - _AVCACHE["t"]) < 60:
        return _AVCACHE["list"]
    vs = [v["name"] for v in api_get(f"/rest/api/2/project/{PROJECT}/versions") if not v.get("archived")]
    _AVCACHE["list"] = vs; _AVCACHE["t"] = time.monotonic()
    return vs

_VCACHE = {"t": 0.0, "html": None}
def project_versions():
    """Unreleased Merchant Portal versions only, for the edit dropdown (60s cache)."""
    if _VCACHE["html"] is not None and (time.monotonic() - _VCACHE["t"]) < 60:
        return _VCACHE["html"]
    vs = api_get(f"/rest/api/2/project/{PROJECT}/versions")
    vs = [v for v in vs if not v.get("archived") and not v.get("released")
          and v["name"].startswith("Merchant Portal")]
    names_sorted = sorted((v["name"] for v in vs), key=_vkey)
    out = "".join(f'<option value="{esc(n)}">{esc(n)}</option>' for n in names_sorted)
    _VCACHE["html"] = out; _VCACHE["t"] = time.monotonic()
    return out

def esc(x): return html.escape(str(x)) if x is not None else ""
def fmt_dt(s):
    if not s: return ""
    try: return datetime.datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").strftime("%Y-%m-%d %H:%M")
    except Exception: return esc(s[:16])
def names(lst, key="name"): return ", ".join(esc(i.get(key,"")) for i in (lst or []))
def user(u): return esc(u["displayName"]) if u else "—"

def render(jql, maxr):
    try:
        vopts = project_versions()
    except Exception:
        vopts = ""
    err = ""; issues = []; total = 0
    try:
        data = jira_search(jql, maxr); issues = data["issues"]; total = data.get("total", len(issues))
    except requests.exceptions.HTTPError as e:
        err = f"JQL error ({e.response.status_code}): " + (e.response.text[:400] if e.response is not None else "")
    except Exception as e:
        err = f"Jira fetch failed: {e}"
    from collections import Counter
    cnt = Counter(i["fields"]["status"]["name"] for i in issues)
    chips = "".join(f'<span class="chip" style="background:{STATUS_COLORS.get(s,"#42526e")}">{esc(s)} <b>{n}</b></span>' for s,n in cnt.most_common())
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
        <td><span class="badge" style="background:{STATUS_COLORS.get(st,'#42526e')}">{esc(st)}</span></td>
        <td><span class="pri" style="color:{PRI_COLORS.get(pri,'#7a869a')}">{esc(pri)}</span></td>
        <td>{user(f.get('assignee'))}</td><td>{user(f.get('reporter'))}</td>
        <td>{names(f.get('components')) or '<span class=muted>—</span>'}</td>
        <td>{', '.join(esc(l) for l in f.get('labels',[])) or '<span class=muted>—</span>'}</td>
        <td class="fixv">{fixcell}</td>
        <td>{esc((f.get('resolution') or {}).get('name','') or '—')}</td>
        <td class="date">{fmt_dt(f.get('created'))}</td><td class="date">{fmt_dt(f.get('updated'))}</td>
        <td class="date">{fmt_dt(f.get('duedate')) or '<span class=muted>—</span>'}</td><td class="desc">{desc_cell}</td></tr>""")
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    opts = "".join(f'<option value="{esc(s)}">{esc(s)} ({cnt[s]})</option>' for s in sorted(cnt))
    capped = total > len(issues)
    countinfo = "query error" if err else (f"{len(issues)} shown" + (f" of {total} — capped, raise limit" if capped else ""))
    QV = [("All · newest", "project = YOBO ORDER BY created DESC"),
          ("Unassigned New", "project = YOBO AND status = New AND assignee is EMPTY ORDER BY created DESC"),
          ("My open", "project = YOBO AND assignee = currentUser() AND resolution = Unresolved ORDER BY updated DESC"),
          ("Updated recently", "project = YOBO ORDER BY updated DESC")]
    qvbtns = "".join(f'<a class="qv" href="/?jql={urllib.parse.quote(j)}&max={maxr}">{esc(n)}</a>' for n, j in QV)
    favopts = "".join(f'<option value="/?jql={urllib.parse.quote(f["jql"])}&max={maxr}">{esc(f["name"])}</option>' for f in favourite_filters())
    maxopts = "".join(f'<option value="{m}"{" selected" if m==maxr else ""}>{m}</option>' for m in (100, 200, 500, 1000))
    errbanner = f'<div class="errbar">{esc(err)}</div>' if err else ""
    # Fix-version filter dropdown (all non-archived versions, grouped by product, + "no fix version")
    try:
        vgroups = {}
        for n in all_versions():
            g = re.sub(r"\s+[0-9].*$", "", n) or "Other"
            vgroups.setdefault(g, []).append(n)
        _none = "project = YOBO AND fixVersion is EMPTY ORDER BY created DESC"
        vfopts = f'<option value="/?jql={urllib.parse.quote(_none)}&max={maxr}">— No fix version —</option>'
        for g in sorted(vgroups):
            vfopts += f'<optgroup label="{esc(g)}">'
            for n in sorted(vgroups[g], key=_vkey):
                _vj = f'project = YOBO AND fixVersion = "{n}" ORDER BY status, key'
                vfopts += f'<option value="/?jql={urllib.parse.quote(_vj)}&max={maxr}">{esc(n)}</option>'
            vfopts += "</optgroup>"
    except Exception:
        vfopts = ""
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>YOBO — Jira Live</title><style>
*{{box-sizing:border-box}}body{{margin:0;font:13px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;color:#172b4d;background:#f4f5f7}}
header{{padding:16px 22px;background:#fff;border-bottom:1px solid #dfe1e6;position:sticky;top:0;z-index:5}}
h1{{margin:0 0 4px;font-size:19px}}h1 .live{{color:#fff;background:#00857a;font-size:11px;padding:2px 8px;border-radius:10px;vertical-align:middle;margin-left:8px}}
.meta{{color:#5e6c84;font-size:12px}}.chips{{margin-top:10px;display:flex;flex-wrap:wrap;gap:6px}}
.chip{{color:#fff;padding:2px 9px;border-radius:12px;font-size:11px}}
.controls{{margin-top:12px;display:flex;gap:10px;flex-wrap:wrap;align-items:center}}
.controls input[type=search],.controls select,.controls input[type=text]{{padding:6px 9px;border:1px solid #dfe1e6;border-radius:5px;font-size:13px}}#q{{min-width:240px}}
button{{padding:6px 12px;border:0;border-radius:5px;background:#0052cc;color:#fff;font-size:13px;cursor:pointer}}
.wrap{{overflow-x:auto;padding:0 12px 40px}}table{{border-collapse:collapse;width:100%;background:#fff;margin-top:12px;font-size:12px}}
th,td{{border:1px solid #dfe1e6;padding:6px 8px;text-align:left;vertical-align:top}}
th{{background:#fafbfc;position:sticky;top:0;cursor:pointer;white-space:nowrap;font-size:11px;text-transform:uppercase;color:#5e6c84}}
tr:nth-child(even) td{{background:#fbfbfc}}td.key a{{font-weight:700;color:#0052cc;text-decoration:none;white-space:nowrap}}
td.summary{{min-width:240px}}td.fixv{{white-space:nowrap}}td.fixv .curfix{{font-weight:600;color:#5243aa;display:block;margin-bottom:3px}}
.fixsel{{font-size:11px;padding:2px;border:1px solid #dfe1e6;border-radius:4px;max-width:150px}}
td.date{{white-space:nowrap;color:#5e6c84}}.badge{{color:#fff;padding:2px 8px;border-radius:4px;font-size:11px;white-space:nowrap;display:inline-block}}
.pri{{font-weight:600;white-space:nowrap}}.muted{{color:#b3bac5}}td.desc{{max-width:320px}}
td.desc pre{{white-space:pre-wrap;word-break:break-word;margin:6px 0 0;font:12px/1.4 ui-monospace,Menlo,monospace;background:#f4f5f7;padding:8px;border-radius:4px;max-height:260px;overflow:auto}}
details summary{{cursor:pointer;color:#0052cc}}tr.saving{{opacity:.5}}tr.saved td{{animation:flash 1.5s}}@keyframes flash{{from{{background:#e3fcef}}}}
.bulkbar{{margin-top:10px;display:flex;gap:10px;align-items:center;padding:8px 10px;background:#eef2ff;border:1px solid #c7d1ff;border-radius:6px}}
.bulkbar select{{padding:6px 9px;border:1px solid #dfe1e6;border-radius:5px;font-size:13px}}.bulkbar #selcount{{color:#3b3f8c}}
td.sel,th.selh{{text-align:center;width:30px}}.rowsel,#selall{{cursor:pointer;width:16px;height:16px}}
.prog{{color:#3b3f8c;font-size:12px;display:none;align-items:center;gap:6px}}.prog.on{{display:inline-flex}}
.spin{{width:13px;height:13px;border:2px solid #c7d1ff;border-top-color:#3b3f8c;border-radius:50%;display:inline-block;animation:spin .7s linear infinite}}
@keyframes spin{{to{{transform:rotate(360deg)}}}}button:disabled{{opacity:.5;cursor:not-allowed}}
.fixsel:disabled{{opacity:.5}}td.wait{{position:relative}}
#toast{{position:fixed;bottom:20px;right:20px;z-index:50;display:flex;flex-direction:column;gap:8px}}
.t{{padding:10px 14px;border-radius:6px;color:#fff;font-size:13px;box-shadow:0 2px 8px rgba(0,0,0,.2)}}.t.ok{{background:#00875a}}.t.err{{background:#cd1317}}
.qvrow{{margin-top:10px;display:flex;flex-wrap:wrap;gap:6px;align-items:center}}.qvrow .lbl{{color:#5e6c84;font-size:12px;font-weight:600;margin-right:2px}}
a.qv,.savedview{{display:inline-block;padding:4px 10px;border-radius:14px;background:#e9effb;color:#0747a6;font-size:12px;text-decoration:none;border:1px solid #cfe0ff}}
a.qv:hover,.savedview:hover{{background:#dbe7ff}}.savedview b{{margin-left:6px;color:#cd1317;cursor:pointer}}
.favsel{{padding:5px 8px;border:1px solid #dfe1e6;border-radius:14px;font-size:12px;background:#fff}}
.savebtn{{background:#e3fcef;color:#006644;padding:4px 10px;font-size:12px}}
.errbar{{margin-top:10px;padding:8px 12px;background:#ffebe6;border:1px solid #ffbdad;color:#bf2600;border-radius:6px;font-size:12px;font-family:ui-monospace,Menlo,monospace;white-space:pre-wrap}}
</style></head><body>
<header><h1>YOBO — Jira Live <span class="live">● LIVE · EDITABLE</span></h1>
<div class="meta">Fetched <b>{now}</b> · {countinfo} · edits write straight to Jira · <a href="{JIRA_URL}">{esc(JIRA_URL)}</a></div>
{errbanner}
<div class="qvrow"><span class="lbl">Quick views:</span>{qvbtns}
  <select class="favsel" onchange="if(this.value)location.href=this.value"><option value="">Fix version…</option>{vfopts}</select>
  <select class="favsel" onchange="if(this.value)location.href=this.value"><option value="">★ Jira saved filters…</option>{favopts}</select>
  <span id="savedviews"></span>
  <button type="button" class="savebtn" onclick="saveView()">＋ Save current view</button></div>
<form class="controls" method="get" action="/">
  <input type="text" name="jql" value="{esc(jql)}" style="min-width:420px;flex:1" placeholder="JQL, e.g. project = YOBO ORDER BY created DESC">
  <label style="font-size:12px">Limit <select name="max">{maxopts}</select></label>
  <button type="submit">↻ Run (live)</button>
</form>
<div class="controls">
  <input id="q" type="search" placeholder="Filter loaded rows (client-side)…" oninput="filt()">
  <select id="statusFilter" onchange="filt()"><option value="">All statuses</option>{opts}</select>
  <span class="count" id="count" style="color:#5e6c84;font-size:12px"></span>
</div>
<div class="chips">{chips}</div>
<div class="bulkbar"><b id="selcount">0 selected</b>
  <select id="bulkver"><option value="">⤳ set fix version to…</option>{vopts}</select>
  <button type="button" id="bulkbtn" onclick="bulkApply()">Apply to selected</button>
  <span id="bulkprog" class="prog"><span class="spin"></span><span id="progtxt"></span></span></div>
</header>
<div class="wrap"><table id="t"><thead><tr>
<th class="selh"><input type="checkbox" id="selall" title="select all visible"></th><th>Key</th><th>Type</th><th>Summary</th><th>Status</th><th>Priority</th><th>Assignee</th><th>Reporter</th>
<th>Components</th><th>Labels</th><th>Fix Version/s (editable)</th><th>Resolution</th><th>Created</th><th>Updated</th><th>Due</th><th>Description</th>
</tr></thead><tbody>{''.join(rows)}</tbody></table></div>
<div id="toast"></div>
<script>
const rows=[...document.querySelectorAll('#t tbody tr')],q=document.getElementById('q'),sf=document.getElementById('statusFilter'),c=document.getElementById('count');
function filt(){{const t=q.value.toLowerCase(),s=sf.value;let n=0;rows.forEach(r=>{{const v=(!s||r.dataset.status===s)&&(!t||r.textContent.toLowerCase().includes(t));r.style.display=v?'':'none';if(v)n++}});c.textContent=n+' of '+rows.length}}
document.querySelectorAll('#t th').forEach((th,i)=>th.onclick=()=>{{if(i===0)return;const tb=document.querySelector('#t tbody'),a=th.dataset.a!=='1';th.dataset.a=a?'1':'0';[...tb.querySelectorAll('tr')].sort((x,y)=>{{const p=x.children[i].innerText.trim(),r=y.children[i].innerText.trim();return a?p.localeCompare(r,0,{{numeric:true}}):r.localeCompare(p,0,{{numeric:true}})}}).forEach(r=>tb.appendChild(r))}});
function toast(msg,ok){{const d=document.createElement('div');d.className='t '+(ok?'ok':'err');d.textContent=msg;document.getElementById('toast').appendChild(d);setTimeout(()=>d.remove(),4000)}}
function changeFix(sel){{
  const key=sel.dataset.key,cur=sel.dataset.cur,nv=sel.value;if(!nv)return;
  if(!confirm('Replace fix version of '+key+'\\n  '+(cur||'(none)')+'   →   '+nv+'\\n\\nThis writes to Jira. Proceed?')){{sel.value='';return;}}
  const tr=sel.closest('tr');tr.classList.add('saving');sel.disabled=true;
  const sp=document.createElement('span');sp.className='spin';sp.style.marginLeft='5px';sel.after(sp);
  fetch('/api/fixversion',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{key:key,name:nv,old:cur}})}})
   .then(r=>r.json()).then(d=>{{
     if(d.ok){{const cf=sel.closest('td').querySelector('.curfix');if(cf)cf.textContent=d.now;sel.dataset.cur=d.now;tr.classList.add('saved');toast(key+'  →  '+d.now+'  ✓',true);}}
     else{{toast(key+' failed: '+(d.error||d.status),false);}}
   }}).catch(e=>toast(key+' error: '+e,false))
   .finally(()=>{{tr.classList.remove('saving');sel.disabled=false;sel.value='';sp.remove();}});
}}
const selall=document.getElementById('selall'),selcount=document.getElementById('selcount');
function updSel(){{selcount.textContent=document.querySelectorAll('.rowsel:checked').length+' selected';}}
document.querySelectorAll('.rowsel').forEach(cb=>cb.addEventListener('change',updSel));
selall.addEventListener('change',()=>{{rows.forEach(r=>{{if(r.style.display!=='none'){{const cb=r.querySelector('.rowsel');if(cb)cb.checked=selall.checked;}}}});updSel();}});
async function bulkApply(){{
  const ver=document.getElementById('bulkver').value,checked=[...document.querySelectorAll('.rowsel:checked')];
  if(!ver){{alert('Pick a fix version first.');return;}}
  if(!checked.length){{alert('Select at least one item.');return;}}
  if(!confirm('Set fix version to "'+ver+'" for '+checked.length+' selected issue(s)?\\n\\nThis writes to Jira (replace mode).'))return;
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
function saveView(){{const jql=document.querySelector('input[name=jql]').value;if(!jql){{alert('Nothing to save.');return;}}
  const name=prompt('Name this saved view:');if(!name)return;
  const arr=JSON.parse(localStorage.getItem('jiraViews')||'[]');arr.push({{name:name,jql:jql}});localStorage.setItem('jiraViews',JSON.stringify(arr));loadViews();}}
loadViews();filt();updSel();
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

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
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
        path = urllib.parse.urlparse(self.path).path
        if path not in ("/api/fixversion", "/api/fixversion-bulk"):
            self.send_response(404); self.end_headers(); return
        try:
            n = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(n) or b"{}")
            result = do_set_fixversion_bulk(payload) if path.endswith("bulk") else do_set_fixversion(payload)
        except requests.exceptions.HTTPError as e:
            result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
        except Exception as e:
            result = {"ok": False, "error": str(e)}
        out = json.dumps(result).encode()
        self.send_response(200 if result.get("ok") else 500)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)

if __name__ == "__main__":
    print(f"Live+editable Jira view on http://{HOST}:{PORT}/")
    ThreadingHTTPServer((HOST, PORT), H).serve_forever()
