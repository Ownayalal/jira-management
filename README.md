# Jira Management

A lightweight local tool for browsing and bulk-editing Jira (Server / Data Center) issues
from a fast web page — no Jira admin, no plugins. Built for the **YOBO** project workflow
(release / fix-version management) but works against any Jira Server instance.

The app is a small **FastAPI** service (the `app/` package): it serves a live web UI **and**
talks to the Jira REST API. Your token stays server-side and is never sent to the browser.

> **Architecture note:** the tool originally lived in one file (`live_server.py`). It has
> been split into a proper package so features are easy to add safely. `live_server.py` is
> kept only as a **deprecated fallback** and will be removed once the FastAPI version has
> proven itself in daily use — see [Project structure](#project-structure).

## Features

- **Live view** — issues fetched fresh from Jira on every load (fast: connection pooling + caching).
- **JQL-driven** — type any JQL, or use the built-in quick views.
- **Quick views** — All · newest, Unassigned New, My open, Updated recently.
- **Fix-version filter** — jump to any version, or "— No fix version —".
- **Jira saved filters** — your starred Jira filters appear in a dropdown.
- **Saved views** — save your own JQL as named chips (stored in your browser).
- **Edit fix versions** — inline per row **and** bulk (select many → set version → apply),
  with live progress, replace-mode, and confirmation before writing.
- **Audit log** — every change written to `logs/page_edits_log.tsv` (`old → new`).

## Setup

Requires Python 3.9+.

```bash
# 1. create a virtualenv and install dependencies
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 2. configure credentials
cp .env.example .env        # then edit .env with your JIRA_URL + JIRA_TOKEN
```

Get a **Personal Access Token** in Jira: *Profile → Personal Access Tokens → Create token*.

> This repo ships with a git-ignored `.env` already filled in for the original author's
> machine. If you cloned this fresh, create your own `.env` from `.env.example`.

## Run

```bash
# FastAPI app (recommended)
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8765
# or equivalently:  .venv/bin/python -m app.main
# then open http://127.0.0.1:8765/
```

The page defaults to the current release view; use the JQL box / quick views / dropdowns to
navigate. Edits write straight to Jira.

Override host/port/db via environment variables: `HOST`, `PORT`, `DB_PATH`.

### Tests

```bash
.venv/bin/pip install pytest httpx
.venv/bin/python -m pytest -q
```

The suite runs fully offline (Jira is mocked). It includes a **parity** check that the
FastAPI rendering produces byte-identical HTML fragments to the legacy `live_server.py`,
plus smoke tests for routing, templating, static files, and the write endpoints.

### Legacy fallback

The FastAPI app supports the current workflow segment **Ready for Deploy → Prod Testing →
Prod Tested → Pending Verification**. Status filters, inline/bulk controls and ticket
creation place Prod Testing in workflow order. Explicit destination moves use Jira's
available transitions and verify each intermediate result; Jira permissions still apply.

For backward destinations, the app prefers a direct transition. When none exists, it
can reset through Blocked, then New if needed, and advance through permitted steps to
the selected destination. The reset preserves the assignee and stops on unavailable
steps, denied permissions, conflicting edits or unverifiable results, reporting the
last verified status. An issue already in Blocked resumes without repeating Blocked.
Forward moves do not automatically reset when their next step is unavailable.

The deprecated monolith below does not provide the modern status-transition endpoint.
The historical `ut_to_pv.sh` and `rfd_to_pv.sh` helpers expect a direct transition from
Ready for Deploy to Pending Verification and are incompatible with the new intermediate
steps. Use the FastAPI app for status moves. These scripts are not updated by this fix;
`ut_to_pv.sh` can stop after partially moving an issue to Ready for Deploy.

The pre-refactor monolith still runs if ever needed:

```bash
.venv/bin/python live_server.py   # deprecated — same UI, single file
```

## Configuration

Config is read from real environment variables first, then from `.env`:

| Var | Required | Default | Meaning |
|-----|----------|---------|---------|
| `JIRA_URL` | yes | — | Base URL, e.g. `https://jira.yourcompany.com` |
| `JIRA_TOKEN` | yes | — | Personal Access Token (Bearer auth) |
| `JIRA_PROJECT` | no | `YOBO` | Project key used by version dropdowns |

## Project structure

```
jira-management/
├── app/                      # the FastAPI application
│   ├── main.py               # app wiring: routes, static mount, startup
│   ├── config.py             # env/.env loading, paths, constants
│   ├── jira_client.py        # Jira REST layer: session, retry, caches, reads + writes
│   ├── rendering.py          # builds the HTML fragments the template needs
│   ├── templating.py         # the Jinja2 environment
│   ├── db.py                 # SQLite scaffold (connection + migration runner, no tables yet)
│   ├── routes/
│   │   ├── views.py          # GET /  — the live issue table
│   │   └── api.py            # POST /api/*  — fixversion, bulk, create-issue, attach
│   └── templates/
│       └── index.html        # the page (Jinja2), was an inline Python string
├── static/
│   ├── css/app.css           # extracted styles
│   ├── js/app.js             # extracted frontend JS
│   └── vendor/               # Tom Select, SweetAlert2, Lucide
├── tests/
│   └── test_smoke.py         # parity vs monolith + routing/template/static/api smoke
├── live_server.py            # DEPRECATED single-file version (kept as fallback)
├── data/                     # SQLite db lives here (git-ignored)
├── logs/                     # audit logs (git-ignored)
├── .env / .env.example       # credentials (real one git-ignored)
├── requirements.txt
├── README.md
└── scripts/                  # optional CLI helpers
    ├── jira.sh               # quick Jira reads/updates from the terminal
    ├── gen_html.py           # one-off static HTML report generator
    ├── ut_to_pv.sh           # bulk: "Under Testing" → "Pending Verification" (2-hop)
    ├── rfd_to_pv.sh          # bulk: "Ready for Deploy" → "Pending Verification" (1-hop)
    ├── run_batches.sh        # loop ut_to_pv in batches
    └── run_batches_rfd.sh    # loop rfd_to_pv in batches
```

## Security

- The token lives only in `.env` (git-ignored) — it is **never** hardcoded into the
  source and **never** sent to the browser (the server makes all Jira calls).
- The server binds to `127.0.0.1` only (not reachable from the network).
- Fix-version edits are **replace-mode** and idempotent; every write is logged with its
  previous value for rollback.

## Notes

- Built for Jira **Server / Data Center** (REST API v2, Bearer PAT auth).
- Bulk edits run ~6 requests in parallel; a 20-ticket change takes a few seconds.

## Similar-title recovery

The main ticket search keeps its normal results first. If a search submitted through the search field finds none, it can show clearly labelled similar titles using meaningful word overlap. For example, a differently worded WhatsApp content-plan query can recover the current Marketing Calendar ticket. Filters still apply, and exact ticket keys and manually entered JQL retain their existing behavior. Include-description matching remains opt-in. Recovery checks at most 200 candidates and reports when that candidate set is incomplete; it is lexical matching rather than unrestricted semantic search. Jira failures show a retry action instead of appearing as a successful empty result.
