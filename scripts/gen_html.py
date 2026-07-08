#!/usr/bin/env python3
import json, html, datetime, sys

import os
_BASE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(_BASE, "..", "logs", "mp124.json")
OUT = os.path.join(_BASE, "..", "mp_1.24.html")
BASE = "https://jira.jetdevs.com"
RELEASE = "Merchant Portal 1.24"

with open(SRC) as f:
    data = json.load(f)
issues = data["issues"]

def esc(x): return html.escape(str(x)) if x is not None else ""
def fmt_dt(s):
    if not s: return ""
    try:
        return datetime.datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").strftime("%Y-%m-%d %H:%M")
    except Exception:
        return esc(s[:16])
def names(lst, key="name"):
    return ", ".join(esc(i.get(key,"")) for i in (lst or []))
def user(u): return esc(u["displayName"]) if u else "—"

STATUS_COLORS = {
    "New":"#42526e","Assigned":"#5243aa","In Progress":"#0052cc","Ready for Code Review":"#0747a6",
    "Ready for Test":"#6554c0","Under Testing":"#ff8b00","Ready for Deploy":"#00857a",
    "Pending Verification":"#008da6","Done":"#006644","Cancelled":"#97a0af",
}
PRI_COLORS = {"1 - Highest":"#cd1317","2 - High":"#d04437","3 - Medium":"#e2900f","4 - Low":"#57a55a","5 - Lowest":"#7a869a"}

# status summary
from collections import Counter
cnt = Counter(i["fields"]["status"]["name"] for i in issues)
summary_html = "".join(
    f'<span class="chip" style="background:{STATUS_COLORS.get(s,"#42526e")}">{esc(s)} <b>{n}</b></span>'
    for s,n in cnt.most_common())

rows = []
for it in issues:
    f = it["fields"]
    key = it["key"]
    st = f["status"]["name"]
    stc = STATUS_COLORS.get(st,"#42526e")
    pri = (f.get("priority") or {}).get("name","")
    pric = PRI_COLORS.get(pri,"#7a869a")
    desc = f.get("description") or ""
    desc_cell = (f'<details><summary>view</summary><pre>{esc(desc)}</pre></details>' if desc else '<span class="muted">—</span>')
    fixv = names(f.get("fixVersions"))
    rows.append(f"""<tr data-status="{esc(st)}" data-key="{esc(key)}">
      <td class="key"><a href="{BASE}/browse/{key}" target="_blank">{key}</a></td>
      <td>{esc((f.get('issuetype') or {}).get('name',''))}</td>
      <td class="summary">{esc(f.get('summary',''))}</td>
      <td><span class="badge" style="background:{stc}">{esc(st)}</span></td>
      <td><span class="pri" style="color:{pric}">{esc(pri)}</span></td>
      <td>{user(f.get('assignee'))}</td>
      <td>{user(f.get('reporter'))}</td>
      <td>{names(f.get('components')) or '<span class="muted">—</span>'}</td>
      <td>{(", ".join(esc(l) for l in f.get('labels',[]))) or '<span class="muted">—</span>'}</td>
      <td class="fixv">{esc(fixv)}</td>
      <td>{names(f.get('versions')) or '<span class="muted">—</span>'}</td>
      <td>{esc((f.get('resolution') or {}).get('name','') or '—')}</td>
      <td class="date">{fmt_dt(f.get('created'))}</td>
      <td class="date">{fmt_dt(f.get('updated'))}</td>
      <td class="date">{fmt_dt(f.get('duedate')) or '<span class="muted">—</span>'}</td>
      <td class="desc">{desc_cell}</td>
    </tr>""")

gen = datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
statuses = sorted(cnt.keys())
opts = "".join(f'<option value="{esc(s)}">{esc(s)} ({cnt[s]})</option>' for s in statuses)

