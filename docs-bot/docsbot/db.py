"""PostgreSQL + pgvector storage: users, documents, chunks, audit log."""

import hashlib
import secrets
from dataclasses import dataclass

import psycopg

SCHEMA = """
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS users (
    id serial PRIMARY KEY,
    username text UNIQUE NOT NULL,
    api_key_hash text UNIQUE NOT NULL,
    groups text[] NOT NULL DEFAULT '{{}}',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS documents (
    id serial PRIMARY KEY,
    path text UNIQUE NOT NULL,
    title text NOT NULL,
    sha256 text NOT NULL,
    allowed_groups text[] NOT NULL CHECK (cardinality(allowed_groups) > 0),
    ingested_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS documents_groups_idx ON documents USING gin (allowed_groups);
CREATE TABLE IF NOT EXISTS chunks (
    id bigserial PRIMARY KEY,
    document_id int NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    ordinal int NOT NULL,
    content text NOT NULL,
    embedding vector({dim}) NOT NULL
);
CREATE INDEX IF NOT EXISTS chunks_embedding_idx
    ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE TABLE IF NOT EXISTS audit_log (
    id bigserial PRIMARY KEY,
    at timestamptz NOT NULL DEFAULT now(),
    user_id int REFERENCES users(id) ON DELETE SET NULL,
    question text NOT NULL,
    document_ids int[] NOT NULL DEFAULT '{{}}'
);
"""


@dataclass(frozen=True)
class User:
    id: int
    username: str
    groups: list[str]


@dataclass(frozen=True)
class DocInfo:
    id: int
    sha256: str
    allowed_groups: list[str]


@dataclass(frozen=True)
class Hit:
    document_id: int
    path: str
    title: str
    ordinal: int
    content: str
    distance: float


def _vec(values: list[float]) -> str:
    return "[" + ",".join(repr(float(v)) for v in values) + "]"


def _hash_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode()).hexdigest()


def connect(database_url: str) -> psycopg.Connection:
    conn = psycopg.connect(database_url, autocommit=True)
    # Access-group filtering happens after the vector index scan, so scan wider
    # and (pgvector >= 0.8) keep scanning until enough permitted rows are found.
    conn.execute("SET hnsw.ef_search = 200")
    try:
        conn.execute("SET hnsw.iterative_scan = 'relaxed_order'")
    except psycopg.Error:
        pass  # older pgvector: ef_search alone
    return conn


def init_schema(conn: psycopg.Connection, embed_dim: int) -> None:
    existing = conn.execute(
        "SELECT atttypmod FROM pg_attribute"
        " WHERE attrelid = to_regclass('chunks') AND attname = 'embedding'"
    ).fetchone()
    if existing and existing[0] != int(embed_dim):
        raise ValueError(
            f"The database stores {existing[0]}-dimension embeddings but "
            f"DOCSBOT_EMBED_DIM is {embed_dim}. Switching embedding models means "
            "re-indexing: drop the chunks and documents tables, then run "
            "init-db and ingest again."
        )
    conn.execute(SCHEMA.format(dim=int(embed_dim)))


def create_user(conn: psycopg.Connection, username: str, groups: list[str]) -> str:
    """Create a user and return their API key (shown once, stored only as a hash)."""
    api_key = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO users (username, api_key_hash, groups) VALUES (%s, %s, %s)",
        (username, _hash_key(api_key), list(groups)),
    )
    return api_key


def user_by_api_key(conn: psycopg.Connection, api_key: str) -> User | None:
    row = conn.execute(
        "SELECT id, username, groups FROM users WHERE api_key_hash = %s",
        (_hash_key(api_key),),
    ).fetchone()
    return User(*row) if row else None


def user_by_username(conn: psycopg.Connection, username: str) -> User | None:
    row = conn.execute(
        "SELECT id, username, groups FROM users WHERE username = %s", (username,)
    ).fetchone()
    return User(*row) if row else None


