"""The page route: GET / (and /index.html) — renders the live issue table."""
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from ..config import DEFAULT_JQL
from ..rendering import build_context
from ..templating import templates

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
    ctx = build_context(jql, maxr)
    return templates.TemplateResponse(request, "index.html", ctx)
