"""Client for a local OpenAI-compatible model server (Ollama, llama.cpp, vLLM).

Refuses to talk to anything that is not on this machine or a private
network, so documents and questions cannot leave the company by mistake.
"""

import ipaddress
import re
import socket
from collections.abc import Callable
from urllib.parse import urlparse

import httpx2 as httpx


class RemoteEndpointError(RuntimeError):
    pass


class LLMError(RuntimeError):
    pass


def _system_resolve(host: str) -> list[str]:
    return [str(info[4][0]) for info in socket.getaddrinfo(host, None)]


def ensure_local_url(
    url: str,
    allow_remote: bool = False,
    resolve: Callable[[str], list[str]] = _system_resolve,
) -> None:
    if allow_remote:
        return
    host = urlparse(url).hostname
    if not host:
        raise RemoteEndpointError(f"No host in model server URL {url!r}")
    try:
        ipaddress.ip_address(host)
        addresses = [host]
    except ValueError:
        addresses = None
    try:
        addresses = addresses or resolve(host)
    except OSError as exc:
        raise RemoteEndpointError(f"Cannot resolve model server host {host!r}") from exc
    for addr in addresses:
        ip = ipaddress.ip_address(addr)
        if not (ip.is_loopback or ip.is_private or ip.is_link_local):
            raise RemoteEndpointError(
                f"Model server {host!r} resolves to public address {addr}; "
                "refusing so data stays on your network "
                "(set DOCSBOT_ALLOW_REMOTE_LLM=true to override)"
            )


_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


class LocalLLM:
    """Chat + embeddings over the OpenAI-compatible API.

    Ollama serves both models on one URL; llama.cpp's llama-server runs one
    model per process, so embeddings may live on a second URL.
    """

    def __init__(
        self,
        base_url: str,
        chat_model: str,
        embed_model: str,
        *,
        embed_base_url: str | None = None,
        api_key: str | None = None,
        allow_remote: bool = False,
        timeout: float = 300.0,
        transport: httpx.BaseTransport | None = None,
    ):
        embed_base_url = embed_base_url or base_url
        ensure_local_url(base_url, allow_remote)
        ensure_local_url(embed_base_url, allow_remote)
        self.chat_model = chat_model
        self.embed_model = embed_model
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

        def client(url: str) -> httpx.Client:
            # trust_env=False: never route model traffic through a proxy
            return httpx.Client(
                base_url=url.rstrip("/"), headers=headers, timeout=timeout,
                trust_env=False, transport=transport,
            )

        self._chat_client = client(base_url)
        self._embed_client = client(embed_base_url)

    @classmethod
    def from_settings(cls, settings) -> "LocalLLM":
        return cls(
            settings.llm_base_url,
            settings.chat_model,
            settings.embed_model,
            embed_base_url=settings.embed_base_url,
            api_key=settings.llm_api_key,
            allow_remote=settings.allow_remote_llm,
            timeout=settings.llm_timeout,
        )

    @staticmethod
    def _post(client: httpx.Client, path: str, payload: dict) -> dict:
        try:
            response = client.post(path, json=payload)
        except httpx.HTTPError as exc:
            raise LLMError(f"Model server unreachable: {exc}") from exc
        if response.status_code >= 400:
            raise LLMError(
                f"Model server returned {response.status_code}: {response.text[:200]}"
            )
        try:
            return response.json()
        except ValueError as exc:
            raise LLMError("Model server sent an unexpected reply (not JSON)") from exc

    def embed(self, texts: list[str]) -> list[list[float]]:
        data = self._post(
            self._embed_client, "/embeddings", {"model": self.embed_model, "input": texts}
        )
        try:
            rows = sorted(data["data"], key=lambda r: r["index"])
            vectors = [row["embedding"] for row in rows]
        except (KeyError, TypeError) as exc:
            raise LLMError("Model server sent an unexpected reply to /embeddings") from exc
        if len(vectors) != len(texts):
            raise LLMError(
                f"Model server returned {len(vectors)} embeddings for {len(texts)} texts"
            )
        return vectors

    def chat(self, messages: list[dict]) -> str:
        data = self._post(
            self._chat_client,
            "/chat/completions",
            {"model": self.chat_model, "messages": messages, "temperature": 0.1},
        )
        try:
            content = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("Model server sent an unexpected reply to /chat/completions") from exc
        return _THINK.sub("", content).strip()  # reasoning models (Qwen3, R1) think aloud
