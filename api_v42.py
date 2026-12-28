"""Versioned V4.2 FastAPI interface with SQLite-backed local sessions."""
from pathlib import Path
from threading import RLock
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from agent42.integrated import IntegratedSession
from agent42.persistence import SessionRepository


class TurnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=4000)


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=2000)


class SessionStore:
    def __init__(self, database=None):
        if database is None:
            database = Path(__file__).parent / "runtime" / "sessions.sqlite"
        self.repository = SessionRepository(database)
        self._sessions = {}
        self._locks = {}
        self._index_lock = RLock()

    def create(self):
        session_id = uuid4().hex
        session = IntegratedSession()
        session.state.session_id = session_id
        with self._index_lock:
            self.repository.create(session_id, session.snapshot())
            self._sessions[session_id] = session
            self._locks[session_id] = RLock()
        return session_id

    def lookup(self, session_id):
        with self._index_lock:
            session = self._sessions.get(session_id)
            lock = self._locks.get(session_id)
            if session is None and self.repository.exists(session_id):
                session = IntegratedSession()
                session.state.session_id = session_id
                for text in self.repository.turns(session_id):
                    session.turn(text)
                lock = RLock()
                self._sessions[session_id] = session
                self._locks[session_id] = lock
        if session is None or lock is None:
            raise HTTPException(status_code=404, detail="unknown or expired V4.2 session")
        return session, lock

    def persist(self, session_id, session, text=None, result=None):
        self.repository.save(session_id, session.snapshot(),
                             [*session.observation_ledger, *session.state.ledger],
                             [*session.reference_ledger, *session.references],
                             text=text, result=result)


app = FastAPI(title="工单 Agent V4.2 教学演示", version="4.2.0",
              description="合成工单和只读教学资料的本地演示，不用于真实维修决策")
app.state.sessions = SessionStore()


@app.get("/v42/", include_in_schema=False)
def page():
    path = Path(__file__).parent / "agent42" / "ui.html"
    return FileResponse(path, media_type="text/html; charset=utf-8")


@app.post("/v42/sessions")
def create_session():
    session_id = app.state.sessions.create()
    return {"session_id": session_id, "version": "4.2", "status": "READY"}


@app.get("/v42/sessions/{session_id}")
def get_session(session_id: str):
    session, lock = app.state.sessions.lookup(session_id)
    with lock:
        return session.snapshot()


@app.post("/v42/sessions/{session_id}/turn")
def turn(session_id: str, payload: TurnRequest):
    session, lock = app.state.sessions.lookup(session_id)
    with lock:
        try:
            result = session.turn(payload.text)
            app.state.sessions.persist(session_id, session, text=payload.text, result=result)
            return result
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/v42/sessions/{session_id}/ask")
def ask(session_id: str, payload: AskRequest):
    session, lock = app.state.sessions.lookup(session_id)
    with lock:
        try:
            result = session.ask(payload.question)
            app.state.sessions.persist(session_id, session, result=result)
            return result
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
