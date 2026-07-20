"""SQLite scaffold — connection + a tiny forward-only migration runner.

Deliberately has NO application tables yet: it exists so the data layer is ready
the moment a feature needs to persist its own data (e.g. the "ready to share"
list). Behaviour of the current app does not depend on this module at all.

Design notes for later:
- `MIGRATIONS` is an ordered list of (id, SQL) pairs. `init_db()` applies any not
  yet recorded in the `_migrations` bookkeeping table, so adding a feature table
  is just appending a new pair — no manual DROP/ALTER dances.
- `get_conn()` returns a connection with Row factory and foreign keys on. It is
  intentionally simple (one connection per call); swapping SQLite for a hosted
  Postgres later means replacing this module's internals, not its callers.
"""
import sqlite3
from .config import DB_PATH

# Ordered migrations. Each is (unique_id, sql). Append-only — never edit past entries.
# The first migration just creates the bookkeeping table's companion; real feature
# tables get appended here when their feature lands.
MIGRATIONS = [
    ("0001_settings",
     "CREATE TABLE settings ("
     " key TEXT PRIMARY KEY,"
     " value TEXT NOT NULL,"
     " updated_at TEXT NOT NULL DEFAULT (datetime('now')));"),
    ("0002_release_notes",
     "CREATE TABLE release_notes ("
     " version TEXT PRIMARY KEY,"
     " markdown TEXT NOT NULL,"
     " ticket_count INTEGER,"
     " updated_at TEXT NOT NULL DEFAULT (datetime('now')));"),
]


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create the migrations ledger and apply any pending migrations. Idempotent."""
    conn = get_conn()
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS _migrations ("
            " id TEXT PRIMARY KEY,"
            " applied_at TEXT NOT NULL DEFAULT (datetime('now')))"
        )
        applied = {r["id"] for r in conn.execute("SELECT id FROM _migrations")}
        for mig_id, sql in MIGRATIONS:
            if mig_id in applied:
                continue
            conn.executescript(sql)
            conn.execute("INSERT INTO _migrations (id) VALUES (?)", (mig_id,))
        conn.commit()
    finally:
        conn.close()
    return DB_PATH


def get_setting(key, default=None):
    """Read a value from the settings key-value store (None/default if absent)."""
    conn = get_conn()
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default
    finally:
        conn.close()


def set_setting(key, value):
    """Upsert a value into the settings store."""
    conn = get_conn()
    try:
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, datetime('now'))"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = datetime('now')",
            (key, value))
        conn.commit()
    finally:
        conn.close()


def get_release_note(version):
    """A saved release note for a version, or None."""
    conn = get_conn()
    try:
        r = conn.execute("SELECT markdown, ticket_count, updated_at FROM release_notes WHERE version = ?",
                         (version,)).fetchone()
        return {"markdown": r["markdown"], "ticketCount": r["ticket_count"], "updatedAt": r["updated_at"]} if r else None
    finally:
        conn.close()


def save_release_note(version, markdown, ticket_count=None):
    """Upsert a release note; returns its updated_at timestamp."""
    conn = get_conn()
    try:
        conn.execute(
            "INSERT INTO release_notes (version, markdown, ticket_count, updated_at)"
            " VALUES (?, ?, ?, datetime('now'))"
            " ON CONFLICT(version) DO UPDATE SET markdown = excluded.markdown,"
            "   ticket_count = COALESCE(excluded.ticket_count, release_notes.ticket_count),"
            "   updated_at = datetime('now')",
            (version, markdown, ticket_count))
        conn.commit()
        r = conn.execute("SELECT updated_at FROM release_notes WHERE version = ?", (version,)).fetchone()
        return r["updated_at"] if r else None
    finally:
        conn.close()


def versions_with_notes():
    """Set of version names that have a saved release note."""
    conn = get_conn()
    try:
        return {r["version"] for r in conn.execute("SELECT version FROM release_notes")}
    finally:
        conn.close()
