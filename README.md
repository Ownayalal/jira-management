# Jira Management

A lightweight local tool for browsing and bulk-editing Jira (Server / Data Center) issues
from a fast web page — no Jira admin, no plugins. Built for the **YOBO** project workflow
(release / fix-version management) but works against any Jira Server instance.

The whole app is a single Python file (`live_server.py`): it serves a live web UI **and**
talks to the Jira REST API. Your token stays server-side and is never sent to the browser.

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
# 1. install the one dependency
pip3 install -r requirements.txt

# 2. configure credentials
cp .env.example .env        # then edit .env with your JIRA_URL + JIRA_TOKEN
```

Get a **Personal Access Token** in Jira: *Profile → Personal Access Tokens → Create token*.

> This repo ships with a git-ignored `.env` already filled in for the original author's
> machine. If you cloned this fresh, create your own `.env` from `.env.example`.

## Run

```bash
python3 live_server.py
# then open http://127.0.0.1:8765/
```

The page defaults to the current release view; use the JQL box / quick views / dropdowns to
navigate. Edits write straight to Jira.

## Configuration

Config is read from real environment variables first, then from `.env`:

| Var | Required | Default | Meaning |
|-----|----------|---------|---------|
| `JIRA_URL` | yes | — | Base URL, e.g. `https://jira.yourcompany.com` |
| `JIRA_TOKEN` | yes | — | Personal Access Token (Bearer auth) |
| `JIRA_PROJECT` | no | `YOBO` | Project key used by version dropdowns |

## Project structure

```
jira management/
├── live_server.py        # the app — web UI + Jira backend
├── .env                  # your credentials (git-ignored, never committed)
├── .env.example          # template for others
├── requirements.txt
├── README.md
├── logs/                 # audit logs + local data (git-ignored)
└── scripts/              # optional CLI helpers
    ├── jira.sh           # quick Jira reads/updates from the terminal
    ├── gen_html.py       # one-off static HTML report generator
    ├── ut_to_pv.sh       # bulk: "Under Testing" → "Pending Verification" (2-hop)
    ├── rfd_to_pv.sh      # bulk: "Ready for Deploy" → "Pending Verification" (1-hop)
    ├── run_batches.sh    # loop ut_to_pv in batches
    └── run_batches_rfd.sh# loop rfd_to_pv in batches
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
