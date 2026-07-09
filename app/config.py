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


def load_env():
    """Return (JIRA_URL, JIRA_TOKEN). Real env vars win; otherwise parse .env."""
    if os.environ.get("JIRA_URL") and os.environ.get("JIRA_TOKEN"):
        return os.environ["JIRA_URL"].rstrip("/"), os.environ["JIRA_TOKEN"]
    env = {}
    with open(CFG) as f:
        for line in f:
            line = line.strip()
            if line.startswith("export "):
                line = line[7:]
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env["JIRA_URL"].rstrip("/"), env["JIRA_TOKEN"]


JIRA_URL, TOKEN = load_env()

# The default query the homepage opens with when no ?jql= is supplied.
DEFAULT_JQL = 'fixVersion = "Merchant Portal 1.24" AND status != Cancelled ORDER BY status, key'
