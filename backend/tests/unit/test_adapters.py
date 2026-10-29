import json

import httpx
import pytest
from langchain_core.messages import HumanMessage, SystemMessage

from app.core.config import settings
from app.core.exceptions import RecoverySimException
from app.llm.adapters import (
    GeminiChatModelAdapter,
    LocalChatModelAdapter,
    OpenAIChatModelAdapter,
    close_all_persistent_clients,
)
from app.llm.factory import LLMFactory
from app.llm.local_provider import LocalLLMProvider
from app.models.document_chunk import DocumentChunk
from app.rag.generator import AnswerGenerator

# ---------------------------------------------------------------------------
# 1. LocalChatModelAdapter Tests
# ---------------------------------------------------------------------------


def test_local_chat_adapter_rag_context():
    adapter = LocalChatModelAdapter()
    messages = [
        SystemMessage(content="You are an assistant."),
        HumanMessage(
            content="Context Information:\nPostgres failover runbook.\n\nQuery:\nFailover?"
        ),
    ]
    response = adapter.invoke(messages)
    assert "mitigated by performing controlled failover" in response.content
    assert adapter._llm_type == "local-chat"
    assert adapter._identifying_params == {"dimension": 1536}


def test_local_chat_adapter_general_query():
    adapter = LocalChatModelAdapter()
    response = adapter.invoke([HumanMessage(content="Hello status?")])
    assert "RecoverySim AI Assistant: System status normal." in response.content


# ---------------------------------------------------------------------------
# 2. OpenAIChatModelAdapter Tests
# ---------------------------------------------------------------------------


def test_openai_chat_adapter_success():
    secret_key = "sk-test-secret-openai-key-12345"

    def mock_handler(request: httpx.Request) -> httpx.Response:
        assert request.url == "https://api.openai.com/v1/chat/completions"
        assert request.headers["Authorization"] == f"Bearer {secret_key}"
        assert request.headers["Content-Type"] == "application/json"
        body = json.loads(request.content.decode("utf-8"))
        assert body["model"] == "gpt-4o-mini"
        assert len(body["messages"]) == 2
        assert body["messages"][0]["role"] == "system"
        assert body["messages"][1]["role"] == "user"

        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "Database failover complete [Source: doc1#0].",
                        }
                    }
                ]
            },
        )

    transport = httpx.MockTransport(mock_handler)
    adapter = OpenAIChatModelAdapter(
        api_key=secret_key,
        model="gpt-4o-mini",
        transport=transport,
    )

    messages = [
        SystemMessage(content="You are an incident responder."),
        HumanMessage(content="How to mitigate?"),
    ]
    res = adapter.invoke(messages)
    assert res.content == "Database failover complete [Source: doc1#0]."
    assert adapter._llm_type == "openai-chat"


def test_openai_chat_adapter_missing_credentials(monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    adapter = OpenAIChatModelAdapter(api_key=None)

    with pytest.raises(RecoverySimException) as exc_info:
        adapter.invoke([HumanMessage(content="test")])

    assert exc_info.value.code == "LLM_CREDENTIALS_MISSING"
    assert exc_info.value.status_code == 503
    assert "OPENAI_API_KEY is not configured" in exc_info.value.message


def test_openai_chat_adapter_rate_limit_429():
    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "Rate limit exceeded"})

    transport = httpx.MockTransport(mock_handler)
    adapter = OpenAIChatModelAdapter(api_key="sk-test", transport=transport)

    with pytest.raises(RecoverySimException) as exc_info:
        adapter.invoke([HumanMessage(content="test")])

    assert exc_info.value.code == "LLM_RATE_LIMIT"
    assert exc_info.value.status_code == 429


