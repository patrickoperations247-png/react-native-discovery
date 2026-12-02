import pytest

from conftest import EMBED_DIM, TEST_DB_URL
from docsbot.cli import main

ENV = {"DOCSBOT_DATABASE_URL": TEST_DB_URL, "DOCSBOT_EMBED_DIM": str(EMBED_DIM)}


@pytest.fixture
def run(db, llm, capsys):
    def _run(*argv):
        code = main(list(argv), env=ENV, llm_factory=lambda settings: llm)
        return code, capsys.readouterr().out

    return _run


def test_init_db_is_safe_to_repeat(run):
    assert run("init-db")[0] == 0
    assert run("init-db")[0] == 0


def test_add_user_prints_key_once(run, db):
    code, out = run("add-user", "ana", "--groups", "hr, everyone")
    assert code == 0 and "API key" in out
    groups = db.execute("SELECT groups FROM users WHERE username='ana'").fetchone()[0]
    assert sorted(groups) == ["everyone", "hr"]


def test_ingest_requires_groups(run, tmp_path):
    with pytest.raises(SystemExit):
        run("ingest", str(tmp_path))


def test_ingest_then_ask_as_user(run, tmp_path, llm):
    (tmp_path / "leave.md").write_text("Staff get 25 holiday days per year.")
    code, out = run("ingest", str(tmp_path), "--groups", "everyone")
    assert code == 0 and "1 added" in out
    run("add-user", "ana")
    code, out = run("ask", "--as", "ana", "How many holiday days?")
    assert code == 0
    assert llm.reply in out and "[1] leave" in out


def test_ask_as_unknown_user_fails(run):
    code, out = run("ask", "--as", "ghost", "Anything?")
    assert code == 1 and "ghost" in out


def test_remove_user_revokes_access(run, db):
    run("add-user", "ana")
    code, out = run("remove-user", "ana")
    assert code == 0 and "Removed" in out
    assert db.execute("SELECT count(*) FROM users").fetchone()[0] == 0
    assert run("remove-user", "ana")[0] == 1


def test_list_users_shows_groups_but_never_keys(run):
    run("add-user", "ana", "--groups", "hr")
    code, out = run("list-users")
    assert code == 0 and "ana" in out and "hr" in out and "hash" not in out.lower()


def test_ingest_prune_flag_reports_removals(run, tmp_path):
    (tmp_path / "a.md").write_text("alpha")
    run("ingest", str(tmp_path), "--groups", "everyone")
    (tmp_path / "a.md").unlink()
    code, out = run("ingest", str(tmp_path), "--groups", "everyone", "--prune")
    assert code == 0 and "1 removed" in out


def test_purge_audit_command(run, db):
    db.execute("INSERT INTO audit_log (question, at) VALUES ('old', now() - interval '3 years')")
    code, out = run("purge-audit", "--older-than-days", "730")
    assert code == 0 and "1 audit entries removed" in out
