"""One-click release-note generation for a fix version.

Gathers a version's tickets (summary + description) and asks Anthropic Claude to
write release notes, using a prompt the user can edit and iterate on (stored in the
settings table). The prompt is the SYSTEM instruction; the version's tickets are
supplied automatically as the user message.
"""
import requests

from . import db
from . import jira_client as jc
from .config import ANTHROPIC_API_KEY, RELEASE_NOTE_MODEL, PROJECT

PROMPT_KEY = "release_note_prompt"

DEFAULT_PROMPT = """You are a release-notes writer for a SaaS product. You will be given a release \
name (fix version) and the list of tickets shipped in it (each with a key, type, status, \
summary, and description). Write clear, professional release notes in Markdown.

Guidelines:
- Open with a 1-2 sentence overview of what this release delivers.
- Group changes under headings: "## ✨ New Features", "## 🛠 Improvements", "## 🐛 Bug Fixes". \
Omit any section that has no items.
- Each item is one concise, user-facing sentence describing the benefit — rewrite internal \
ticket wording into plain language a customer or stakeholder understands. End each item with \
the ticket key in parentheses, e.g. (YOBO-1234).
- Do not invent changes that aren't supported by the tickets. Skip tickets that were cancelled \
or clearly not shipped.
- Keep it crisp and scannable. No preamble like "Here are the release notes"."""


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


def call_anthropic(system, user, model=None, max_tokens=4000):
    """Call the Anthropic Messages API via requests (no SDK dependency)."""
    if not ANTHROPIC_API_KEY:
        return {"ok": False, "error": "No ANTHROPIC_API_KEY set. Add it to your .env to enable generation."}
    try:
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": ANTHROPIC_API_KEY,
                     "anthropic-version": "2023-06-01",
                     "content-type": "application/json"},
            json={"model": model or RELEASE_NOTE_MODEL, "max_tokens": max_tokens,
                  "system": system, "messages": [{"role": "user", "content": user}]},
            timeout=180)
    except requests.exceptions.RequestException as e:
        return {"ok": False, "error": f"Could not reach Anthropic API: {e}"}
    if r.status_code >= 300:
        detail = r.text[:300]
        return {"ok": False, "status": r.status_code, "error": f"Anthropic API error: {detail}"}
    data = r.json()
    text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
    return {"ok": True, "text": text, "model": data.get("model", model or RELEASE_NOTE_MODEL)}


def generate_release_note(payload):
    version = (payload.get("name") or payload.get("version") or "").strip()
    if not version:
        return {"ok": False, "error": "Version name is required."}
    if not ANTHROPIC_API_KEY:
        return {"ok": False, "error": "No ANTHROPIC_API_KEY set. Add it to your .env, then reload."}
    rows = gather_version_tickets(version)
    if not rows:
        return {"ok": False, "error": f"No tickets found in fix version “{version}”."}
    system = get_release_prompt()
    user = f"Release: {version}\nTicket count: {len(rows)}\n\nTickets:\n{_format_tickets(rows)}"
    res = call_anthropic(system, user)
    if not res.get("ok"):
        return res
    return {"ok": True, "version": version, "markdown": res["text"],
            "ticketCount": len(rows), "model": res.get("model")}