def test_openai_chat_adapter_auth_failed_401():
    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "Invalid API key"})

    transport = httpx.MockTransport(mock_handler)
    adapter = OpenAIChatModelAdapter(api_key="sk-invalid", transport=transport)

    with pytest.raises(RecoverySimException) as exc_info:
        adapter.invoke([HumanMessage(content="test")])

    assert exc_info.value.code == "LLM_AUTH_FAILED"
    assert exc_info.value.status_code == 503


def test_openai_chat_adapter_timeout_504():
    def mock_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Connection timed out", request=request)

    transport = httpx.MockTransport(mock_handler)
    adapter = OpenAIChatModelAdapter(api_key="sk-test", transport=transport)

    with pytest.raises(RecoverySimException) as exc_info:
        adapter.invoke([HumanMessage(content="test")])

    assert exc_info.value.code == "LLM_TIMEOUT"
    assert exc_info.value.status_code == 504


def test_openai_chat_adapter_malformed_response():
    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"unexpected": "structure"})

    transport = httpx.MockTransport(mock_handler)
    adapter = OpenAIChatModelAdapter(api_key="sk-test", transport=transport)

    with pytest.raises(RecoverySimException) as exc_info:
        adapter.invoke([HumanMessage(content="test")])

    assert exc_info.value.code == "LLM_RESPONSE_INVALID"
    assert exc_info.value.status_code == 502


def test_openai_chat_adapter_secret_redaction():
    secret_raw = "sk-super-secret-production-openai-token-xyz"
    adapter = OpenAIChatModelAdapter(api_key=secret_raw)

    repr_str = repr(adapter)
    str_val = str(adapter)
    dumped = adapter.model_dump()
    json_dumped = adapter.model_dump_json()
    identifying = adapter._identifying_params

    # Verify secret is NEVER exposed in repr, str, dict dump, JSON dump, or identifying params
    assert secret_raw not in repr_str
    assert "**********" in repr_str
    assert secret_raw not in str_val
    assert secret_raw not in json_dumped
    assert "**********" in json_dumped
    assert "api_key" not in identifying
    assert dumped["api_key"].get_secret_value() == secret_raw  # SecretStr holds value securely


# ---------------------------------------------------------------------------
# 3. GeminiChatModelAdapter Tests
# ---------------------------------------------------------------------------


def test_gemini_chat_adapter_success():
    secret_key = "AIzaSy-gemini-test-secret-key-12345"

    def mock_handler(request: httpx.Request) -> httpx.Response:
        # Crucial: verify authentication is in header and NEVER in query string / URL
        assert request.url.path == "/v1beta/models/gemini-1.5-flash:generateContent"
        assert request.url.query == b""
        assert "key=" not in str(request.url)
        assert request.headers["x-goog-api-key"] == secret_key
        assert request.headers["Content-Type"] == "application/json"

        body = json.loads(request.content.decode("utf-8"))
        assert "contents" in body
        assert "generationConfig" in body

        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": "Gemini response: failover verified [Source: doc1#0]."}
                            ]
                        }
                    }
                ]
            },
        )

    transport = httpx.MockTransport(mock_handler)
    adapter = GeminiChatModelAdapter(
        api_key=secret_key,
        model="gemini-1.5-flash",
        transport=transport,
    )

    messages = [
        SystemMessage(content="You are an SRE assistant."),
        HumanMessage(content="Action needed?"),
    ]
    res = adapter.invoke(messages)
    assert res.content == "Gemini response: failover verified [Source: doc1#0]."
    assert adapter._llm_type == "gemini-chat"


def test_gemini_chat_adapter_missing_credentials(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    adapter = GeminiChatModelAdapter(api_key=None)

    with pytest.raises(RecoverySimException) as exc_info:
        adapter.invoke([HumanMessage(content="test")])

    assert exc_info.value.code == "LLM_CREDENTIALS_MISSING"
    assert exc_info.value.status_code == 503
    assert "GEMINI_API_KEY is not configured" in exc_info.value.message


def test_gemini_chat_adapter_rate_limit_429():
    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "Resource exhausted"})

    transport = httpx.MockTransport(mock_handler)
    adapter = GeminiChatModelAdapter(api_key="AIzaSy-test", transport=transport)

    with pytest.raises(RecoverySimException) as exc_info:
        adapter.invoke([HumanMessage(content="test")])

    assert exc_info.value.code == "LLM_RATE_LIMIT"
    assert exc_info.value.status_code == 429