def list_users(conn: psycopg.Connection) -> list[User]:
    rows = conn.execute("SELECT id, username, groups FROM users ORDER BY username").fetchall()
    return [User(*row) for row in rows]


def delete_user(conn: psycopg.Connection, username: str) -> bool:
    """Revoke access immediately; their audit entries are kept (user_id set NULL)."""
    return conn.execute("DELETE FROM users WHERE username = %s", (username,)).rowcount > 0


def delete_documents_under(conn: psycopg.Connection, folder_prefix: str, keep: set[str]) -> int:
    """Remove indexed documents inside folder_prefix whose path is not in keep."""
    rows = conn.execute(
        "SELECT id, path FROM documents WHERE left(path, length(%(p)s)) = %(p)s",
        {"p": folder_prefix},
    ).fetchall()
    gone = [doc_id for doc_id, path in rows if path not in keep]
    if gone:
        conn.execute("DELETE FROM documents WHERE id = ANY(%s)", (gone,))
    return len(gone)


def find_document(conn: psycopg.Connection, path: str) -> DocInfo | None:
    row = conn.execute(
        "SELECT id, sha256, allowed_groups FROM documents WHERE path = %s", (path,)
    ).fetchone()
    return DocInfo(*row) if row else None


def set_document_groups(conn: psycopg.Connection, doc_id: int, groups: list[str]) -> None:
    conn.execute(
        "UPDATE documents SET allowed_groups = %s WHERE id = %s", (list(groups), doc_id)
    )


def replace_document(
    conn: psycopg.Connection,
    path: str,
    *,
    title: str,
    sha256: str,
    allowed_groups: list[str],
    chunks: list[str],
    embeddings: list[list[float]],
) -> int:
    if len(chunks) != len(embeddings):
        raise ValueError(f"{len(chunks)} chunks but {len(embeddings)} embeddings")
    with conn.transaction():
        row = conn.execute(
            """
            INSERT INTO documents (path, title, sha256, allowed_groups)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (path) DO UPDATE SET title = EXCLUDED.title,
                sha256 = EXCLUDED.sha256, allowed_groups = EXCLUDED.allowed_groups,
                ingested_at = now()
            RETURNING id
            """,
            (path, title, sha256, list(allowed_groups)),
        ).fetchone()
        assert row is not None  # RETURNING always yields the row
        doc_id = row[0]
        conn.execute("DELETE FROM chunks WHERE document_id = %s", (doc_id,))
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO chunks (document_id, ordinal, content, embedding)"
                " VALUES (%s, %s, %s, %s::vector)",
                [
                    (doc_id, i, c, _vec(e))
                    for i, (c, e) in enumerate(zip(chunks, embeddings, strict=True))
                ],
            )
    return doc_id


def search_chunks(
    conn: psycopg.Connection, embedding: list[float], groups: list[str], k: int
) -> list[Hit]:
    """Nearest chunks among documents shared with at least one of `groups`."""
    vec = _vec(embedding)
    rows = conn.execute(
        """
        SELECT d.id, d.path, d.title, c.ordinal, c.content,
               c.embedding <=> %(vec)s::vector AS distance
        FROM chunks c JOIN documents d ON d.id = c.document_id
        WHERE d.allowed_groups && %(groups)s::text[]
        ORDER BY c.embedding <=> %(vec)s::vector
        LIMIT %(k)s
        """,
        {"vec": vec, "groups": list(groups), "k": k},
    ).fetchall()
    return [Hit(*row) for row in rows]


def log_question(
    conn: psycopg.Connection, user_id: int, question: str, document_ids: list[int]
) -> None:
    conn.execute(
        "INSERT INTO audit_log (user_id, question, document_ids) VALUES (%s, %s, %s)",
        (user_id, question, list(document_ids)),
    )


def purge_audit(conn: psycopg.Connection, *, older_than_days: int) -> int:
    """Delete audit entries older than the retention period; returns how many."""
    return conn.execute(
        "DELETE FROM audit_log WHERE at < now() - make_interval(days => %s)",
        (int(older_than_days),),
    ).rowcount
