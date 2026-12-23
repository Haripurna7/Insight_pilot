
from types import SimpleNamespace

import pytest
from google.genai.errors import ServerError

from app.services import gemini_client


def make_server_error(status_code):
    return ServerError(
        status_code,
        {
            "error": {
                "message": "Simulated Gemini error",
                "status": "UNAVAILABLE",
            }
        },
    )


def test_retry_succeeds_after_temporary_503(monkeypatch):
    calls = []
    delays = []

    def fake_generate_content(**kwargs):
        calls.append(kwargs)

        if len(calls) == 1:
            raise make_server_error(503)

        return SimpleNamespace(text="Successful response")

    monkeypatch.setattr(
        gemini_client.client.models,
        "generate_content",
        fake_generate_content,
    )

    monkeypatch.setattr(
        gemini_client.time,
        "sleep",
        delays.append,
    )

    response = gemini_client.generate_content_with_retry(
        model="test-model",
        contents="test prompt",
    )

    assert response.text == "Successful response"
    assert len(calls) == 2
    assert delays == [1]


def test_retry_stops_after_three_503_errors(monkeypatch):
    calls = []
    delays = []

    def fake_generate_content(**kwargs):
        calls.append(kwargs)
        raise make_server_error(503)

    monkeypatch.setattr(
        gemini_client.client.models,
        "generate_content",
        fake_generate_content,
    )

    monkeypatch.setattr(
        gemini_client.time,
        "sleep",
        delays.append,
    )

    with pytest.raises(ServerError):
        gemini_client.generate_content_with_retry(
            model="test-model",
            contents="test prompt",
        )

    assert len(calls) == 3
    assert delays == [1, 2]


def test_non_503_error_is_not_retried(monkeypatch):
    calls = []
    delays = []

    def fake_generate_content(**kwargs):
        calls.append(kwargs)
        raise make_server_error(400)

    monkeypatch.setattr(
        gemini_client.client.models,
        "generate_content",
        fake_generate_content,
    )

    monkeypatch.setattr(
        gemini_client.time,
        "sleep",
        delays.append,
    )

    with pytest.raises(ServerError):
        gemini_client.generate_content_with_retry(
            model="test-model",
            contents="test prompt",
        )

    assert len(calls) == 1
    assert delays == []
