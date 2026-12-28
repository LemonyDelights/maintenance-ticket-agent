"""Small SQLite persistence layer for local synthetic demo sessions."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3


@contextmanager
def _connection(path):
    db = sqlite3.connect(path)
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class SessionRepository:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with _connection(self.path) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS session (
                    session_id TEXT PRIMARY KEY,
                    state_revision INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    state_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS turn (
                    session_id TEXT NOT NULL,
                    turn_index INTEGER NOT NULL,
                    user_text TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    PRIMARY KEY (session_id, turn_index),
                    FOREIGN KEY (session_id) REFERENCES session(session_id)
                );
                CREATE TABLE IF NOT EXISTS evidence_ledger (
                    session_id TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    sequence INTEGER NOT NULL,
                    evidence_json TEXT NOT NULL,
                    PRIMARY KEY (session_id, revision, sequence)
                );
                CREATE TABLE IF NOT EXISTS reference (
                    session_id TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    sequence INTEGER NOT NULL,
                    reference_json TEXT NOT NULL,
                    PRIMARY KEY (session_id, revision, sequence)
                );
            """)

    def create(self, session_id, state):
        now = _now()
        with _connection(self.path) as db:
            db.execute("INSERT INTO session VALUES (?, 0, ?, ?, ?)",
                       (session_id, now, now, json.dumps(state, ensure_ascii=False)))

    def save(self, session_id, state, observations, references, text=None, result=None):
        now = _now()
        state_json = json.dumps(state, ensure_ascii=False)
        with _connection(self.path) as db:
            row = db.execute("SELECT state_revision FROM session WHERE session_id=?", (session_id,)).fetchone()
            if row is None:
                raise KeyError(session_id)
            revision = row[0] + 1
            db.execute("UPDATE session SET state_revision=?,updated_at=?,state_json=? WHERE session_id=?",
                       (revision, now, state_json, session_id))
            if text is not None:
                turn_index = int(state["state"]["turn_index"])
                db.execute("INSERT OR REPLACE INTO turn VALUES (?, ?, ?, ?)",
                           (session_id, turn_index, text,
                            json.dumps(result or {}, ensure_ascii=False)))
            db.execute("DELETE FROM evidence_ledger WHERE session_id=? AND revision=?",
                       (session_id, revision))
            db.executemany("INSERT INTO evidence_ledger VALUES (?, ?, ?, ?)", [
                (session_id, revision, sequence, json.dumps(item, ensure_ascii=False))
                for sequence, item in enumerate(observations, 1)])
            db.executemany("INSERT INTO reference VALUES (?, ?, ?, ?)", [
                (session_id, revision, sequence, json.dumps(item, ensure_ascii=False))
                for sequence, item in enumerate(references, 1)])

    def turns(self, session_id):
        with _connection(self.path) as db:
            rows = db.execute("SELECT user_text FROM turn WHERE session_id=? ORDER BY turn_index",
                              (session_id,)).fetchall()
        return [row[0] for row in rows]

    def exists(self, session_id):
        with _connection(self.path) as db:
            return db.execute("SELECT 1 FROM session WHERE session_id=?", (session_id,)).fetchone() is not None