def test_gemini_chat_adapter_auth_failed_403():
    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": "Forbidden"})

    transport = httpx.MockTransport(mock_handler)
    adapter = GeminiChatModelAdapter(api_key="AIzaSy-bad", transport=transport)

    with pytest.raises(RecoverySimException) as exc_info:
        adapter.invoke([HumanMessage(content="test")])

    assert exc_info.value.code == "LLM_AUTH_FAILED"
    assert exc_info.value.status_code == 503


def test_gemini_chat_adapter_timeout_504():
    def mock_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("Connect timeout", request=request)

    transport = httpx.MockTransport(mock_handler)
    adapter = GeminiChatModelAdapter(api_key="AIzaSy-test", transport=transport)

    with pytest.raises(RecoverySimException) as exc_info:
        adapter.invoke([HumanMessage(content="test")])

    assert exc_info.value.code == "LLM_TIMEOUT"
    assert exc_info.value.status_code == 504


def test_gemini_chat_adapter_malformed_response():
    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"candidates": []})

    transport = httpx.MockTransport(mock_handler)
    adapter = GeminiChatModelAdapter(api_key="AIzaSy-test", transport=transport)

    with pytest.raises(RecoverySimException) as exc_info:
        adapter.invoke([HumanMessage(content="test")])

    assert exc_info.value.code == "LLM_RESPONSE_INVALID"
    assert exc_info.value.status_code == 502


def test_gemini_chat_adapter_secret_redaction():
    secret_raw = "AIzaSy-super-secret-gemini-key-999"
    adapter = GeminiChatModelAdapter(api_key=secret_raw)

    repr_str = repr(adapter)
    str_val = str(adapter)
    json_dumped = adapter.model_dump_json()
    identifying = adapter._identifying_params

    assert secret_raw not in repr_str
    assert "**********" in repr_str
    assert secret_raw not in str_val
    assert secret_raw not in json_dumped
    assert "api_key" not in identifying


def test_gemini_chat_adapter_invalid_key_400_and_unsupported_model_404_and_quota_429():
    # 1. Invalid key via HTTP 400 API_KEY_INVALID
    def mock_invalid_key(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "code": 400,
                    "message": "API key not valid. Please pass a valid API key.",
                    "status": "INVALID_ARGUMENT",
                    "details": [{"reason": "API_KEY_INVALID"}],
                }
            },
        )

    adapter_bad_key = GeminiChatModelAdapter(
        api_key="AIzaSy-invalid",
        transport=httpx.MockTransport(mock_invalid_key),
    )
    with pytest.raises(RecoverySimException) as exc_key:
        adapter_bad_key.invoke([HumanMessage(content="test")])
    assert exc_key.value.code == "LLM_AUTH_FAILED"
    assert exc_key.value.status_code == 503

    # 2. Unsupported model via HTTP 404
    def mock_unsupported(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            404,
            json={
                "error": {
                    "code": 404,
                    "message": "models/gemini-1.5-flash is not found for API version v1beta",
                    "status": "NOT_FOUND",
                }
            },
        )

    adapter_404 = GeminiChatModelAdapter(
        api_key="AIzaSy-valid",
        model="gemini-1.5-flash",
        transport=httpx.MockTransport(mock_unsupported),
    )
    with pytest.raises(RecoverySimException) as exc_404:
        adapter_404.invoke([HumanMessage(content="test")])
    assert exc_404.value.code == "LLM_MODEL_UNSUPPORTED"
    assert exc_404.value.status_code == 502

    # 3. Quota exhaustion via HTTP 429
    def mock_quota(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            json={
                "error": {
                    "code": 429,
                    "message": "You exceeded your current quota, please check your plan and billing details.",
                    "status": "RESOURCE_EXHAUSTED",
                }
            },
        )

    adapter_quota = GeminiChatModelAdapter(
        api_key="AIzaSy-valid",
        transport=httpx.MockTransport(mock_quota),
    )
    with pytest.raises(RecoverySimException) as exc_quota:
        adapter_quota.invoke([HumanMessage(content="test")])
    assert exc_quota.value.code == "LLM_QUOTA_EXHAUSTED"
    assert exc_quota.value.status_code == 502


