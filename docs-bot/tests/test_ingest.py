import pytest

from docsbot.ingest import ingest_path


@pytest.fixture
def docs(tmp_path):
    (tmp_path / "leave.md").write_text("Staff get 25 holiday days per year.")
    (tmp_path / "expenses.txt").write_text("Receipts are needed above 50 euros.")
    return tmp_path


def test_first_run_adds_every_document(db, llm, docs):
    report = ingest_path(db, llm, docs, ["everyone"])
    assert (report.added, report.updated, report.unchanged) == (2, 0, 0)
    assert db.execute("SELECT count(*) FROM chunks").fetchone()[0] == 2


def test_rerun_skips_unchanged_documents_without_embedding(db, llm, docs):
    ingest_path(db, llm, docs, ["everyone"])
    calls = llm.embed_calls
    report = ingest_path(db, llm, docs, ["everyone"])
    assert (report.added, report.updated, report.unchanged) == (0, 0, 2)
    assert llm.embed_calls == calls


def test_edited_document_is_reindexed(db, llm, docs):
    ingest_path(db, llm, docs, ["everyone"])
    (docs / "leave.md").write_text("Staff get 30 holiday days per year.")
    report = ingest_path(db, llm, docs, ["everyone"])
    assert (report.added, report.updated, report.unchanged) == (0, 1, 1)
    contents = [r[0] for r in db.execute("SELECT content FROM chunks")]
    assert "Staff get 30 holiday days per year." in contents


def test_changed_groups_update_access_without_reembedding(db, llm, docs):
    ingest_path(db, llm, docs, ["everyone"])
    calls = llm.embed_calls
    report = ingest_path(db, llm, docs / "leave.md", ["hr"])
    assert report.updated == 1
    assert llm.embed_calls == calls
    groups = db.execute(
        "SELECT allowed_groups FROM documents WHERE title = 'leave'"
    ).fetchone()[0]
    assert groups == ["hr"]


def test_groups_are_required(db, llm, docs):
    with pytest.raises(ValueError, match="group"):
        ingest_path(db, llm, docs, [])


def test_file_without_text_is_reported_and_others_still_load(db, llm, docs):
    (docs / "scan.txt").write_text("   ")
    report = ingest_path(db, llm, docs, ["everyone"])
    assert report.added == 2
    assert [(p.name, why) for p, why in report.failed] == [("scan.txt", "no extractable text")]


def test_prune_forgets_documents_deleted_from_disk(db, llm, docs):
    ingest_path(db, llm, docs, ["everyone"])
    (docs / "expenses.txt").unlink()
    report = ingest_path(db, llm, docs, ["everyone"], prune=True)
    assert report.removed == 1
    titles = [r[0] for r in db.execute("SELECT title FROM documents")]
    assert titles == ["leave"]


def test_prune_leaves_other_folders_alone(db, llm, tmp_path):
    (tmp_path / "hr").mkdir()
    (tmp_path / "hr2").mkdir()  # shares a name prefix with hr
    (tmp_path / "hr" / "a.md").write_text("alpha policy")
    (tmp_path / "hr2" / "b.md").write_text("beta policy")
    ingest_path(db, llm, tmp_path / "hr", ["hr"])
    ingest_path(db, llm, tmp_path / "hr2", ["hr"])
    (tmp_path / "hr" / "a.md").unlink()
    assert ingest_path(db, llm, tmp_path / "hr", ["hr"], prune=True).removed == 1
    assert [r[0] for r in db.execute("SELECT title FROM documents")] == ["b"]


def test_missing_folder_is_an_error_not_an_empty_index(db, llm, tmp_path):
    with pytest.raises(FileNotFoundError):
        ingest_path(db, llm, tmp_path / "offline-share", ["everyone"], prune=True)
