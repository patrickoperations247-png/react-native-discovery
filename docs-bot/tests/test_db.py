import psycopg
import pytest

from docsbot import db as dbmod


def test_api_key_finds_user_and_is_stored_hashed(db):
    key = dbmod.create_user(db, "ana", ["hr", "everyone"])
    user = dbmod.user_by_api_key(db, key)
    assert (user.username, sorted(user.groups)) == ("ana", ["everyone", "hr"])
    stored = db.execute("SELECT api_key_hash FROM users").fetchone()[0]
    assert key not in stored


def test_unknown_api_key_finds_nobody(db):
    dbmod.create_user(db, "ana", ["everyone"])
    assert dbmod.user_by_api_key(db, "not-a-real-key") is None


def test_usernames_are_unique(db):
    dbmod.create_user(db, "ana", ["everyone"])
    with pytest.raises(psycopg.errors.UniqueViolation):
        dbmod.create_user(db, "ana", ["hr"])


def _store(db, llm, path, text, groups):
    chunks = [text]
    return dbmod.replace_document(
        db, path, title=path, sha256="sha-" + text, allowed_groups=groups,
        chunks=chunks, embeddings=llm.embed(chunks),
    )


def test_search_only_returns_documents_the_groups_may_see(db, llm):
    _store(db, llm, "salaries.md", "salary bands for engineers", ["hr"])
    _store(db, llm, "holidays.md", "staff holiday allowance days", ["everyone"])
    q = llm.embed(["salary bands"])[0]

    hr_hits = dbmod.search_chunks(db, q, ["hr", "everyone"], k=5)
    sales_hits = dbmod.search_chunks(db, q, ["sales", "everyone"], k=5)

    assert {h.path for h in hr_hits} == {"salaries.md", "holidays.md"}
    assert {h.path for h in sales_hits} == {"holidays.md"}


def test_search_ranks_closest_chunk_first(db, llm):
    _store(db, llm, "a.md", "parking permits for the office car park", ["everyone"])
    _store(db, llm, "b.md", "laptop refresh every three years", ["everyone"])
    hits = dbmod.search_chunks(db, llm.embed(["laptop refresh"])[0], ["everyone"], k=2)
    assert [h.path for h in hits] == ["b.md", "a.md"]


def test_replacing_a_document_replaces_its_chunks(db, llm):
    doc_id = _store(db, llm, "a.md", "old text", ["everyone"])
    assert _store(db, llm, "a.md", "new text", ["everyone"]) == doc_id
    contents = [r[0] for r in db.execute("SELECT content FROM chunks")]
    assert contents == ["new text"]
    assert dbmod.find_document(db, "a.md").sha256 == "sha-new text"


def test_find_document_reports_groups(db, llm):
    _store(db, llm, "a.md", "x", ["hr"])
    doc = dbmod.find_document(db, "a.md")
    assert doc.allowed_groups == ["hr"]
    dbmod.set_document_groups(db, doc.id, ["hr", "finance"])
    assert dbmod.find_document(db, "a.md").allowed_groups == ["hr", "finance"]
    assert dbmod.find_document(db, "missing.md") is None


def test_questions_are_audited(db):
    dbmod.create_user(db, "ana", ["everyone"])
    user_id = db.execute("SELECT id FROM users").fetchone()[0]
    dbmod.log_question(db, user_id, "How many holidays?", [3, 4])
    row = db.execute("SELECT user_id, question, document_ids FROM audit_log").fetchone()
    assert row == (user_id, "How many holidays?", [3, 4])


def test_init_schema_refuses_a_different_embedding_size(db):
    dbmod.init_schema(db, 64)  # same size: fine to repeat
    with pytest.raises(ValueError, match=r"64.*1024"):
        dbmod.init_schema(db, 1024)


def test_connections_widen_vector_search_for_filtered_queries(db):
    assert db.execute("SHOW hnsw.ef_search").fetchone()[0] == "200"


def test_chunks_and_embeddings_must_line_up(db):
    with pytest.raises(ValueError, match="2 chunks but 1 embeddings"):
        dbmod.replace_document(
            db, "a.md", title="a", sha256="s", allowed_groups=["everyone"],
            chunks=["one", "two"], embeddings=[[0.0] * 64],
        )
    assert db.execute("SELECT count(*) FROM documents").fetchone()[0] == 0


def test_purge_audit_keeps_recent_entries(db):
    dbmod.create_user(db, "ana", ["everyone"])
    uid = db.execute("SELECT id FROM users").fetchone()[0]
    db.execute(
        "INSERT INTO audit_log (user_id, question, at) VALUES"
        " (%s, 'old', now() - interval '400 days'), (%s, 'new', now())",
        (uid, uid),
    )
    assert dbmod.purge_audit(db, older_than_days=365) == 1
    assert [r[0] for r in db.execute("SELECT question FROM audit_log")] == ["new"]
