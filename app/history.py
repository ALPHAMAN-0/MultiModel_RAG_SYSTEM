"""Chat history in SQLite, so follow-up questions ("and lasso?") have context."""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path


class ChatHistory:
    def __init__(self, path: Path | str):
        self.path = str(path)
        with closing(self._connect()) as db, db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS turns (
                       id INTEGER PRIMARY KEY AUTOINCREMENT,
                       session_id TEXT NOT NULL,
                       question TEXT NOT NULL,
                       answer TEXT NOT NULL,
                       sources TEXT NOT NULL DEFAULT '[]',
                       created_at REAL NOT NULL)"""
            )
            db.execute("CREATE INDEX IF NOT EXISTS turns_session ON turns(session_id, id)")

    def _connect(self) -> sqlite3.Connection:
        # one short-lived connection per call: safe with FastAPI's thread pool
        return sqlite3.connect(self.path, timeout=10)

    def add(self, session_id: str, question: str, answer: str, sources: list[dict] | None = None) -> None:
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO turns (session_id, question, answer, sources, created_at) VALUES (?, ?, ?, ?, ?)",
                (session_id, question, answer, json.dumps(sources or []), time.time()),
            )

    def recent(self, session_id: str, n: int = 3) -> list[tuple[str, str]]:
        """The last n (question, answer) pairs, oldest first."""
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT question, answer FROM turns WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                (session_id, n),
            ).fetchall()
        return [(q, a) for q, a in reversed(rows)]

    def get(self, session_id: str) -> list[dict]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT question, answer, sources, created_at FROM turns WHERE session_id = ? ORDER BY id",
                (session_id,),
            ).fetchall()
        return [
            {"question": q, "answer": a, "sources": json.loads(s), "created_at": t} for q, a, s, t in rows
        ]

    def clear(self, session_id: str) -> int:
        with closing(self._connect()) as db, db:
            return db.execute("DELETE FROM turns WHERE session_id = ?", (session_id,)).rowcount
