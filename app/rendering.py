"""Builds the context (HTML fragments + scalars) that templates/index.html renders.

This is the body of the old `render()` with the trailing HTML f-string removed:
instead of returning one big string, it returns a dict the Jinja template fills in.
The fragment-building logic (rows, chips, option lists) is unchanged, so output
is identical to the monolith.
"""
import re, datetime, urllib.parse
from collections import Counter

import requests

from .config import JIRA_URL
from . import jira_client as jc
from .jira_client import esc, fmt_dt, names, user, STATUS_COLORS, PRI_COLORS, AI_STATUS_FIELD

# Colours for the AI-triage tab (free-text field, but a small known value set in practice).
AI_STATUS_COLORS = {"Needs Work": "#d04437", "Unclear": "#97a0af",
                    "Partially Done": "#0052cc", "Done": "#006644"}

# Per-issue-type icon (lucide name) + colour — a Jira-style marker at the front of each row.
TYPE_ICONS = {
    "Bug":       ("circle-alert", "#e5493a"),
    "Story":     ("bookmark", "#36b37e"),
    "Task":      ("square-check-big", "#4b8ef0"),
    "Epic":      ("zap", "#8b5cf6"),
    "Sub-task":  ("git-branch", "#00a3bf"),
    "Subtask":   ("git-branch", "#00a3bf"),
    "Improvement": ("arrow-up", "#36b37e"),
    "New Feature": ("plus", "#8b5cf6"),
}


def type_icon(name):
    ic, col = TYPE_ICONS.get(name, ("circle-dot", "#7a869a"))
    return f'<i class="type-ic" data-lucide="{ic}" style="color:{col}" title="{esc(name)}"></i>'


def linked_tickets_cell(links):
    """Compact linked-ticket chips for the main issue table."""
    out = []
    for link in links or []:
        typ = link.get("type") or {}
        other = link.get("outwardIssue")
        rel = typ.get("outward")
        if not other:
            other = link.get("inwardIssue")
            rel = typ.get("inward")
        if not other:
            continue
        key = other.get("key") or ""
        if not key:
            continue
        fields = other.get("fields") or {}
        title = " · ".join(x for x in (rel or typ.get("name") or "linked", fields.get("summary") or "") if x)
        out.append(f'<a class="linked-chip" href="{JIRA_URL}/browse/{esc(key)}" target="_blank" '
                   f'title="{esc(title)}"><span>{esc(rel or typ.get("name") or "linked")}</span>{esc(key)}</a>')
    return "".join(out) if out else '<span class="muted">—</span>'


