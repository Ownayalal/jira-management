"""Write endpoints — fix version (single + bulk), create issue, attach file.

Behaviour matches the monolith: JSON in / JSON out, HTTP 200 on ok else 500,
errors captured into {"ok": False, ...} rather than raising to the client.
"""
import json
import tempfile
import urllib.parse
from fastapi import APIRouter, Request, Query
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
import requests

from .. import jira_client as jc
from .. import release_notes as rn

router = APIRouter()
UPLOAD_SPOOL_MAX = 8 * 1024 * 1024


def _respond(result):
    return JSONResponse(content=result, status_code=200 if result.get("ok") else 500)


async def _jira(fn, *args, **kwargs):
    return await run_in_threadpool(fn, *args, **kwargs)


async def _upload_to_tempfile(request: Request):
    tmp = tempfile.SpooledTemporaryFile(max_size=UPLOAD_SPOOL_MAX, mode="w+b")
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        tmp.write(chunk)
    tmp.seek(0)
    return tmp, size


@router.post("/api/fixversion")
async def fixversion(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_set_fixversion, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/fixversion-bulk")
async def fixversion_bulk(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_set_fixversion_bulk, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.get("/api/create-statuses")
async def create_statuses(issuetype: str = Query(...)):
    try:
        statuses = await _jira(jc.create_status_names, issuetype)
        return JSONResponse(content={"ok": True, "statuses": statuses})
    except Exception:
        return JSONResponse(content={"ok": False, "error": "Status options could not be loaded. Retry, or use Jira's default status."}, status_code=502)


@router.post("/api/create-issue")
async def create_issue(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_create_issue, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/duplicate-issue")
async def duplicate_issue(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_duplicate_issue, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/summary")
async def set_summary(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_set_summary, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/description")
async def set_description(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_set_description, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/status-aging")
async def status_aging(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.status_aging, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.get("/api/ticket-suggest")
async def ticket_suggest(q: str = ""):
    try:
        results = await _jira(jc.ticket_suggest, q)
        return JSONResponse(content={"ok": True, "results": results}, status_code=200)
    except Exception as e:
        return JSONResponse(content={"ok": False, "error": str(e), "results": []}, status_code=200)


@router.post("/api/summary-lookup")
async def summary_lookup(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.lookup_summary_statuses, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/transition")
async def transition(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_transition, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/priority")
async def set_priority(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_set_priority, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/issuetype")
async def set_issuetype(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_set_type, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/components")
async def set_components(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_set_components, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.get("/api/link-types")
async def link_types():
    try:
        types = await _jira(jc.link_types)
        return JSONResponse(content={"ok": True, "types": types}, status_code=200)
    except Exception as e:
        return JSONResponse(content={"ok": False, "error": str(e)}, status_code=200)


@router.post("/api/link-issue")
async def link_issue(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_link_issue, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/unlink-issue")
async def unlink_issue(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_unlink_issue, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/assignee")
async def set_assignee(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_set_assignee, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/reporter")
async def set_reporter(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_set_reporter, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.get("/api/issue-exists/{key}")
async def issue_exists(key: str):
    # Any failure → treat as "not exists" so the caller safely falls back to a summary search.
    try:
        exists = await _jira(jc.issue_exists, key)
        return JSONResponse(content={"ok": True, "exists": exists}, status_code=200)
    except Exception:
        return JSONResponse(content={"ok": True, "exists": False}, status_code=200)


@router.get("/api/issue/{key}")
async def issue_detail(key: str):
    try:
        result = await _jira(jc.issue_detail, key)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/comment")
async def add_comment(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.add_comment, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.get("/api/attachment/{att_id}")
async def attachment(att_id: str):
    # Proxy a Jira-protected attachment through our authenticated session so the browser can render it.
    try:
        got = await _jira(jc.attachment_bytes, att_id)
        if not got:
            return Response(content=b"", status_code=404)
        data, ctype = got
        return Response(content=data, media_type=ctype,
                        headers={"Cache-Control": "private, max-age=3600"})
    except Exception:
        return Response(content=b"", status_code=502)


@router.post("/api/delete-attachment")
async def delete_attachment(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_delete_attachment, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.get("/api/versions")
async def list_versions():
    try:
        versions = await _jira(jc.list_versions_full)
        return JSONResponse(content={"ok": True, "versions": versions}, status_code=200)
    except Exception as e:
        return JSONResponse(content={"ok": False, "error": str(e)}, status_code=500)


@router.get("/api/version-options")
async def version_options(fresh: str = "0", selected: str = ""):
    try:
        result = await _jira(jc.version_options_payload, fresh in ("1", "true", "yes"), selected)
        return JSONResponse(content=result, status_code=200)
    except Exception as e:
        return JSONResponse(content={"ok": False, "error": str(e)}, status_code=500)


@router.get("/api/component-options")
async def component_options(fresh: str = "0", selected: str = ""):
    try:
        selected_vals = [s for s in selected.split("|") if s]
        result = await _jira(jc.component_options_payload, fresh in ("1", "true", "yes"), selected_vals)
        return JSONResponse(content=result, status_code=200)
    except Exception as e:
        return JSONResponse(content={"ok": False, "error": str(e)}, status_code=500)


@router.get("/api/components")
async def list_components():
    try:
        components = await _jira(jc.list_components_full)
        return JSONResponse(content={"ok": True, "components": components}, status_code=200)
    except Exception as e:
        return JSONResponse(content={"ok": False, "error": str(e)}, status_code=500)


@router.get("/api/tempo-worklogs")
async def tempo_worklogs(date_from: str = Query(..., alias="from"), date_to: str = Query(..., alias="to"), offsetDays: int = -7):
    try:
        result = await _jira(jc.tempo_worklogs_payload, date_from, date_to, offsetDays)
        return JSONResponse(content=result, status_code=200)
    except Exception as e:
        return JSONResponse(content={"ok": False, "error": str(e)}, status_code=500)


@router.post("/api/tempo-move")
async def tempo_move(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_tempo_move, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/tempo-worklog")
async def add_tempo_worklog(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_add_tempo_worklog, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.put("/api/tempo-worklog")
async def update_tempo_worklog(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_update_tempo_worklog, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/create-version")
async def create_version(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_create_version, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/create-versions-bulk")
async def create_versions_bulk(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_create_versions_bulk, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/create-component")
async def create_component(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_create_component, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/update-version")
async def update_version(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_update_version, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.get("/api/version-stats/{vid}")
async def version_stats(vid: str, name: str = ""):
    try:
        result = await _jira(jc.version_stats, vid, name or None)
        return JSONResponse(content=result, status_code=200)
    except Exception as e:
        return JSONResponse(content={"ok": False, "error": str(e)}, status_code=200)


@router.get("/api/version-ready-count")
async def version_ready_count(name: str = ""):
    try:
        result = await _jira(jc.version_ready_count, name)
        return JSONResponse(content=result, status_code=200)
    except Exception as e:
        return JSONResponse(content={"ok": False, "error": str(e)}, status_code=200)


@router.post("/api/version-release-preview")
async def version_release_preview(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.version_release_preview, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/version-rfd-to-pv")
async def version_rfd_to_pv(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_version_rfd_to_pv, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.get("/api/release-note-prompt")
async def get_release_prompt():
    try:
        return JSONResponse(content={"ok": True, "prompt": rn.get_release_prompt(),
                                     "default": rn.DEFAULT_PROMPT, "model": "Claude Code (your login)",
                                     "hasKey": rn.claude_ready()}, status_code=200)
    except Exception as e:
        return JSONResponse(content={"ok": False, "error": str(e)}, status_code=200)


@router.post("/api/release-note-prompt")
async def save_release_prompt(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = rn.set_release_prompt(payload.get("prompt"))
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/generate-release-note")
async def generate_release_note(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = rn.generate_release_note(payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.get("/api/release-note")
async def get_release_note(name: str = ""):
    try:
        note = rn.get_saved_note(name)
        if not note:
            return JSONResponse(content={"ok": True, "exists": False}, status_code=200)
        return JSONResponse(content={"ok": True, "exists": True, **note}, status_code=200)
    except Exception as e:
        return JSONResponse(content={"ok": False, "error": str(e)}, status_code=200)


@router.post("/api/release-note")
async def save_release_note(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = rn.save_note((payload.get("name") or "").strip(), payload.get("markdown"))
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/move-version")
async def move_version(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_move_version, payload)
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)


@router.post("/api/delete-version")
async def delete_version(request: Request):
    try:
        payload = json.loads(await request.body() or b"{}")
        result = await _jira(jc.do_delete_version, payload)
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
        content_type = request.headers.get("X-File-Type") or request.headers.get("Content-Type") or "application/octet-stream"
        data, size = await _upload_to_tempfile(request)
        try:
            result = await _jira(jc.do_attach, key, fn, data, size, content_type)
        finally:
            data.close()
    except requests.exceptions.HTTPError as e:
        result = {"ok": False, "status": e.response.status_code, "error": e.response.text[:300]}
    except Exception as e:
        result = {"ok": False, "error": str(e)}
    return _respond(result)
