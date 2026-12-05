"""Persistencia minima de corridas en SQLite (sin servicios externos)."""
import sqlite3
import threading
import time
import uuid
from contextlib import closing
from pathlib import Path

_LOCK = threading.Lock()


def _connect(root: Path) -> sqlite3.Connection:
    root.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(root / "runs.sqlite3"), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS runs ("
        "id TEXT PRIMARY KEY,"
        "created_at TEXT NOT NULL,"
        "updated_at TEXT NOT NULL,"
        "status TEXT NOT NULL,"
        "stage TEXT NOT NULL,"
        "progress INTEGER NOT NULL,"
        "method TEXT NOT NULL,"
        "error TEXT,"
        "result TEXT)"
    )
    return conn


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def create_run(root: Path, method: str) -> str:
    rid = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + uuid.uuid4().hex[:8]
    with _LOCK, closing(_connect(root)) as conn:
        conn.execute(
            "INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?)",
            (rid, _now(), _now(), "queued", "queued", 0, method, None, None),
        )
        conn.commit()
    return rid


def update_run(root: Path, rid: str, **fields) -> None:
    allowed = {"status", "stage", "progress", "error", "result"}
    sets, values = [], []
    for key, value in fields.items():
        if key not in allowed:
            raise KeyError(f"campo no permitido: {key}")
        sets.append(f"{key}=?")
        values.append(value)
    if not sets:
        return
    sets.append("updated_at=?")
    values.append(_now())
    values.append(rid)
    with _LOCK, closing(_connect(root)) as conn:
        conn.execute(f"UPDATE runs SET {', '.join(sets)} WHERE id=?", values)
        conn.commit()


def get_run(root: Path, rid: str):
    with closing(_connect(root)) as conn:
        row = conn.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone()
    return dict(row) if row else None


def list_runs(root: Path, limit: int = 50):
    with closing(_connect(root)) as conn:
        rows = conn.execute(
            "SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (int(limit),)
        ).fetchall()
    return [dict(row) for row in rows]
