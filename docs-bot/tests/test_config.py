import pytest

from docsbot.config import Settings


def test_defaults_point_at_local_ollama():
    s = Settings.from_env({"DOCSBOT_DATABASE_URL": "postgresql://x/y"})
    assert s.llm_base_url == "http://localhost:11434/v1"
    assert s.allow_remote_llm is False
    assert s.embed_dim == 768


def test_env_overrides_are_parsed():
    s = Settings.from_env(
        {
            "DOCSBOT_DATABASE_URL": "postgresql://x/y",
            "DOCSBOT_EMBED_DIM": "384",
            "DOCSBOT_TOP_K": "8",
            "DOCSBOT_ALLOW_REMOTE_LLM": "true",
            "DOCSBOT_CHAT_MODEL": "qwen2.5:14b",
        }
    )
    assert (s.embed_dim, s.top_k, s.allow_remote_llm, s.chat_model) == (
        384,
        8,
        True,
        "qwen2.5:14b",
    )


def test_database_url_is_required():
    with pytest.raises(ValueError, match="DOCSBOT_DATABASE_URL"):
        Settings.from_env({})


def test_llama_cpp_style_settings():
    s = Settings.from_env({
        "DOCSBOT_DATABASE_URL": "postgresql://x/y",
        "DOCSBOT_LLM_BASE_URL": "http://localhost:8080/v1",
        "DOCSBOT_EMBED_BASE_URL": "http://localhost:8081/v1",
        "DOCSBOT_LLM_API_KEY": "k",
        "DOCSBOT_LLM_TIMEOUT": "600",
    })
    assert (s.embed_base_url, s.llm_api_key, s.llm_timeout) == (
        "http://localhost:8081/v1", "k", 600.0
    )


def test_embedding_server_defaults_to_chat_server():
    s = Settings.from_env({"DOCSBOT_DATABASE_URL": "postgresql://x/y"})
    assert s.embed_base_url == s.llm_base_url and s.llm_api_key is None


def test_env_file_is_parsed(tmp_path):
    from docsbot.config import load_env_file

    f = tmp_path / "docsbot.env"
    f.write_text(
        "# comment\n\nDOCSBOT_TOP_K=7\nDOCSBOT_CHAT_MODEL = \"qwen3:14b\"\n"
        "DOCSBOT_LLM_API_KEY='a=b'\n"
    )
    assert load_env_file(f) == {
        "DOCSBOT_TOP_K": "7",
        "DOCSBOT_CHAT_MODEL": "qwen3:14b",
        "DOCSBOT_LLM_API_KEY": "a=b",
    }


def test_missing_env_file_is_empty(tmp_path):
    from docsbot.config import load_env_file

    assert load_env_file(tmp_path / "nope.env") == {}


def test_real_environment_wins_over_env_file(tmp_path):
    from docsbot.config import resolve_env

    f = tmp_path / "docsbot.env"
    f.write_text("DOCSBOT_TOP_K=7\nDOCSBOT_DATABASE_URL=postgresql://file/db\n")
    env = resolve_env({"DOCSBOT_ENV_FILE": str(f), "DOCSBOT_TOP_K": "9"})
    assert env["DOCSBOT_TOP_K"] == "9"
    assert env["DOCSBOT_DATABASE_URL"] == "postgresql://file/db"
