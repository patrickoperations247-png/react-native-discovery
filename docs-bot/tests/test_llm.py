import json

import httpx2 as httpx
import pytest

from docsbot.llm import LLMError, LocalLLM, RemoteEndpointError, ensure_local_url

FAKE_DNS = {"ollama": ["172.18.0.3"], "api.example.com": ["93.184.216.34"]}


def resolve(host):
    if host == "localhost":
        return ["127.0.0.1"]
    return FAKE_DNS[host]


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:11434/v1",
        "http://127.0.0.1:8080/v1",
        "http://10.1.2.3/v1",
        "http://ollama:11434/v1",  # docker-compose service name
    ],
)
def test_local_and_private_endpoints_are_allowed(url):
    ensure_local_url(url, resolve=resolve)


@pytest.mark.parametrize(
    "url", ["https://8.8.8.8/v1", "https://api.example.com/v1"]
)
def test_public_endpoints_are_refused(url):
    with pytest.raises(RemoteEndpointError):
        ensure_local_url(url, resolve=resolve)


def test_unresolvable_host_is_refused():
    def fail(host):
        raise OSError("no dns")

    with pytest.raises(RemoteEndpointError):
        ensure_local_url("http://mystery-host/v1", resolve=fail)


def test_public_endpoint_allowed_only_with_explicit_opt_in():
    ensure_local_url("https://api.example.com/v1", allow_remote=True, resolve=resolve)


def test_client_refuses_public_endpoint_on_construction():
    with pytest.raises(RemoteEndpointError):
        LocalLLM("https://8.8.8.8/v1", chat_model="m", embed_model="e")


def _mock(handler):
    return httpx.MockTransport(handler)


def test_embed_sends_batch_and_returns_vectors_in_input_order():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={"data": [
                {"index": 1, "embedding": [0.0, 1.0]},
                {"index": 0, "embedding": [1.0, 0.0]},
            ]},
        )

    llm = LocalLLM("http://localhost:11434/v1", "chat", "embed", transport=_mock(handler))
    assert llm.embed(["a", "b"]) == [[1.0, 0.0], [0.0, 1.0]]
    assert seen["path"] == "/v1/embeddings"
    assert seen["body"] == {"model": "embed", "input": ["a", "b"]}


def test_chat_returns_assistant_text():
    def handler(request):
        body = json.loads(request.content)
        assert request.url.path == "/v1/chat/completions"
        assert body["model"] == "chat" and body["messages"][0]["content"] == "hi"
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "hello"}}]}
        )

    llm = LocalLLM("http://localhost:11434/v1", "chat", "embed", transport=_mock(handler))
    assert llm.chat([{"role": "user", "content": "hi"}]) == "hello"


def test_server_errors_become_llm_error():
    llm = LocalLLM(
        "http://localhost:11434/v1",
        "chat",
        "embed",
        transport=_mock(lambda r: httpx.Response(500, text="model not found")),
    )
    with pytest.raises(LLMError, match="500"):
        llm.chat([{"role": "user", "content": "hi"}])


def _ok(request):
    if request.url.path.endswith("/embeddings"):
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0]}]})
    return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})


def test_embeddings_can_use_their_own_server():
    ports = []

    def handler(request):
        ports.append((request.url.path.rsplit("/", 1)[-1], request.url.port))
        return _ok(request)

    llm = LocalLLM(
        "http://localhost:8080/v1", "chat", "embed",
        embed_base_url="http://localhost:8081/v1", transport=_mock(handler),
    )
    llm.chat([{"role": "user", "content": "hi"}])
    llm.embed(["x"])
    assert ports == [("completions", 8080), ("embeddings", 8081)]


def test_public_embedding_server_is_refused():
    with pytest.raises(RemoteEndpointError):
        LocalLLM("http://localhost:8080/v1", "c", "e", embed_base_url="https://8.8.8.8/v1")


def test_api_key_is_sent_as_bearer_token():
    seen = []

    def handler(request):
        seen.append(request.headers.get("authorization"))
        return _ok(request)

    llm = LocalLLM("http://localhost:8080/v1", "c", "e", api_key="s3cret", transport=_mock(handler))
    llm.chat([{"role": "user", "content": "hi"}])
    llm.embed(["x"])
    assert seen == ["Bearer s3cret", "Bearer s3cret"]


def test_reasoning_blocks_are_removed_from_answers():
    def handler(request):
        return httpx.Response(200, json={"choices": [{"message": {
            "content": "<think>\nweigh sources\n</think>\n\nStaff get 25 days [1]."
        }}]})

    llm = LocalLLM("http://localhost:8080/v1", "c", "e", transport=_mock(handler))
    assert llm.chat([{"role": "user", "content": "hi"}]) == "Staff get 25 days [1]."


def test_from_settings_applies_the_privacy_guard():
    from docsbot.config import Settings

    with pytest.raises(RemoteEndpointError):
        LocalLLM.from_settings(Settings(database_url="x", llm_base_url="https://8.8.8.8/v1"))
    LocalLLM.from_settings(
        Settings(database_url="x", llm_base_url="https://8.8.8.8/v1", allow_remote_llm=True)
    )


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(200, text="<html>proxy login</html>"),
        httpx.Response(200, json={"unexpected": True}),
        httpx.Response(200, json={"choices": []}),
    ],
)
def test_malformed_chat_reply_becomes_llm_error(reply):
    llm = LocalLLM("http://localhost:8080/v1", "c", "e", transport=_mock(lambda r: reply))
    with pytest.raises(LLMError, match="unexpected reply"):
        llm.chat([{"role": "user", "content": "hi"}])


def test_malformed_embedding_reply_becomes_llm_error():
    reply = httpx.Response(200, json={"data": [{"index": 0}]})
    llm = LocalLLM("http://localhost:8080/v1", "c", "e", transport=_mock(lambda r: reply))
    with pytest.raises(LLMError, match="unexpected reply"):
        llm.embed(["x"])


def test_embedding_count_mismatch_becomes_llm_error():
    reply = httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0]}]})
    llm = LocalLLM("http://localhost:8080/v1", "c", "e", transport=_mock(lambda r: reply))
    with pytest.raises(LLMError, match="2 texts"):
        llm.embed(["a", "b"])
