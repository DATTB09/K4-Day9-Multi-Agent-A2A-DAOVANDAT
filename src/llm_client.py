"""Fail-closed Ollama client for the single permitted model."""

from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from src.config import MODEL_CONFIG, OLLAMA_BASE_URL, OLLAMA_TIMEOUT_SECONDS


class OllamaError(RuntimeError):
    """Base error for local Ollama communication."""


class OllamaUnavailableError(OllamaError):
    """Raised when the local Ollama service cannot be reached."""


class ModelNotInstalledError(OllamaError):
    """Raised when the required qwen2.5:7b model is not installed."""


class OllamaResponseError(OllamaError):
    """Raised when Ollama returns an invalid or unsuccessful response."""


def _request_json(path: str, *, method: str = "GET", payload: dict[str, Any] | None = None,
                  timeout: int = OLLAMA_TIMEOUT_SECONDS) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = Request(
        f"{OLLAMA_BASE_URL}{path}", body, method=method,
        headers={"Content-Type": "application/json"} if body else {},
    )
    try:
        with urlopen(request, timeout=timeout) as response:  # nosec B310: fixed localhost URL
            decoded = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise OllamaResponseError(f"Ollama returned HTTP {exc.code} for {path}.") from exc
    except URLError as exc:
        raise OllamaUnavailableError(
            "Cannot reach Ollama at http://127.0.0.1:11434. Start Ollama, then run "
            "'ollama pull qwen2.5:7b' if the model is absent."
        ) from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise OllamaResponseError(f"Ollama returned invalid JSON for {path}.") from exc
    if not isinstance(decoded, dict):
        raise OllamaResponseError(f"Ollama returned an unexpected JSON shape for {path}.")
    return decoded


def list_models(*, timeout: int = OLLAMA_TIMEOUT_SECONDS) -> list[str]:
    """Return installed Ollama model names, or a clear availability error."""
    response = _request_json("/api/tags", timeout=timeout)
    models = response.get("models")
    if not isinstance(models, list):
        raise OllamaResponseError("Ollama /api/tags response does not contain a models list.")
    names: list[str] = []
    for model in models:
        if isinstance(model, dict):
            name = model.get("name") or model.get("model")
            if isinstance(name, str):
                names.append(name)
    return names


def ensure_model_available(*, timeout: int = OLLAMA_TIMEOUT_SECONDS) -> None:
    """Require the configured model exactly; never select or pull a substitute."""
    required_model = MODEL_CONFIG["name"]
    if required_model not in list_models(timeout=timeout):
        raise ModelNotInstalledError(
            f"Required model {required_model!r} is not installed. Run: ollama pull {required_model}"
        )


def chat(messages: list[dict[str, str]], *, timeout: int = OLLAMA_TIMEOUT_SECONDS) -> dict[str, Any]:
    """Call only qwen2.5:7b and return Ollama's non-streaming chat response."""
    ensure_model_available(timeout=timeout)
    response = _request_json(
        "/api/chat", method="POST", timeout=timeout,
        payload={
            "model": MODEL_CONFIG["name"],
            "messages": messages,
            "stream": False,
            "options": {"temperature": MODEL_CONFIG["temperature"]},
        },
    )
    if not isinstance(response.get("message"), dict):
        raise OllamaResponseError("Ollama chat response does not contain a message object.")
    return response
