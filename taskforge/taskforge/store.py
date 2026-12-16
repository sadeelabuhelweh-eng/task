"""SQLite-backed job storage.

Every state change happens inside a transaction, so several worker processes
can share one database file without running the same attempt twice.
"""
from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

STATUSES = ("pending", "running", "done", "dead")

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    task         TEXT    NOT NULL,
    payload      TEXT    NOT NULL,
    status       TEXT    NOT NULL DEFAULT 'pending',
    priority     INTEGER NOT NULL DEFAULT 0,
    attempts     INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    run_at       REAL    NOT NULL,
    locked_until REAL,
    result       TEXT,
    error        TEXT,
    created_at   REAL    NOT NULL,
    updated_at   REAL    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_ready ON jobs (status, priority DESC, run_at, id);
"""


@dataclass(frozen=True)
class Job:
    id: int
    task: str
    payload: dict
    status: str
    priority: int
    attempts: int
    max_attempts: int
    run_at: float
    locked_until: float | None
    result: Any
    error: str | None
    created_at: float
    updated_at: float

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Job:
        data = dict(row)
        data["payload"] = json.loads(data["payload"])
        if data["result"] is not None:
            data["result"] = json.loads(data["result"])
        return cls(**data)


class JobStore:
    def __init__(self, path: str = "taskforge.db", clock=time.time):
        self.path = path
        self.clock = clock  # injectable, so tests never need to sleep
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")  # take the write lock up front
            try:
                yield db
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")

    def enqueue(self, task: str, payload: dict | None = None, *, priority: int = 0,
                delay: float = 0, max_attempts: int = 3) -> int:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        now = self.clock()
        with self._transaction() as db:
            cursor = db.execute(
                "INSERT INTO jobs (task, payload, priority, max_attempts, run_at,"
                " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (task, json.dumps(payload or {}), priority, max_attempts,
                 now + delay, now, now),
            )
            return cursor.lastrowid

    def claim(self, lease: float = 30) -> Job | None:
        """Lock and return the next ready job, or None if there is none."""
        now = self.clock()
        with self._transaction() as db:
            self._recover_expired(db, now)
            row = db.execute(
                "SELECT id FROM jobs WHERE status = 'pending' AND run_at <= ?"
                " ORDER BY priority DESC, run_at, id LIMIT 1", (now,)
            ).fetchone()
            if row is None:
                return None
            db.execute(
                "UPDATE jobs SET status = 'running', attempts = attempts + 1,"
                " locked_until = ?, updated_at = ? WHERE id = ?",
                (now + lease, now, row["id"]),
            )
            return Job.from_row(
                db.execute("SELECT * FROM jobs WHERE id = ?", (row["id"],)).fetchone()
            )

    def _recover_expired(self, db: sqlite3.Connection, now: float) -> None:
        """Requeue jobs whose worker stopped renewing its lease."""
        db.execute(
            "UPDATE jobs SET status = CASE WHEN attempts >= max_attempts"
            " THEN 'dead' ELSE 'pending' END, error = 'worker lease expired',"
            " locked_until = NULL, updated_at = ?"
            " WHERE status = 'running' AND locked_until < ?", (now, now)
        )

    # The methods below only apply if the caller still owns this attempt.
    # A slow worker whose job was handed to someone else cannot overwrite it.
    def heartbeat(self, job: Job, lease: float = 30) -> bool:
        return self._update_owned(job, locked_until=self.clock() + lease)

    def complete(self, job: Job, result: Any = None) -> bool:
        return self._update_owned(job, status="done", result=json.dumps(result),
                                  error=None, locked_until=None)

    def fail(self, job: Job, error: str, *, base_delay: float = 2) -> bool:
        if job.attempts >= job.max_attempts:
            return self._update_owned(job, status="dead", error=error, locked_until=None)
        backoff = base_delay * 2 ** (job.attempts - 1)
        return self._update_owned(job, status="pending", error=error,
                                  run_at=self.clock() + backoff, locked_until=None)

    def _update_owned(self, job: Job, **fields: Any) -> bool:
        fields["updated_at"] = self.clock()
        columns = ", ".join(f"{name} = ?" for name in fields)  # names are internal
        with self._transaction() as db:
            cursor = db.execute(
                f"UPDATE jobs SET {columns}"
                " WHERE id = ? AND status = 'running' AND attempts = ?",
                (*fields.values(), job.id, job.attempts),
            )
            return cursor.rowcount == 1

    def retry(self, job_id: int) -> bool:
        """Give a dead job a fresh set of attempts."""
        now = self.clock()
        with self._transaction() as db:
            cursor = db.execute(
                "UPDATE jobs SET status = 'pending', attempts = 0, run_at = ?,"
                " error = NULL, updated_at = ? WHERE id = ? AND status = 'dead'",
                (now, now, job_id),
            )
            return cursor.rowcount == 1

    def get(self, job_id: int) -> Job | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return Job.from_row(row) if row else None

    def list(self, status: str | None = None, limit: int = 50) -> list[Job]:
        query, args = "SELECT * FROM jobs", []
        if status:
            query += " WHERE status = ?"
            args.append(status)
        query += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        with self._connect() as db:
            return [Job.from_row(row) for row in db.execute(query, args)]

    def stats(self) -> dict[str, int]:
        with self._connect() as db:
            rows = db.execute("SELECT status, COUNT(*) FROM jobs GROUP BY status")
            counts = dict(rows.fetchall())
        return {status: counts.get(status, 0) for status in STATUSES}