def test_gemini_chat_adapter_skips_thought_parts():
    def mock_thinking(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": "Internal reasoning step...", "thought": True},
                                {"text": "Grounded answer [Source: doc1#0]."},
                            ]
                        }
                    }
                ]
            },
        )

    adapter = GeminiChatModelAdapter(
        api_key="AIzaSy-valid",
        transport=httpx.MockTransport(mock_thinking),
    )
    res = adapter.invoke([HumanMessage(content="test")])
    assert res.content == "Grounded answer [Source: doc1#0]."


# ---------------------------------------------------------------------------
# 4. HTTPX Lifecycle & Client Ownership Tests
# ---------------------------------------------------------------------------


def test_caller_owned_client_not_closed():
    caller_client = httpx.Client()
    adapter = OpenAIChatModelAdapter(api_key="sk-test", client=caller_client)

    assert not caller_client.is_closed
    adapter.close()
    assert not caller_client.is_closed  # Must not close caller-owned client

    close_all_persistent_clients()
    assert not caller_client.is_closed  # Lifespan must not close caller-owned client
    caller_client.close()


def test_persistent_client_lifecycle_cleanup():
    adapter = OpenAIChatModelAdapter(api_key="sk-test")
    client = adapter._get_client()

    assert not client.is_closed
    # Simulate application shutdown
    close_all_persistent_clients()
    assert client.is_closed


def test_adapter_repeated_calls_reuse_client():
    adapter = OpenAIChatModelAdapter(api_key="sk-test")
    client1 = adapter._get_client()
    client2 = adapter._get_client()
    assert client1 is client2
    adapter.close()


# ---------------------------------------------------------------------------
# 5. LLMFactory.get_chat_model() Tests
# ---------------------------------------------------------------------------


