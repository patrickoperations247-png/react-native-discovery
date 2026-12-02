import pytest

from docsbot import db as dbmod
from docsbot.db import Hit
from docsbot.ingest import ingest_path
from docsbot.rag import NOT_FOUND, answer_question, build_messages


def test_prompt_numbers_sources_and_includes_the_question():
    hits = [
        Hit(1, "/d/leave.md", "leave", 0, "Staff get 25 days.", 0.1),
        Hit(2, "/d/pay.md", "pay", 0, "Paid monthly.", 0.2),
    ]
    system, user = build_messages("How many days off?", hits)
    assert system["role"] == "system" and "only" in system["content"].lower()
    assert "[1] leave\nStaff get 25 days." in user["content"]
    assert "[2] pay\nPaid monthly." in user["content"]
    assert user["content"].rstrip().endswith("Question: How many days off?")


@pytest.fixture
def setup(db, llm, tmp_path):
    (tmp_path / "public").mkdir()
    (tmp_path / "hr").mkdir()
    (tmp_path / "public" / "leave.md").write_text("Staff get 25 holiday days per year.")
    (tmp_path / "hr" / "salaries.md").write_text("Salary band E3 pays 90000 euros.")
    ingest_path(db, llm, tmp_path / "public", ["everyone"])
    ingest_path(db, llm, tmp_path / "hr", ["hr"])
    dbmod.create_user(db, "sam", ["everyone"])
    dbmod.create_user(db, "hana", ["everyone", "hr"])
    users = {u: dbmod.User(*db.execute(
        "SELECT id, username, groups FROM users WHERE username = %s", (u,)
    ).fetchone()) for u in ("sam", "hana")}
    return users


def test_answer_uses_permitted_documents_and_lists_sources(db, llm, setup):
    result = answer_question(db, llm, setup["sam"], "How many holiday days?", top_k=3)
    assert result.text == llm.reply
    assert [s.title for s in result.sources] == ["leave"]
    assert "25 holiday days" in llm.chat_calls[0][1]["content"]


def test_restricted_document_never_reaches_the_model(db, llm, setup):
    result = answer_question(db, llm, setup["sam"], "What does salary band E3 pay?")
    prompts = " ".join(m["content"] for call in llm.chat_calls for m in call)
    assert "90000" not in prompts
    assert all(s.title != "salaries" for s in result.sources)


def test_group_member_can_reach_restricted_document(db, llm, setup):
    result = answer_question(db, llm, setup["hana"], "What does salary band E3 pay?")
    assert "salaries" in [s.title for s in result.sources]


def test_no_accessible_documents_means_no_model_call(db, llm, setup):
    db.execute("DELETE FROM documents WHERE title = 'leave'")
    result = answer_question(db, llm, setup["sam"], "What does salary band E3 pay?")
    assert result.text == NOT_FOUND and result.sources == []
    assert llm.chat_calls == []


def test_every_question_is_audited(db, llm, setup):
    answer_question(db, llm, setup["sam"], "How many holiday days?")
    row = db.execute("SELECT user_id, question, document_ids FROM audit_log").fetchone()
    leave_id = db.execute("SELECT id FROM documents WHERE title = 'leave'").fetchone()[0]
    assert row == (setup["sam"].id, "How many holiday days?", [leave_id])
