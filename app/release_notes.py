"""One-click release-note generation for a fix version.

Gathers a version's tickets (summary + description) and asks Claude to write release
notes, using a prompt the user can edit and iterate on (stored in the settings table).

Generation runs through your LOCAL Claude Code CLI (`claude -p`), so it uses your
Claude subscription login — no API key and no extra per-token cost.
"""
import shutil
import subprocess
import datetime

from . import db
from . import jira_client as jc
from .config import RELEASE_NOTE_MODEL, PROJECT, CLAUDE_BIN

PROMPT_KEY = "release_note_prompt"

DEFAULT_PROMPT = """Generate release notes from the provided Jira tickets. Follow these rules exactly:

1. Start with a title line containing the release version and date, e.g. "# {version} - {date}". \
Use the Release date given in the context; if it is "not set", use the Today date given in the context. \
Never invent a date.
2. Group items into two sections: "## New Features & Improvements" and "## Bug Fixes". \
Omit a section entirely if it has no items.
3. Do NOT include ticket numbers, keys, assignees, or any internal ticket details.
4. Format each item as: "**Feature title** - one concise sentence describing what changed and the benefit."
5. Keep every description to a single short, direct line - no filler words.
6. Use a plain hyphen "-" as the separator, never an em dash.
7. For phased features, state which phase this is and whether more phases are coming.
8. Only include changes that are supported by the tickets - do not invent anything. \
Skip tickets that were cancelled or clearly not shipped.
9. Output Markdown only, with no preamble such as "Here are the release notes"."""


def get_release_prompt():
    return db.get_setting(PROMPT_KEY) or DEFAULT_PROMPT


def set_release_prompt(text):
    text = (text or "").strip()
    if not text:
        return {"ok": False, "error": "Prompt cannot be empty."}
    db.set_setting(PROMPT_KEY, text)
    return {"ok": True}


def gather_version_tickets(version_name):
    """Tickets in a fix version with the fields the model needs (summary + description)."""
    jql = f"project = {PROJECT} AND fixVersion = {jc._jql_quote(version_name)} ORDER BY issuetype, key ASC"
    rows = []
    for it in jc._search_all(jql, "summary,description,status,issuetype"):
        f = it.get("fields") or {}
        rows.append({
            "key": it.get("key") or "",
            "type": (f.get("issuetype") or {}).get("name") or "",
            "status": (f.get("status") or {}).get("name") or "",
            "summary": f.get("summary") or "",
            "description": (f.get("description") or "").strip(),
        })
    return rows


def _format_tickets(rows):
    out = []
    for r in rows:
        line = f"- {r['key']} [{r['type']}, {r['status']}] {r['summary']}"
        if r["description"]:
            desc = r["description"].replace("\r\n", "\n")
            # keep it bounded so a few huge descriptions don't blow the context
            if len(desc) > 1200:
                desc = desc[:1200] + " …"
            indented = "\n".join("    " + ln for ln in desc.split("\n"))
            line += "\n" + indented
        out.append(line)
    return "\n".join(out)


def claude_bin():
    """Resolve the `claude` executable (explicit CLAUDE_BIN, then PATH)."""
    return CLAUDE_BIN or shutil.which("claude")


def claude_ready():
    """Is the Claude Code CLI available for generation?"""
    return bool(claude_bin())


def call_claude(system, user, model=None, timeout=180):
    """Generate via the local Claude Code CLI (`claude -p`) using your subscription login."""
    exe = claude_bin()
    if not exe:
        return {"ok": False, "error": "Claude Code CLI not found. Install it or set CLAUDE_BIN in .env."}
    prompt = system.strip() + "\n\n" + user
    cmd = [exe, "-p", "--output-format", "text"]
    if model:
        cmd += ["--model", model]
    try:
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "Generation timed out (Claude Code took too long)."}
    except Exception as e:
        return {"ok": False, "error": f"Could not run Claude Code: {e}"}
    combined = (r.stdout or "") + (r.stderr or "")
    if "Please run /login" in combined or "Not logged in" in combined:
        return {"ok": False, "error": "Claude Code isn't logged in. Run `claude` in a terminal, log in, then retry."}
    out = (r.stdout or "").strip()
    if r.returncode != 0 or not out:
        return {"ok": False, "error": (r.stderr or f"claude exited with code {r.returncode}").strip()[:400] or "No output from Claude Code."}
    return {"ok": True, "text": out, "model": model or "Claude Code (your login)"}


def generate_release_note(payload):
    version = (payload.get("name") or payload.get("version") or "").strip()
    if not version:
        return {"ok": False, "error": "Version name is required."}
    if not claude_ready():
        return {"ok": False, "error": "Claude Code CLI not found on the server. Install it (or set CLAUDE_BIN in .env), then reload."}
    rows = gather_version_tickets(version)
    if not rows:
        return {"ok": False, "error": f"No tickets found in fix version “{version}”."}
    rel_date = _version_release_date(version)
    today = datetime.date.today().isoformat()
    system = get_release_prompt()
    user = (f"Release: {version}\nRelease date: {rel_date or 'not set'}\nToday: {today}\n"
            f"Ticket count: {len(rows)}\n\nTickets:\n{_format_tickets(rows)}")
    res = call_claude(system, user, model=RELEASE_NOTE_MODEL or None)
    if not res.get("ok"):
        return res
    saved = db.save_release_note(version, res["text"], len(rows))   # persist (Option A)
    return {"ok": True, "version": version, "markdown": res["text"],
            "ticketCount": len(rows), "model": res.get("model"), "updatedAt": saved}


def _version_release_date(version):
    try:
        return next((v.get("releaseDate") or "" for v in jc.list_versions_full() if v.get("name") == version), "")
    except Exception:
        return ""


def get_saved_note(version):
    """Load a previously generated/saved note for a version (or None)."""
    return db.get_release_note(version)


def save_note(version, markdown):
    """Persist a manually edited note."""
    if not version:
        return {"ok": False, "error": "Version name is required."}
    updated = db.save_release_note(version, markdown or "", None)
    return {"ok": True, "updatedAt": updated}
