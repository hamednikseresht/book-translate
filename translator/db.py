"""SQLite state store, one database per book. Every stage reads and writes here, so
the whole pipeline is resumable: anything marked done is never redone."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS segments (
    id INTEGER PRIMARY KEY,
    ord INTEGER NOT NULL,
    kind TEXT NOT NULL,          -- h1 h2 h3 p quote li footnote
    page INTEGER,
    chapter INTEGER,
    src TEXT NOT NULL,
    draft TEXT,                  -- first translation
    final TEXT,                  -- reviewed translation
    manual TEXT,                 -- user edit, wins over final
    keep_latin INTEGER DEFAULT 0 -- bibliography/index: not translated
);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY,
    stage TEXT NOT NULL,         -- glossary translate review
    seg_ids TEXT NOT NULL,       -- JSON list
    status TEXT NOT NULL DEFAULT 'pending',  -- pending submitted done failed
    attempts INTEGER DEFAULT 0,
    error TEXT,
    batch_id TEXT,
    updated REAL
);
CREATE INDEX IF NOT EXISTS ix_tasks ON tasks(stage, status);
CREATE TABLE IF NOT EXISTS batches (
    batch_id TEXT PRIMARY KEY,
    stage TEXT, provider TEXT, model TEXT,
    status TEXT,                 -- submitted collected failed
    created REAL
);
CREATE TABLE IF NOT EXISTS qa (
    seg_id INTEGER PRIMARY KEY,
    accuracy INTEGER, completeness INTEGER, terminology INTEGER, fluency INTEGER,
    overall INTEGER,
    issues TEXT,                 -- JSON list of strings
    fixed TEXT,                  -- judge's corrected Persian (only when flagged)
    back_translation TEXT,       -- literal English of the Persian (only when flagged)
    judged_text TEXT,            -- the Persian text that was judged
    model TEXT, ts REAL
);
CREATE TABLE IF NOT EXISTS term_check (
    seg_id INTEGER PRIMARY KEY,
    issues TEXT                  -- JSON list: glossary terms whose Persian rendering is missing
);
CREATE TABLE IF NOT EXISTS glossary (
    term TEXT PRIMARY KEY COLLATE NOCASE,
    fa TEXT, note TEXT,
    approved INTEGER DEFAULT 0
);
"""


class DB:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # -- generic -------------------------------------------------------------
    def q(self, sql: str, args=()) -> list[sqlite3.Row]:
        with self._lock:
            return self.conn.execute(sql, args).fetchall()

    def x(self, sql: str, args=()) -> None:
        with self._lock:
            self.conn.execute(sql, args)
            self.conn.commit()

    def xmany(self, sql: str, rows) -> None:
        with self._lock:
            self.conn.executemany(sql, rows)
            self.conn.commit()

    def integrity_ok(self) -> bool:
        return self.q("PRAGMA integrity_check")[0][0] == "ok"

    # -- meta ----------------------------------------------------------------
    def get(self, key: str, default=None):
        r = self.q("SELECT value FROM meta WHERE key=?", (key,))
        return json.loads(r[0][0]) if r else default

    def set(self, key: str, value) -> None:
        self.x("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, json.dumps(value, ensure_ascii=False)))

    # -- segments ------------------------------------------------------------
    def segments(self, ids=None) -> list[sqlite3.Row]:
        if ids is None:
            return self.q("SELECT * FROM segments ORDER BY ord")
        marks = ",".join("?" * len(ids))
        return self.q(f"SELECT * FROM segments WHERE id IN ({marks}) ORDER BY ord", list(ids))

    def set_seg(self, seg_id: int, field: str, value: str) -> None:
        assert field in ("draft", "final", "manual")
        self.x(f"UPDATE segments SET {field}=? WHERE id=?", (value, seg_id))

    # -- tasks ---------------------------------------------------------------
    def add_tasks(self, stage: str, groups: list[list[int]]) -> None:
        self.xmany("INSERT INTO tasks(stage, seg_ids, updated) VALUES (?,?,?)",
                   [(stage, json.dumps(g), time.time()) for g in groups])

    def tasks(self, stage: str, status: str | tuple | None = None) -> list[sqlite3.Row]:
        if status is None:
            return self.q("SELECT * FROM tasks WHERE stage=? ORDER BY id", (stage,))
        st = (status,) if isinstance(status, str) else status
        marks = ",".join("?" * len(st))
        return self.q(f"SELECT * FROM tasks WHERE stage=? AND status IN ({marks}) ORDER BY id", (stage, *st))

    def task_update(self, task_id: int, **kw) -> None:
        kw["updated"] = time.time()
        cols = ", ".join(f"{k}=?" for k in kw)
        self.x(f"UPDATE tasks SET {cols} WHERE id=?", (*kw.values(), task_id))

    def stage_counts(self, stage: str) -> dict:
        rows = self.q("SELECT status, COUNT(*) FROM tasks WHERE stage=? GROUP BY status", (stage,))
        c = {"pending": 0, "submitted": 0, "done": 0, "failed": 0}
        c.update({r[0]: r[1] for r in rows})
        c["total"] = sum(c.values())
        return c

    # -- glossary ------------------------------------------------------------
    def glossary(self) -> list[sqlite3.Row]:
        return self.q("SELECT * FROM glossary ORDER BY term COLLATE NOCASE")

    def glossary_upsert(self, term: str, fa: str, note: str = "", approved: int | None = None) -> None:
        with self._lock:
            cur = self.conn.execute("SELECT approved FROM glossary WHERE term=?", (term,)).fetchone()
            if cur and cur[0] and approved is None:
                return  # never overwrite an approved entry with a model suggestion
            self.conn.execute("INSERT OR REPLACE INTO glossary VALUES (?,?,?,?)",
                              (term, fa, note, approved if approved is not None else (cur[0] if cur else 0)))
            self.conn.commit()
