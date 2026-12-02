import pytest
from fastapi.testclient import TestClient

from conftest import EMBED_DIM, TEST_DB_URL
from docsbot import db as dbmod
from docsbot.api import create_app
from docsbot.config import Settings
from docsbot.ingest import ingest_path
from docsbot.llm import LLMError


@pytest.fixture
def client_and_key(db, llm, tmp_path):
    (tmp_path / "leave.md").write_text("Staff get 25 holiday days per year.")
    ingest_path(db, llm, tmp_path, ["everyone"])
    key = dbmod.create_user(db, "sam", ["everyone"])
    settings = Settings(database_url=TEST_DB_URL, embed_dim=EMBED_DIM)
    return TestClient(create_app(settings, llm=llm)), key


def test_health_needs_no_login(client_and_key):
    client, _ = client_and_key
    assert client.get("/api/health").json() == {"status": "ok"}


def test_chat_page_is_served_without_external_assets(client_and_key):
    client, _ = client_and_key
    page = client.get("/")
    assert page.status_code == 200 and "<form" in page.text
    assert "http://" not in page.text and "https://" not in page.text


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}])
def test_ask_requires_a_valid_api_key(client_and_key, headers):
    client, _ = client_and_key
    r = client.post("/api/ask", json={"question": "Holidays?"}, headers=headers)
    assert r.status_code == 401


def test_ask_returns_answer_and_source_titles(client_and_key, llm):
    client, key = client_and_key
    r = client.post(
        "/api/ask",
        json={"question": "How many holiday days?"},
        headers={"Authorization": f"Bearer {key}"},
    )
    assert r.status_code == 200
    assert r.json() == {"answer": llm.reply, "sources": [{"number": 1, "title": "leave"}]}


def test_blank_question_is_rejected(client_and_key):
    client, key = client_and_key
    r = client.post(
        "/api/ask", json={"question": "  "}, headers={"Authorization": f"Bearer {key}"}
    )
    assert r.status_code == 422


def test_model_outage_returns_503(client_and_key, llm):
    client, key = client_and_key

    def down(messages):
        raise LLMError("Model server unreachable")

    llm.chat = down
    r = client.post(
        "/api/ask",
        json={"question": "How many holiday days?"},
        headers={"Authorization": f"Bearer {key}"},
    )
    assert r.status_code == 503
