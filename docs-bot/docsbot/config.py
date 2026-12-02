"""Settings, read from DOCSBOT_* environment variables."""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


def _bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def load_env_file(path: Path) -> dict[str, str]:
    """Parse KEY=VALUE lines (blank lines and # comments ignored)."""
    path = Path(path)
    if not path.is_file():
        return {}
    values = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def resolve_env(environ: Mapping[str, str] = os.environ) -> dict[str, str]:
    """docsbot.env (or DOCSBOT_ENV_FILE) values, overridden by real env vars."""
    path = environ.get("DOCSBOT_ENV_FILE", "docsbot.env")
    return {**load_env_file(Path(path)), **environ}


@dataclass(frozen=True)
class Settings:
    database_url: str
    llm_base_url: str = "http://localhost:11434/v1"
    chat_model: str = "llama3.1:8b"
    embed_model: str = "nomic-embed-text"
    embed_dim: int = 768
    top_k: int = 5
    allow_remote_llm: bool = False
    embed_base_url: str | None = None  # separate embedding server (llama.cpp)
    llm_api_key: str | None = None  # if the model server was started with --api-key
    llm_timeout: float = 300.0

    def __post_init__(self):
        if not self.embed_base_url:
            object.__setattr__(self, "embed_base_url", self.llm_base_url)

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "Settings":
        url = env.get("DOCSBOT_DATABASE_URL")
        if not url:
            raise ValueError("DOCSBOT_DATABASE_URL is not set")
        d = cls.__dataclass_fields__
        return cls(
            database_url=url,
            llm_base_url=env.get("DOCSBOT_LLM_BASE_URL", d["llm_base_url"].default),
            chat_model=env.get("DOCSBOT_CHAT_MODEL", d["chat_model"].default),
            embed_model=env.get("DOCSBOT_EMBED_MODEL", d["embed_model"].default),
            embed_dim=int(env.get("DOCSBOT_EMBED_DIM", d["embed_dim"].default)),
            top_k=int(env.get("DOCSBOT_TOP_K", d["top_k"].default)),
            allow_remote_llm=_bool(env.get("DOCSBOT_ALLOW_REMOTE_LLM", "false")),
            embed_base_url=env.get("DOCSBOT_EMBED_BASE_URL") or None,
            llm_api_key=env.get("DOCSBOT_LLM_API_KEY") or None,
            llm_timeout=float(env.get("DOCSBOT_LLM_TIMEOUT", d["llm_timeout"].default)),
        )
