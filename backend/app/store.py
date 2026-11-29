"""Saved petitions, in a local SQLite database (Python's built-in sqlite3: no server, no extra dependency).

One row per petition. The case itself (setup, fields, story, document wording, ...) is stored as JSON exactly as
the browser sends it, so nothing the writer entered is lost; a few columns are copied out of it for the history
list. The database holds personal details: it stays on this machine (or in the Docker volume) and is never sent
anywhere. PETITION_DB sets its path; PETITION_DB="" switches saving off.
"""
import json
import sqlite3
from contextlib import contextmanager
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from . import config

STATUSES = ("draft", "confirmed", "approved")
_lock = threading.Lock()
_ready: set[str] = set()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS petitions (
    id           TEXT PRIMARY KEY,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    status       TEXT NOT NULL,
    doc_type     TEXT,
    language     TEXT,
    doc_language TEXT,
    title        TEXT NOT NULL DEFAULT '',
    data         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS petitions_updated ON petitions (updated_at DESC);
"""


class StoreDisabled(Exception):
    pass


def enabled() -> bool:
    return bool(config.PETITION_DB)


def _connect() -> sqlite3.Connection:
    path = config.PETITION_DB
    if not path:
        raise StoreDisabled("saving petitions is switched off (PETITION_DB is empty)")
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    if path not in _ready:
        with _lock:
            con.executescript(_SCHEMA)
            _ready.add(path)
    return con


@contextmanager
def _db():
    """A connection for one operation: committed on success, rolled back on error, always closed."""
    con = _connect()
    try:
        with con:
            yield con
    finally:
        con.close()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _title(data: dict) -> str:
    """Who the petition is for: the full name, as entered (the history list shows it)."""
    f = (data.get("fields") or {}).get("full_name") or {}
    v = f.get("value") if isinstance(f, dict) else None
    return (v or "").strip()[:200]


def _summary(row: sqlite3.Row) -> dict:
    return {k: row[k] for k in ("id", "created_at", "updated_at", "status", "doc_type", "language",
                                "doc_language", "title")}


def save(data: dict, status: str, petition_id: Optional[str] = None) -> dict:
    """Create (no id) or update a petition. Returns its summary. An unknown id is created with that id."""
    if status not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}")
    cur = data.get("cur") or {}
    cols = dict(status=status, doc_type=cur.get("docType"), language=cur.get("lang"),
                doc_language=cur.get("docLang"), title=_title(data),
                data=json.dumps(data, ensure_ascii=False))
    now = _now()
    with _db() as con:
        if petition_id and con.execute("SELECT 1 FROM petitions WHERE id = ?", (petition_id,)).fetchone():
            con.execute("UPDATE petitions SET updated_at = :now, status = :status, doc_type = :doc_type, "
                        "language = :language, doc_language = :doc_language, title = :title, data = :data "
                        "WHERE id = :id", {**cols, "now": now, "id": petition_id})
        else:
            petition_id = petition_id or uuid.uuid4().hex
            con.execute("INSERT INTO petitions (id, created_at, updated_at, status, doc_type, language, "
                        "doc_language, title, data) VALUES (:id, :now, :now, :status, :doc_type, :language, "
                        ":doc_language, :title, :data)", {**cols, "now": now, "id": petition_id})
        row = con.execute("SELECT * FROM petitions WHERE id = ?", (petition_id,)).fetchone()
    return _summary(row)


def get(petition_id: str) -> Optional[dict]:
    with _db() as con:
        row = con.execute("SELECT * FROM petitions WHERE id = ?", (petition_id,)).fetchone()
    if not row:
        return None
    return {**_summary(row), "data": json.loads(row["data"])}


def list_all(limit: int = 200) -> list[dict]:
    with _db() as con:
        rows = con.execute("SELECT * FROM petitions ORDER BY updated_at DESC, created_at DESC LIMIT ?",
                           (limit,)).fetchall()
    return [_summary(r) for r in rows]


def delete(petition_id: str) -> bool:
    with _db() as con:
        return con.execute("DELETE FROM petitions WHERE id = ?", (petition_id,)).rowcount > 0