def test_factory_get_chat_model_dev_fallback(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")

    model = LLMFactory.get_chat_model("openai")
    assert isinstance(model, LocalChatModelAdapter)


def test_factory_get_chat_model_prod_missing_credentials_openai(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")

    with pytest.raises(RecoverySimException) as exc_info:
        LLMFactory.get_chat_model("openai")

    assert exc_info.value.code == "LLM_CREDENTIALS_MISSING"
    assert exc_info.value.status_code == 503


def test_factory_get_chat_model_prod_missing_credentials_gemini(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")

    with pytest.raises(RecoverySimException) as exc_info:
        LLMFactory.get_chat_model("gemini")

    assert exc_info.value.code == "LLM_CREDENTIALS_MISSING"
    assert exc_info.value.status_code == 503


def test_factory_get_chat_model_local():
    model = LLMFactory.get_chat_model("local")
    assert isinstance(model, LocalChatModelAdapter)


def test_factory_get_chat_model_unknown_provider_fails():
    with pytest.raises(RecoverySimException) as exc_info:
        LLMFactory.get_chat_model("unsupported_anthropic")

    assert exc_info.value.code == "LLM_PROVIDER_INVALID"
    assert exc_info.value.status_code == 400


def test_factory_get_provider_legacy_preserved(monkeypatch):
    # get_provider() legacy behavior preserved
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    provider = LLMFactory.get_provider("openai")
    assert isinstance(provider, LocalLLMProvider)

    # Unknown provider falls back to LocalLLMProvider in get_provider() (preserved)
    legacy_provider = LLMFactory.get_provider("unknown_legacy")
    assert isinstance(legacy_provider, LocalLLMProvider)


# ---------------------------------------------------------------------------
# 6. Native LCEL Generation with AnswerGenerator
# ---------------------------------------------------------------------------


def test_answer_generator_with_native_chat_model_adapter():
    chunk = DocumentChunk(
        document_id="doc_p4_1",
        chunk_index=0,
        content="Failover procedures for Redis sentinel clusters.",
        metadata_json={"source_title": "Redis HA Runbook"},
    )
    adapter = LocalChatModelAdapter()
    generator = AnswerGenerator(chat_model=adapter)

    answer, citations, is_grounded, missing_evidence = generator.generate_answer(
        query="How to handle Redis sentinel failover?",
        chunks=[chunk],
    )

    assert "mitigated by performing controlled failover" in answer
    assert len(citations) == 1
    assert citations[0].document_id == "doc_p4_1"
    assert is_grounded is True
    assert missing_evidence is False


def test_openai_chat_adapter_no_secret_in_error_message():
    secret_raw = "sk-super-secret-production-openai-token-xyz"

    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "unauthorized"})

    transport = httpx.MockTransport(mock_handler)
    adapter = OpenAIChatModelAdapter(api_key=secret_raw, transport=transport)

    with pytest.raises(RecoverySimException) as exc_info:
        adapter.invoke([HumanMessage(content="test")])

    assert secret_raw not in str(exc_info.value)
    assert secret_raw not in exc_info.value.message
    assert secret_raw not in repr(exc_info.value)


def test_gemini_chat_adapter_no_secret_in_error_message():
    secret_raw = "AIzaSy-super-secret-gemini-key-999"

    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": "forbidden"})

    transport = httpx.MockTransport(mock_handler)
    adapter = GeminiChatModelAdapter(api_key=secret_raw, transport=transport)

    with pytest.raises(RecoverySimException) as exc_info:
        adapter.invoke([HumanMessage(content="test")])

    assert secret_raw not in str(exc_info.value)
    assert secret_raw not in exc_info.value.message
    assert secret_raw not in repr(exc_info.value)


def test_application_wiring_configured_provider_reaches_lcel_chain(monkeypatch):
    """
    Verifies that the configured provider actually reaches the LCEL chain
    and constitutes steps[2] of AnswerGenerator.chain.
    """
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-configured-test-key")

    generator = AnswerGenerator()
    assert isinstance(generator.chat_model, OpenAIChatModelAdapter)
    assert generator.chat_model.api_key is not None
    assert generator.chat_model.api_key.get_secret_value() == "sk-configured-test-key"

    # Verify that the LCEL chain step 2 is the OpenAIChatModelAdapter instance
    assert generator.chain.steps[2] is generator.chat_model


def test_application_wiring_gemini_reaches_lcel_chain(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "AIzaSy-gemini-test-key")

    generator = AnswerGenerator()
    assert isinstance(generator.chat_model, GeminiChatModelAdapter)
    assert generator.chat_model.api_key is not None
    assert generator.chat_model.api_key.get_secret_value() == "AIzaSy-gemini-test-key"
    assert generator.chain.steps[2] is generator.chat_model


def test_application_wiring_legacy_provider_and_embedding_calls(monkeypatch):
    """
    Verifies that legacy get_provider() and embedding calls remain functional.
    """
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    provider = LLMFactory.get_provider("local")
    assert isinstance(provider, LocalLLMProvider)

    texts = ["Postgres failover runbook", "Redis replication steps"]
    embeddings = provider.embed(texts)
    assert len(embeddings) == 2
    assert len(embeddings[0]) == settings.EMBEDDING_DIMENSIONS
    assert len(embeddings[1]) == settings.EMBEDDING_DIMENSIONS
