"""HTTP API and chat page."""

from importlib.resources import files
from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, StringConstraints

from docsbot import db
from docsbot.config import Settings
from docsbot.llm import LLMError, LocalLLM
from docsbot.rag import answer_question


class AskRequest(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]


def create_app(settings: Settings, llm=None) -> FastAPI:
    llm = llm or LocalLLM.from_settings(settings)
    app = FastAPI(title="docsbot", docs_url=None, redoc_url=None, openapi_url=None)
    page = files("docsbot").joinpath("static/index.html").read_text(encoding="utf-8")

    def get_conn():
        conn = db.connect(settings.database_url)
        try:
            yield conn
        finally:
            conn.close()

    Conn = Annotated[psycopg.Connection, Depends(get_conn)]

    def current_user(conn: Conn, authorization: Annotated[str | None, Header()] = None):
        scheme, _, key = (authorization or "").partition(" ")
        user = db.user_by_api_key(conn, key.strip()) if scheme.lower() == "bearer" else None
        if user is None:
            raise HTTPException(401, "Missing or invalid API key")
        return user

    @app.get("/", response_class=HTMLResponse)
    def chat_page():
        return page

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.post("/api/ask")
    def ask(body: AskRequest, user: Annotated[db.User, Depends(current_user)], conn: Conn):
        try:
            result = answer_question(conn, llm, user, body.question, settings.top_k)
        except LLMError as exc:
            raise HTTPException(503, "The language model is unavailable right now") from exc
        return {
            "answer": result.text,
            "sources": [{"number": s.number, "title": s.title} for s in result.sources],
        }

    return app
