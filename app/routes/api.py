"""Write endpoints — fix version (single + bulk), create issue, attach file.

Behaviour matches the monolith: JSON in / JSON out, HTTP 200 on ok else 500,
errors captured into {"ok": False, ...} rather than raising to the client.
"""
import json
import urllib.parse
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
import requests

from .. import jira_client as jc

router = APIRouter()


def _respond(result):
    return JSONResponse(content=result, status_code=200 if result.get("ok") else 500)


@router.post("/api/fixversion")
async def fixversion(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = jc.do_set_fixversion(payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/fixversion-bulk")
async def fixversion_bulk(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = jc.do_set_fixversion_bulk(payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/create-issue")
async def create_issue(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = jc.do_create_issue(payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/attach")
async def attach(request: Request):
    # Raw file bytes in the body; filename in header; issue key in query.
    try:
        key = request.query_params.get("key", "")
        fn = urllib.parse.unquote(request.headers.get("X-Filename", "upload.bin"))
        data = await request.body()
        result = jc.do_attach(key, fn, data)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)
