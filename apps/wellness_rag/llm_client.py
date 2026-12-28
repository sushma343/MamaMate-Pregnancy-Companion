"""Shared LLM client for MamaMate.

Providers are tried in this order:
1. xAI Grok (XAI_API_KEY + XAI_MODEL), OpenAI-compatible Chat Completions.
2. Groq (GROQ_API_KEY + GROQ_MODEL), as an optional fallback.

Only the backend calls the API. Keys stay in environment variables and are
never sent to the browser or written to logs.
"""

import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

DEFAULT_XAI_MODEL = "grok-4.7"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
PLACEHOLDER_KEYS = {"", "your-key", "your-xai-key", "your-groq-api-key", "change-me", "changeme"}


class LLMUnavailable(Exception):
    """Raised when no LLM provider is configured or every provider fails."""


def _key(value):
    value = (value or "").strip()
    return "" if value.lower() in PLACEHOLDER_KEYS else value


def provider_candidates():
    """Return the configured providers in priority order."""
    providers = []

    xai_key = _key(getattr(settings, "XAI_API_KEY", ""))
    if xai_key:
        providers.append({
            "name": "xai",
            "api_key": xai_key,
            "model": getattr(settings, "XAI_MODEL", DEFAULT_XAI_MODEL) or DEFAULT_XAI_MODEL,
            "base_url": (getattr(settings, "XAI_BASE_URL", "https://api.x.ai/v1") or "https://api.x.ai/v1").rstrip("/"),
        })

    groq_key = _key(getattr(settings, "GROQ_API_KEY", ""))
    if groq_key:
        providers.append({
            "name": "groq",
            "api_key": groq_key,
            "model": getattr(settings, "GROQ_MODEL", DEFAULT_GROQ_MODEL) or DEFAULT_GROQ_MODEL,
            "base_url": "https://api.groq.com/openai/v1",
        })

    return providers


def llm_status():
    """Safe status for health checks and docs. Never returns key values."""
    return {
        "configured": bool(provider_candidates()),
        "providers": [
            {"name": p["name"], "model": p["model"], "base_url": p["base_url"]}
            for p in provider_candidates()
        ],
    }


def _post(provider, messages, temperature, max_tokens, json_mode, timeout):
    payload = {
        "model": provider["model"],
        "messages": messages,
        "temperature": min(float(temperature), 1.0),
        "max_tokens": int(max_tokens),
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    response = requests.post(
        provider["base_url"] + "/chat/completions",
        headers={
            "Authorization": "Bearer " + provider["api_key"],
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=timeout,
    )

    try:
        data = response.json()
    except ValueError:
        data = {}

    if response.status_code >= 400:
        message = ""
        if isinstance(data, dict):
            error = data.get("error")
            if isinstance(error, dict):
                message = error.get("message", "")
            elif isinstance(error, str):
                message = error
            message = message or data.get("code", "")
        raise RuntimeError(f"{provider['name']} returned HTTP {response.status_code}: {str(message)[:160]}")

    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise RuntimeError(f"{provider['name']} returned an unexpected response shape")

    content = (content or "").strip()
    if not content:
        raise RuntimeError(f"{provider['name']} returned an empty answer")
    return content


def chat_completion(messages, temperature=0.4, max_tokens=700, json_mode=False, timeout=25):
    """Return the assistant text from the first provider that works.

    Raises LLMUnavailable when no provider is configured or all fail.
    """
    providers = provider_candidates()
    if not providers:
        raise LLMUnavailable("No LLM API key is configured.")

    errors = []
    for provider in providers:
        try:
            return _post(provider, messages, temperature, max_tokens, json_mode, timeout)
        except Exception as exc:  # network errors, bad key, quota, model errors
            logger.warning("LLM provider %s failed: %s", provider["name"], str(exc)[:200])
            errors.append(f"{provider['name']}: {str(exc)[:120]}")

    raise LLMUnavailable("All LLM providers failed. " + "; ".join(errors))


def get_client():
    """Backward-compatible OpenAI-style client backed by chat_completion.

    Old code called get_client().chat.completions.create(model=..., messages=...).
    The model argument is ignored; the provider and model come from settings.
    """
    inner = requests.Session()

    class _Message:
        def __init__(self, content):
            self.content = content

    class _Choice:
        def __init__(self, content):
            self.message = _Message(content)

    class _Response:
        def __init__(self, content):
            self.choices = [_Choice(content)]

    class _Completions:
        def create(self, messages=None, temperature=0.4, max_tokens=700,
                   response_format=None, model=None, timeout=25, **kwargs):
            json_mode = isinstance(response_format, dict) and response_format.get("type") == "json_object"
            content = chat_completion(
                messages or [],
                temperature=temperature,
                max_tokens=max_tokens,
                json_mode=json_mode,
                timeout=timeout,
            )
            return _Response(content)

    class _Chat:
        def __init__(self):
            self.completions = _Completions()

    class _Client:
        def __init__(self):
            self.chat = _Chat()
            self.session = inner

    return _Client()
