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
