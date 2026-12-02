"""Answer a question from the documents a user is allowed to see."""

from dataclasses import dataclass

import psycopg

from docsbot import db

NOT_FOUND = "I couldn't find anything about that in the documents you have access to."

SYSTEM_PROMPT = (
    "You answer staff questions using only the numbered sources provided. "
    "Cite the sources you use like [1] or [2]. If the sources do not contain "
    "the answer, say you could not find it in the documents. Never guess or "
    "use outside knowledge. Keep answers short and plain."
)


@dataclass(frozen=True)
class Source:
    number: int
    title: str
    document_id: int


@dataclass(frozen=True)
class Answer:
    text: str
    sources: list[Source]


def build_messages(question: str, hits: list[db.Hit]) -> list[dict]:
    blocks = "\n\n".join(
        f"[{i}] {hit.title}\n{hit.content}" for i, hit in enumerate(hits, 1)
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Sources:\n\n{blocks}\n\nQuestion: {question}"},
    ]


def answer_question(
    conn: psycopg.Connection, llm, user: db.User, question: str, top_k: int = 5
) -> Answer:
    embedding = llm.embed([question])[0]
    hits = db.search_chunks(conn, embedding, user.groups, top_k)
    db.log_question(conn, user.id, question, sorted({h.document_id for h in hits}))
    if not hits:
        return Answer(NOT_FOUND, [])
    text = llm.chat(build_messages(question, hits))
    sources = [Source(i, h.title, h.document_id) for i, h in enumerate(hits, 1)]
    return Answer(text, sources)
