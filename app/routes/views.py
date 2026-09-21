"""The page route: GET / (and /index.html) — renders the live issue table."""
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from ..config import DEFAULT_JQL, JIRA_URL, PROJECT
from ..rendering import build_context
from ..templating import templates
from .. import jira_client as jc
from ..jira_client import STATUS_COLORS

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
@router.get("/index.html", response_class=HTMLResponse)
def index(request: Request):
    qp = request.query_params
    jql = qp.get("jql") or DEFAULT_JQL
    try:
        maxr = max(1, min(1000, int(qp.get("max", "200"))))
    except Exception:
        maxr = 200
    ctx = build_context(jql, maxr, qp.get("search"))
    return templates.TemplateResponse(request, "index.html", ctx)


@router.get("/ticket/{key}/edit", response_class=HTMLResponse)
def ticket_edit_page(request: Request, key: str):
    clean_key = (key or "").strip().upper()
    ctx = {"key": clean_key, "jira_url": JIRA_URL, "project": PROJECT}
    return templates.TemplateResponse(request, "ticket_edit.html", ctx)


@router.get("/versions", response_class=HTMLResponse)
def versions_page(request: Request):
    try:
        groups = jc.versions_page_data()
    except Exception:
        groups = []
    nver = sum(len(g["versions"]) for g in groups)
    try:
        from .. import db
        noted = db.versions_with_notes()
    except Exception:
        noted = set()
    ctx = {"groups": groups, "jira_url": JIRA_URL, "project": PROJECT, "nver": nver, "noted": noted}
    return templates.TemplateResponse(request, "versions.html", ctx)


@router.get("/release-notes", response_class=HTMLResponse)
def release_notes_page(request: Request):
    from .. import release_notes as rn
    ctx = {"prompt": rn.get_release_prompt(), "default_prompt": rn.DEFAULT_PROMPT,
           "model": "Claude Code (your login)", "has_key": rn.claude_ready(), "project": PROJECT}
    return templates.TemplateResponse(request, "release_notes.html", ctx)


@router.get("/workload", response_class=HTMLResponse)
def workload_page(request: Request):
    include_closed = request.query_params.get("all") == "1"
    try:
        rows = jc.workload_data(include_closed=include_closed)
    except Exception:
        rows = []
    # order each person's status chips by the canonical workflow order, then any extras
    status_order = list(STATUS_COLORS.keys())
    def ordered(statuses):
        known = [(s, statuses[s]) for s in status_order if s in statuses]
        extra = [(s, n) for s, n in statuses.items() if s not in STATUS_COLORS]
        return known + sorted(extra)
    people = [{"name": r["name"], "display": r["display"], "total": r["total"],
               "chips": ordered(r["statuses"])} for r in rows]
    total_tickets = sum(r["total"] for r in rows)
    assigned = sum(1 for r in rows if r["name"] != "__UNASSIGNED__")
    ctx = {"people": people, "jira_url": JIRA_URL, "project": PROJECT,
           "status_colors": STATUS_COLORS, "total_tickets": total_tickets,
           "nassignees": assigned, "include_closed": include_closed}
    return templates.TemplateResponse(request, "workload.html", ctx)


@router.get("/tempo", response_class=HTMLResponse)
def tempo_page(request: Request):
    ctx = {"jira_url": JIRA_URL, "project": PROJECT}
    return templates.TemplateResponse(request, "tempo.html", ctx)
