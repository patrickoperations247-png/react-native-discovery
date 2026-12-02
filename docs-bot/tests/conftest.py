import os
import pathlib
import sys

import psycopg
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent))

from helpers import FakeLLM

TEST_DB_URL = os.environ.get(
    "DOCSBOT_TEST_DATABASE_URL", "postgresql://docsbot:docsbot@localhost/docsbot_test"
)
EMBED_DIM = 64


@pytest.fixture
def db():
    """A clean schema in the test database (real PostgreSQL + pgvector)."""
    from docsbot import db as dbmod

    try:
        conn = dbmod.connect(TEST_DB_URL)
    except psycopg.OperationalError as exc:
        if os.environ.get("DOCSBOT_TEST_REQUIRE_DB"):
            pytest.fail(f"test database unavailable: {exc}")
        pytest.skip(f"test database unavailable: {exc}")
    conn.execute(
        "DROP TABLE IF EXISTS audit_log, chunks, documents, users CASCADE"
    )
    dbmod.init_schema(conn, EMBED_DIM)
    yield conn
    conn.close()


@pytest.fixture
def llm():
    return FakeLLM(dim=EMBED_DIM)