HTML = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{RELEASE} — Issue Review</title>
<style>
  :root {{ --border:#dfe1e6; --bg:#f4f5f7; --ink:#172b4d; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font:13px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif; color:var(--ink); background:var(--bg); }}
  header {{ padding:18px 22px; background:#fff; border-bottom:1px solid var(--border); position:sticky; top:0; z-index:5; }}
  h1 {{ margin:0 0 4px; font-size:19px; }}
  .meta {{ color:#5e6c84; font-size:12px; }}
  .chips {{ margin-top:10px; display:flex; flex-wrap:wrap; gap:6px; }}
  .chip {{ color:#fff; padding:2px 9px; border-radius:12px; font-size:11px; }}
  .chip b {{ font-weight:700; }}
  .controls {{ margin-top:12px; display:flex; gap:10px; flex-wrap:wrap; align-items:center; }}
  .controls input, .controls select {{ padding:6px 9px; border:1px solid var(--border); border-radius:5px; font-size:13px; }}
  #q {{ min-width:260px; }}
  .count {{ color:#5e6c84; font-size:12px; }}
  .wrap {{ overflow-x:auto; padding:0 12px 40px; }}
  table {{ border-collapse:collapse; width:100%; background:#fff; margin-top:12px; font-size:12px; }}
  th,td {{ border:1px solid var(--border); padding:6px 8px; text-align:left; vertical-align:top; }}
  th {{ background:#fafbfc; position:sticky; top:0; cursor:pointer; white-space:nowrap; font-size:11px; text-transform:uppercase; letter-spacing:.03em; color:#5e6c84; }}
  tr:nth-child(even) td {{ background:#fbfbfc; }}
  td.key a {{ font-weight:700; color:#0052cc; text-decoration:none; white-space:nowrap; }}
  td.summary {{ min-width:260px; }}
  td.fixv {{ font-weight:600; color:#5243aa; white-space:nowrap; }}
  td.date {{ white-space:nowrap; color:#5e6c84; }}
  .badge {{ color:#fff; padding:2px 8px; border-radius:4px; font-size:11px; white-space:nowrap; display:inline-block; }}
  .pri {{ font-weight:600; white-space:nowrap; }}
  .muted {{ color:#b3bac5; }}
  td.desc {{ max-width:360px; }}
  td.desc pre {{ white-space:pre-wrap; word-break:break-word; margin:6px 0 0; font:12px/1.4 ui-monospace,Menlo,monospace; background:#f4f5f7; padding:8px; border-radius:4px; max-height:280px; overflow:auto; }}
  details summary {{ cursor:pointer; color:#0052cc; }}
</style></head>
<body>
<header>
  <h1>{RELEASE} — Issue Review</h1>
  <div class="meta">Generated {gen} · {len(issues)} issues (Cancelled excluded) · source: {BASE}</div>
  <div class="chips">{summary_html}</div>
  <div class="controls">
    <input id="q" type="search" placeholder="Filter by key, summary, assignee…">
    <select id="statusFilter"><option value="">All statuses</option>{opts}</select>
    <span class="count" id="count"></span>
  </div>
</header>
<div class="wrap">
<table id="t">
<thead><tr>
  <th>Key</th><th>Type</th><th>Summary</th><th>Status</th><th>Priority</th>
  <th>Assignee</th><th>Reporter</th><th>Components</th><th>Labels</th>
  <th>Fix Version/s</th><th>Affects</th><th>Resolution</th>
  <th>Created</th><th>Updated</th><th>Due</th><th>Description</th>
</tr></thead>
<tbody>
{''.join(rows)}
</tbody>
</table>
</div>
<script>
const rows = Array.from(document.querySelectorAll('#t tbody tr'));
const q = document.getElementById('q'), sf = document.getElementById('statusFilter'), cnt = document.getElementById('count');
function apply() {{
  const term = q.value.toLowerCase(), st = sf.value; let shown=0;
  rows.forEach(r => {{
    const okS = !st || r.dataset.status === st;
    const okQ = !term || r.textContent.toLowerCase().includes(term);
    const vis = okS && okQ; r.style.display = vis ? '' : 'none'; if (vis) shown++;
  }});
  cnt.textContent = shown + ' of ' + rows.length + ' shown';
}}
q.addEventListener('input', apply); sf.addEventListener('change', apply);
// column sort
document.querySelectorAll('#t th').forEach((th,i)=>th.addEventListener('click',()=>{{
  const tb=document.querySelector('#t tbody'); const asc=!(th.dataset.asc==='1'); th.dataset.asc=asc?'1':'0';
  Array.from(tb.querySelectorAll('tr')).sort((a,b)=>{{
    const x=a.children[i].innerText.trim(), y=b.children[i].innerText.trim();
    return asc ? x.localeCompare(y,undefined,{{numeric:true}}) : y.localeCompare(x,undefined,{{numeric:true}});
  }}).forEach(r=>tb.appendChild(r));
}}));
apply();
</script>
</body></html>"""

with open(OUT,"w") as f:
    f.write(HTML)
print("wrote", OUT, "(", len(HTML), "bytes )")
