"""Translate a raw Jev response into a parsed answer or a JevError.

The functions take a status code, the raw body bytes and a status line, so
they need no HTTP client. An HTTP adapter passes `response.content` and the
string form of its status error.

The API error `detail` field is polymorphic:

- Array for validation errors (422): [{"type", "loc", "msg", "input"}]
- Object for auth errors (401/403): {"error_type", "message"}
- Object for an oversized request (400 observed): {"error_type"} equal to
  "max_tokens_exceeded", returned as JevMaxTokensExceededError
- Absent, malformed or unrecognised: falls back to the status line alone.

When `detail` is absent or null, the adapter can append an Ollama string
or a fixed hint for a known vLLM refusal. See https://docs.ollama.com/api/systemone
and https://github.com/Alberto-Codes/judgevet/issues/393.

The `input` key in validation errors contains the caller's request payload
and is deliberately excluded from error messages to avoid leaking user data.

Examples:
    ```python
    from judgevet import JevError
    from judgevet.adapters.outbound.response_translation import (
        parse_success,
        translate_status,
    )

    error = translate_status(302, b"", "Found")
    assert isinstance(error, JevError)

    body = (
        b'{"model": "jev-1.13.0", "answers": {}, '
        b'"usage": {"input_tokens": 10, "output_tokens": 0}}'
    )
    parsed = parse_success(200, body, {})
    assert parsed.model == "jev-1.13.0"
    ```

See Also:
    - [judgevet.adapters.outbound.http][]: The adapters that call this module
    - [judgevet.domain.errors][]: Error types
    - [judgevet.domain.response_parser][]: Response parsing
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from http import HTTPStatus
from typing import Any

from judgevet.domain.choice_options import check_choice_options
from judgevet.domain.errors import (
    JevAuthError,
    JevError,
    JevMaxTokensExceededError,
    JevRateLimitError,
    JevRequestError,
    JevResponseError,
    JevServiceError,
)
from judgevet.domain.response import SystemOneResponse
from judgevet.domain.response_parser import parse_system_one_response


def _extract_error_detail(detail: Any) -> str:
    """Extract a message only from recognized, well-formed diagnostic fields.

    The detail field can be:
    - An array of validation errors: [{"type", "loc", "msg", "input"}]
    - An object for auth errors: {"error_type", "message"}
    - Something else (treat as unknown)

    Never includes the "input" field as it contains caller content. Invalid
    field shapes discard the entire detail rather than stringify containers.

    Args:
        detail: The detail field from the error response body.

    Returns:
        A formatted error message, or empty string if detail is unknown.
    """
    if isinstance(detail, list):
        parts = []
        for item in detail:
            if not isinstance(item, dict):
                return ""
            type_part = item.get("type", "unknown_type")
            location = item.get("loc", [])
            msg_part = item.get("msg", "no message")
            if (
                not isinstance(type_part, str)
                or not isinstance(msg_part, str)
                or not isinstance(location, list)
                or any(type(part) not in (str, int) for part in location)
            ):
                return ""
            loc_part = ".".join(str(part) for part in location)
            if loc_part:
                parts.append(f"{type_part} at {loc_part}: {msg_part}")
            else:
                parts.append(f"{type_part}: {msg_part}")
        return "; ".join(parts)
    if isinstance(detail, dict):
        error_type = detail.get("error_type", "")
        message = detail.get("message", "")
        if not isinstance(error_type, str) or not isinstance(message, str):
            return ""
        return ": ".join(part for part in (error_type, message) if part)
    return ""


_QUESTION = r"question '[^'\r\n]{1,256}': "
_REFUSAL_HINTS = (
    ("questions: needs at least one question", "Supply at least one question"),
    (
        _QUESTION + "choice criteria must map option names to a description or null",
        "Check the Choice criteria",
    ),
    (
        r"unknown question type '[^'\r\n]{1,256}'; supported: \['choice', 'noul', 'score'\]",
        "Use a supported question type",
    ),
    (
        _QUESTION + "at most 256 options for this model",
        "Reduce the number of options",
    ),
    (
        _QUESTION
        + r"[0-9]{1,10} prompt tokens exceed max_model_len - 1=[0-9]{1,10}; "
        + "a prompt is read in one step and is not truncated",
        "Shorten the prompt",
    ),
)


def _vllm_hint(error: object) -> str:
    """Match observed vLLM refusals without copying request values.

    Source: https://github.com/Alberto-Codes/judgevet/issues/393.

    Args:
        error: The nested error from an HTTP 400 body.

    Returns:
        A fixed hint for a known message or an empty string.
    """
    if (
        not isinstance(error, dict)
        or error.keys() != {"message", "type", "code", "param"}
        or error["type"] != "BadRequestError"
        or error["param"] is not None
        or type(error["code"]) is not int
        or error["code"] != HTTPStatus.BAD_REQUEST
        or not isinstance(error["message"], str)
    ):
        return ""
    for pattern, hint in _REFUSAL_HINTS:
        if re.fullmatch(pattern, error["message"]):
            return hint
    return ""


def _read_error_detail(
    status_code: int, content: bytes, message: str
) -> tuple[str, str]:
    """Read the error message and the wire error type from an error body.

    Jev's `detail` takes precedence. If absent or null, use Ollama's
    nonempty `error` string or a local hint for a known vLLM refusal.
    Ollama's `/v1/systemone` returns `{"error": "<string>"}`.
    Source: https://docs.ollama.com/api/systemone.

    Args:
        status_code: The HTTP status code of the response.
        content: The raw error response body.
        message: The status line the message starts with.

    Returns:
        The message, with any extracted detail appended, and the string
        `detail.error_type`, or an empty string when the body carries none.
    """
    error_message = message
    error_type = ""
    try:
        body = json.loads(content)
    except ValueError:
        return error_message, error_type  # Body is not JSON
    if not isinstance(body, dict):
        return error_message, error_type
    detail = body.get("detail")
    error = body.get("error")
    if detail is not None:
        extracted = _extract_error_detail(detail)
    elif isinstance(error, str):
        extracted = error
    elif status_code == HTTPStatus.BAD_REQUEST:
        extracted = _vllm_hint(error)
    else:
        extracted = ""
    if extracted:
        error_message = f"{message}; {extracted}"
    if isinstance(detail, dict) and isinstance(detail.get("error_type"), str):
        error_type = detail["error_type"]
    return error_message, error_type


def parse_success(
    status_code: int, content: bytes, questions: Mapping[str, Any]
) -> SystemOneResponse:
    """Parse a successful JSON body and bind it to the request's questions.

    Args:
        status_code: The HTTP status code of the response.
        content: The raw response body.
        questions: The request's questions, which bound each Choice option.

    Returns:
        A parsed SystemOneResponse.

    Raises:
        JevResponseError: If the body is not valid JSON, does not parse, or
            names a Choice option outside its question's criteria.
    """
    try:
        raw = json.loads(content)
    except ValueError as exc:
        raise JevResponseError(
            f"Failed to parse response body: {exc}",
            status_code,
        ) from exc
    parsed = parse_system_one_response("system-one", raw)
    check_choice_options(questions, parsed.answers)
    return parsed


def translate_status(status_code: int, content: bytes, message: str) -> JevError | None:
    """Translate an error status and its body to a JevError subclass.

    A 4xx body whose `detail.error_type` is `max_tokens_exceeded` becomes
    JevMaxTokensExceededError. One live call returned that marker with 400.
    Source: https://github.com/Alberto-Codes/judgevet/issues/39#issuecomment-5825759575.
    A vLLM prompt length hint leaves the exception type unchanged.
    Source: https://github.com/Alberto-Codes/judgevet/issues/393.

    Args:
        status_code: The HTTP status code of the response.
        content: The raw error response body.
        message: The status line the error message starts with.

    Returns:
        A JevError instance for every non-success status, with specialized
        subclasses for the mapped errors. None for successful 200-299 statuses.

    HTTP status classes follow RFC 9110.
    Source: https://www.rfc-editor.org/rfc/rfc9110.html#section-15.
    """
    error_message, error_type = _read_error_detail(status_code, content, message)

    if status_code == JevError.HTTP_STATUS_429_TOO_MANY_REQUESTS:
        return JevRateLimitError(error_message, status_code)
    elif status_code in (
        JevError.HTTP_STATUS_401_UNAUTHORIZED,
        JevError.HTTP_STATUS_403_FORBIDDEN,
    ):
        return JevAuthError(error_message, status_code)
    elif JevError.HTTP_STATUS_400_MIN <= status_code < JevError.HTTP_STATUS_500_MIN:
        if error_type == JevMaxTokensExceededError.WIRE_ERROR_TYPE:
            return JevMaxTokensExceededError(error_message, status_code)
        return JevRequestError(error_message, status_code)
    elif status_code >= JevError.HTTP_STATUS_500_MIN:
        return JevServiceError(error_message, status_code)
    return (
        None
        if HTTPStatus.OK <= status_code < HTTPStatus.MULTIPLE_CHOICES
        else JevError(error_message, status_code)
    )
