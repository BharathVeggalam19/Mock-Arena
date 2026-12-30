import json
import logging

import pytest

from app.modules.ai.providers import GeminiProvider, LLMProviderError


class _FakeErrorResponse:
    def __init__(self, status_code: int, body: str):
        self.status_code = status_code
        self.text = body

    def json(self):
        return json.loads(self.text)


def test_gemini_http_400_logs_response_body_and_redacts_secrets(monkeypatch, caplog):
    secret_key = "test-secret-gemini-key-123456"
    raw_error = json.dumps(
        {
            "error": {
                "code": 400,
                "message": (
                    f"API key not valid for key={secret_key} and Bearer topsecret-token "
                    f"or AIzaSyDummySecretValue123456"
                ),
                "status": "INVALID_ARGUMENT",
            }
        }
    )

    class _FakeClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers=None, json=None):
            return _FakeErrorResponse(400, raw_error)

    monkeypatch.setattr("app.modules.ai.providers.httpx.Client", _FakeClient)

    provider = GeminiProvider(api_key=secret_key, model="gemini-2.5-flash")
    with caplog.at_level(logging.ERROR, logger="mockai"):
        with pytest.raises(LLMProviderError) as exc_info:
            provider.generate_json("sys", "usr")

    err_msg = str(exc_info.value)
    assert "Gemini rejected request (HTTP 400)" in err_msg
    assert "INVALID_ARGUMENT" in err_msg
    assert "API key not valid" in err_msg
    assert secret_key not in err_msg
    assert "topsecret-token" not in err_msg
    assert "AIzaSyDummySecretValue123456" not in err_msg

    log_output = caplog.text
    assert "HTTP 400" in log_output
    assert "INVALID_ARGUMENT" in log_output
    assert "API key not valid" in log_output
    assert secret_key not in log_output
    assert "topsecret-token" not in log_output
    assert "AIzaSyDummySecretValue123456" not in log_output
    assert "x-goog-api-key" not in log_output


def test_gemini_http_400_non_json_body_logged_safely(monkeypatch, caplog):
    class _FakeClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers=None, json=None):
            return _FakeErrorResponse(400, "<html>Bad Request from upstream proxy</html>")

    monkeypatch.setattr("app.modules.ai.providers.httpx.Client", _FakeClient)

    provider = GeminiProvider(api_key="dummy-key", model="gemini-2.5-flash")
    with caplog.at_level(logging.ERROR, logger="mockai"):
        with pytest.raises(LLMProviderError) as exc_info:
            provider.generate_json("sys", "usr")

    assert "Gemini rejected request (HTTP 400)" in str(exc_info.value)
    assert "Bad Request from upstream proxy" in caplog.text
