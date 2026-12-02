"""Drive the real PowerShell scripts end to end (skipped if pwsh is missing)."""

import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import TEST_DB_URL

PWSH = shutil.which("pwsh")
ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(PWSH is None, reason="PowerShell (pwsh) not installed")


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _ps(script, *args, env):
    return subprocess.run(
        [PWSH, "-NoProfile", "-NonInteractive", "-File", str(ROOT / "scripts" / script),
         *map(str, args)],
        capture_output=True, text=True, env=env, timeout=180,
    )


def test_scripts_start_models_index_and_answer(db, tmp_path):
    fake = tmp_path / "llama-server"
    fake.write_text(
        f"#!/bin/sh\nexec {sys.executable} {ROOT / 'tests' / 'fake_llama_server.py'} \"$@\"\n"
    )
    fake.chmod(0o755)
    chat_model, embed_model = tmp_path / "chat.Q6_K_L.gguf", tmp_path / "embed.gguf"
    chat_model.write_bytes(b"gguf")
    embed_model.write_bytes(b"gguf")
    env_file = tmp_path / "docsbot.env"
    env_file.write_text(f"DOCSBOT_DATABASE_URL={TEST_DB_URL}\n")
    env = {**os.environ, "DOCSBOT_ENV_FILE": str(env_file),
           "PYTHONPATH": str(ROOT / "tests")}
    logs = tmp_path / "logs"
    chat_port, embed_port = _free_port(), _free_port()

    started = _ps(
        "start-llm.ps1", "-ChatModel", chat_model, "-EmbedModel", embed_model,
        "-LlamaServer", fake, "-ChatPort", chat_port, "-EmbedPort", embed_port,
        "-ApiKey", "k123", "-LogDir", logs, "-UpdateEnvFile", env=env,
    )
    try:
        assert started.returncode == 0, started.stdout + started.stderr
        settings = env_file.read_text()
        assert f"DOCSBOT_LLM_BASE_URL=http://127.0.0.1:{chat_port}/v1" in settings
        assert f"DOCSBOT_EMBED_BASE_URL=http://127.0.0.1:{embed_port}/v1" in settings
        assert "DOCSBOT_EMBED_DIM=64" in settings
        assert "DOCSBOT_LLM_API_KEY=k123" in settings
        assert "DOCSBOT_CHAT_MODEL=chat.Q6_K_L" in settings

        docs = tmp_path / "docs"
        docs.mkdir()
        (docs / "leave.md").write_text("Staff get 25 holiday days per year.")
        assert _ps("docsbot.ps1", "init-db", env=env).returncode == 0
        ingested = _ps("docsbot.ps1", "ingest", docs, "--groups", "everyone", env=env)
        assert "1 added" in ingested.stdout, ingested.stdout + ingested.stderr
        assert _ps("docsbot.ps1", "add-user", "ana", env=env).returncode == 0

        answer = _ps("docsbot.ps1", "ask", "--as", "ana", "How many holiday days?", env=env)
        assert answer.returncode == 0, answer.stdout + answer.stderr
        assert "Stub answer from leave [1]." in answer.stdout
        assert "<think>" not in answer.stdout

        ghost = _ps("docsbot.ps1", "ask", "--as", "ghost", "Anything?", env=env)
        assert ghost.returncode == 1  # exit codes pass through the wrapper
    finally:
        stopped = _ps("stop-llm.ps1", "-LogDir", logs, env=env)
    assert stopped.returncode == 0, stopped.stdout + stopped.stderr
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", chat_port), timeout=1).close()


@pytest.mark.parametrize("script", sorted(p.name for p in (ROOT / "scripts").glob("*.ps1")))
def test_every_script_parses(script):
    check = (
        "$e = $null; [System.Management.Automation.Language.Parser]::ParseFile("
        f"'{ROOT / 'scripts' / script}', [ref]$null, [ref]$e) | Out-Null; "
        "if ($e) { $e | ForEach-Object { $_.ToString() }; exit 1 }"
    )
    result = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-Command", check],
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
