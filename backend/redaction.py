"""Redaction helpers for logs and client-facing error details."""

from __future__ import annotations

import os
import re
import traceback
from typing import Any

REDACTED = "[REDACTED]"

_SECRET_ENV_VARS = (
    "GEMINI_API_KEY",
    "OPENAI_API_KEY",
    "QUIZFORGE_EMBEDDING_API_KEY",
    "QUIZFORGE_LLM_API_KEY",
    "QUIZFORGE_API_KEY",
)

_QUERY_SECRET = re.compile(
    r"(?i)([?&](?:key|api_key|apikey|access_token|token)=)[^&\s'\"<>]+"
)
_AUTH_HEADER = re.compile(
    r"(?i)(authorization\s*[:=]\s*(?:bearer\s+)?)[^\s,;'\"]+"
)
_BEARER_TOKEN = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{6,}")
_OPENAI_KEY = re.compile(r"\bsk-[A-Za-z0-9_-]{8,}")
_GEMINI_KEY = re.compile(r"\bAIza[0-9A-Za-z_-]{16,}")


def redact_secrets(text: object) -> str:
    """Remove known API keys, auth headers, and token query params from text."""
    value = str(text)
    if not value:
        return value
    for name in _SECRET_ENV_VARS:
        secret = os.getenv(name)
        if secret and len(secret) >= 4:
            value = value.replace(secret, REDACTED)
    value = _QUERY_SECRET.sub(lambda match: f"{match.group(1)}{REDACTED}", value)
    value = _AUTH_HEADER.sub(lambda match: f"{match.group(1)}{REDACTED}", value)
    value = _BEARER_TOKEN.sub(f"Bearer {REDACTED}", value)
    value = _OPENAI_KEY.sub(REDACTED, value)
    value = _GEMINI_KEY.sub(REDACTED, value)
    return value


def redact_value(value: Any) -> Any:
    """Recursively redact secret-like strings inside JSON-compatible values."""
    if isinstance(value, str):
        return redact_secrets(value)
    if isinstance(value, dict):
        return {key: redact_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_value(item) for item in value]
    return value


def redact_exception(exc: BaseException) -> str:
    """Format an exception and traceback with secrets removed."""
    formatted = "".join(
        traceback.format_exception(type(exc), exc, exc.__traceback__)
    )
    return redact_secrets(formatted)