def build_context(jql, maxr):
    try:
        # per-row change + bulk dropdowns: a clear option first, then all versions grouped
        vopts = '<option value="__NONE__">— No fix version —</option>' + jc.all_version_options_grouped()
    except Exception:
        vopts = ""
    # Options for the "New ticket" form (each guarded so a hiccup never blanks the page).
    try: comp_opts = jc.component_options()          # clean (nothing pre-selected) — for the create modal
    except Exception: comp_opts = ""
    # Which components are already filtered in the current JQL? Pre-select them in the filter dropdown.
    _mc = re.search(r'component\s+in\s*\(([^)]*)\)', jql, re.I)
    if _mc:
        comp_sel = re.findall(r'"([^"]+)"', _mc.group(1))
    else:
        _mc1 = re.search(r'component\s*=\s*"([^"]+)"', jql, re.I)
        comp_sel = [_mc1.group(1)] if _mc1 else []
    try: comp_filter_opts = jc.component_options(comp_sel)   # pre-selected — for the filter
    except Exception: comp_filter_opts = ""
    # Global summary search — pre-fill the box + "include description" from the current JQL.
    _mgs = re.search(r'summary\s*~\s*"([^"]+)"', jql, re.I)
    gsearch_val = _mgs.group(1) if _mgs else ""   # raw — the template auto-escapes it
    gsdesc_checked = " checked" if re.search(r'description\s*~', jql, re.I) else ""
    # Assignee filter — pre-select the assignee in the current JQL (or the Unassigned sentinel).
    _ma = re.search(r'assignee\s*=\s*"([^"]+)"', jql, re.I)
    if _ma:
        cur_asg = _ma.group(1)
    elif re.search(r'assignee\s+is\s+EMPTY', jql, re.I):
        cur_asg = "__UNASSIGNED__"
    else:
        cur_asg = ""
    try: asg_filter_opts = jc.assignee_filter_options(cur_asg)
    except Exception: asg_filter_opts = ""
    # Ticket-type filter — pre-select the type(s) in the current JQL.
    _mt = re.search(r'issuetype\s+in\s*\(([^)]*)\)', jql, re.I)
    if _mt:
        type_sel = re.findall(r'"([^"]+)"', _mt.group(1))
    else:
        _mt1 = re.search(r'issuetype\s*=\s*"([^"]+)"', jql, re.I)
        type_sel = [_mt1.group(1)] if _mt1 else []
    try: type_filter_opts = jc.type_filter_options(type_sel)
    except Exception: type_filter_opts = ""
    try: user_opts = jc.assignable_users()
    except Exception: user_opts = ""
    try: type_opts = jc.project_issue_types()
    except Exception: type_opts = '<option value="Story" selected>Story</option>'
    try: create_ver_opts = jc.all_version_options_grouped()   # unreleased + released, grouped
    except Exception: create_ver_opts = ""
    # Target statuses for the bulk status-change control.
    bulk_status_opts = "".join(f'<option value="{esc(s)}">{esc(s)}</option>' for s in STATUS_COLORS)
    err = ""; issues = []; total = 0
    try:
        data = jc.jira_search(jql, maxr); issues = data["issues"]; total = data.get("total", len(issues))
    except requests.exceptions.HTTPError as e:
        err = f"JQL error ({e.response.status_code}): " + (e.response.text[:400] if e.response is not None else "")
    except Exception as e:
        err = f"Jira fetch failed: {e}"
    cnt = Counter(i["fields"]["status"]["name"] for i in issues)
    chips = "".join(f'<span class="chip" style="background:{STATUS_COLORS.get(s,"#42526e")}">{esc(s)} <b>{n}</b></span>' for s,n in cnt.most_common())
    # AI Status filter: distinct free-text AI Status values across the loaded issues → dropdown options (client-side filter).
    aicnt = Counter((i["fields"].get(AI_STATUS_FIELD) or "").strip() for i in issues)
    aicnt.pop("", None)
    ai_filter_opts = "".join(f'<option value="{esc(s)}">{esc(s)} ({n})</option>' for s, n in aicnt.most_common())
    ai_total = sum(aicnt.values())
    rows = []
    for it in issues:
        f = it["fields"]; k = it["key"]; st = f["status"]["name"]
        tname = (f.get("issuetype") or {}).get("name", "")
        pri = (f.get("priority") or {}).get("name","")
        desc = f.get("description") or ""
        desc_cell = f'<details><summary>view</summary><pre>{esc(desc)}</pre></details>' if desc else '<span class="muted">—</span>'
        curfix = names(f.get("fixVersions"))
        fixcell = (f'<span class="curfix">{esc(curfix) or "<span class=muted>—</span>"}</span>'
                   f'<select class="fixsel" data-key="{esc(k)}" data-cur="{esc(curfix)}" onchange="changeFix(this)">'
                   f'<option value="">⤳ change…</option>{vopts}</select>')
        ai = (f.get(AI_STATUS_FIELD) or "").strip()
        aicell = (f'<span class="ai-badge" style="background:{AI_STATUS_COLORS.get(ai, "#7a869a")}">{esc(ai)}</span>'
                  if ai else '<span class="muted">—</span>')
        asg = f.get('assignee') or {}
        asgcell = (f'<td class="assignee" data-key="{esc(k)}" data-asg="{esc(asg.get("name",""))}" title="Click to reassign">'
                   f'{esc(asg.get("displayName","")) or "<span class=muted>—</span>"}</td>')
        rows.append(f"""<tr data-status="{esc(st)}" data-aistatus="{esc(ai)}" data-type="{esc(tname)}"><td class="sel"><input type="checkbox" class="rowsel" data-key="{esc(k)}"></td><td class="key">{type_icon(tname)}<a href="{JIRA_URL}/browse/{k}" target="_blank">{k}</a></td>
        <td class="type" data-key="{esc(k)}" data-type="{esc(tname)}" title="Click to change type">{esc(tname)}</td><td class="summary">{esc(f.get('summary',''))}</td>
        <td><span class="badge" style="background:{STATUS_COLORS.get(st,'#42526e')}">{esc(st)}</span></td>
        <td class="aistatus">{aicell}</td>
        <td class="prio" data-key="{esc(k)}" data-pri="{esc(pri)}" title="Click to change priority"><span class="pri" style="color:{PRI_COLORS.get(pri,'#7a869a')}">{esc(pri) or '<span class=muted>—</span>'}</span></td>
        {asgcell}<td>{user(f.get('reporter'))}</td>
        <td class="comp" data-key="{esc(k)}" data-comp="{esc(', '.join(c.get('name','') for c in (f.get('components') or [])))}" title="Click to edit components">{names(f.get('components')) or '<span class=muted>—</span>'}</td>
        <td>{', '.join(esc(l) for l in f.get('labels',[])) or '<span class=muted>—</span>'}</td>
        <td class="linked">{linked_tickets_cell(f.get('issuelinks'))}</td>
        <td class="fixv">{fixcell}</td>
        <td>{esc((f.get('resolution') or {}).get('name','') or '—')}</td>
        <td class="date">{fmt_dt(f.get('created'))}</td><td class="date">{fmt_dt(f.get('updated'))}</td>
        <td class="date">{fmt_dt(f.get('duedate')) or '<span class=muted>—</span>'}</td><td class="desc">{desc_cell}</td></tr>""")
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    opts = "".join(f'<option value="{esc(s)}">{esc(s)} ({cnt[s]})</option>' for s in sorted(cnt))
    capped = total > len(issues)
    countinfo = "query error" if err else (f"{len(issues)} shown" + (f" of {total} — capped, raise limit" if capped else ""))
    QV = [("All · newest first", "project = YOBO ORDER BY created DESC")]
    qvbtns = "".join(f'<a class="qv" href="/?jql={urllib.parse.quote(j)}&max={maxr}" onclick="showLoading()">{esc(n)}</a>' for n, j in QV)
    maxopts = "".join(f'<option value="{m}"{" selected" if m==maxr else ""}>{m}</option>' for m in (100, 200, 500, 1000))
    errbanner = f'<div class="errbar">{esc(err)}</div>' if err else ""
    # Fix-version filter dropdown: option value = version name; pre-select the one in the current JQL.
    _mfv = re.search(r'fixVersion\s*=\s*"([^"]+)"', jql, re.I)
    cur_fv = _mfv.group(1) if _mfv else ("__NONE__" if re.search(r'fixVersion\s+is\s+EMPTY', jql, re.I) else "")
    try:
        # group by released/unreleased first, then product — matching the change dropdown
        buckets = {}
        for n, rel in jc.all_versions_meta():
            prod = re.sub(r"\s+[0-9].*$", "", n) or "Other"
            buckets.setdefault((rel, prod), []).append(n)
        vfopts = f'<option value="__NONE__"{" selected" if cur_fv == "__NONE__" else ""}>— No fix version —</option>'
        for released in (False, True):
            for prod in sorted(p for (r, p) in buckets if r == released):
                label = ("Released · " if released else "Unreleased · ") + prod
                vfopts += f'<optgroup label="{esc(label)}">'
                for n in sorted(buckets[(released, prod)], key=jc._vkey):
                    vfopts += f'<option value="{esc(n)}"{" selected" if n == cur_fv else ""}>{esc(n)}</option>'
                vfopts += "</optgroup>"
    except Exception:
        vfopts = ""
    # "Clear filters" CTA — only when a fix-version or component filter is currently applied.
    _allq = urllib.parse.quote("project = YOBO ORDER BY created DESC")
    clear_cta = (f'<a class="clearbtn" href="/?jql={_allq}&max={maxr}" onclick="showLoading()"><i data-lucide="x"></i>Clear filters</a>'
                 if (cur_fv or comp_sel or gsearch_val or cur_asg or type_sel) else "")

    return {
        "now": now, "countinfo": countinfo, "jira_url": JIRA_URL,
        "errbanner": errbanner, "qvbtns": qvbtns, "gsearch_val": gsearch_val,
        "gsdesc_checked": gsdesc_checked, "jql": jql, "maxopts": maxopts,
        "opts": opts, "vfopts": vfopts, "comp_filter_opts": comp_filter_opts,
        "clear_cta": clear_cta, "chips": chips, "vopts": vopts,
        "rows": "".join(rows), "type_opts": type_opts,
        "create_ver_opts": create_ver_opts, "comp_opts": comp_opts,
        "user_opts": user_opts, "maxr": maxr, "asg_filter_opts": asg_filter_opts,
        "type_filter_opts": type_filter_opts, "bulk_status_opts": bulk_status_opts,
        "status_colors": STATUS_COLORS, "ai_filter_opts": ai_filter_opts, "ai_total": ai_total,
        "user_opts_asg": jc.assignee_filter_options(""),
        "type_icons": {k: list(v) for k, v in TYPE_ICONS.items()},
        "type_edit_opts": jc.type_filter_options(),
        "comp_edit_opts": comp_opts, "bulk_type_opts": jc.type_filter_options(),
        "pri_edit_opts": "".join(f'<option value="{esc(p)}">{esc(p)}</option>' for p in PRI_COLORS),
        "pri_colors": PRI_COLORS,
    }
