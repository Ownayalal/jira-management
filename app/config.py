"""Configuration & paths. Reads real environment variables first, then a
project-local .env file (git-ignored). Nothing here touches the network."""
import os

# Project root = the directory that contains this `app/` package.
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8765"))
PROJECT = os.environ.get("JIRA_PROJECT", "YOBO")

# .env lives next to the project root; fall back to the legacy ~/.jira-claude/env.
CFG = os.path.join(BASE, ".env")
if not os.path.exists(CFG):
    CFG = os.path.expanduser("~/.jira-claude/env")

# Filesystem layout.
STATIC_ROOT = os.path.join(BASE, "static")
TEMPLATES_ROOT = os.path.join(BASE, "app", "templates")
LOGS_DIR = os.path.join(BASE, "logs")
DATA_DIR = os.path.join(BASE, "data")
os.makedirs(LOGS_DIR, exist_ok=True)
os.makedirs(DATA_DIR, exist_ok=True)
EDIT_LOG = os.path.join(LOGS_DIR, "page_edits_log.tsv")
DB_PATH = os.environ.get("DB_PATH", os.path.join(DATA_DIR, "app.db"))


def _parse_env_file():
    """Parse the .env file into a dict (empty if it's missing)."""
    env = {}
    if not os.path.exists(CFG):
        return env
    with open(CFG) as f:
        for line in f:
            line = line.strip()
            if line.startswith("export "):
                line = line[7:]
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


_ENV_FILE = _parse_env_file()


def env_val(name, default=""):
    """A single config value: real env var wins, then .env file, then default."""
    return os.environ.get(name) or _ENV_FILE.get(name) or default


def load_env():
    """Return (JIRA_URL, JIRA_TOKEN). Real env vars win; otherwise parse .env."""
    if os.environ.get("JIRA_URL") and os.environ.get("JIRA_TOKEN"):
        return os.environ["JIRA_URL"].rstrip("/"), os.environ["JIRA_TOKEN"]
    return _ENV_FILE["JIRA_URL"].rstrip("/"), _ENV_FILE["JIRA_TOKEN"]


JIRA_URL, TOKEN = load_env()

# ── Release-note generation ─────────────────────────────────────────────────
# By default this drives your LOCAL Claude Code CLI (your subscription login) — no
# API key, no extra per-token cost. Set CLAUDE_BIN in .env if `claude` isn't on PATH.
# ANTHROPIC_API_KEY stays optional (only used if you deliberately switch to the API).
ANTHROPIC_API_KEY = env_val("ANTHROPIC_API_KEY")
RELEASE_NOTE_MODEL = env_val("RELEASE_NOTE_MODEL", "")   # empty → let Claude Code pick the plan default
CLAUDE_BIN = env_val("CLAUDE_BIN")   # optional explicit path to the `claude` binary

# The default query the homepage opens with when no ?jql= is supplied.
DEFAULT_JQL = 'fixVersion = "Merchant Portal 1.24" AND status != Cancelled ORDER BY status, key'
