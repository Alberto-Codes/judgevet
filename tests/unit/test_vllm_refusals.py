"""Check value-free HTTP diagnostics for the vLLM System One refusals.

The fixtures follow https://github.com/Alberto-Codes/judgevet/issues/393.
They replace request values with a synthetic canary.

Examples:
    ```bash
    uv run pytest -q tests/unit/test_vllm_refusals.py
    ```

See Also:
    - [judgevet.adapters.outbound.response_translation][]
"""

import asyncio
import json

import httpx2
import pytest

from judgevet import (
    AsyncHTTPSystemOneAdapter,
    HTTPSystemOneAdapter,
    JevMaxTokensExceededError,
    JevRequestError,
)
from judgevet.adapters.outbound.response_translation import translate_status

pytestmark = pytest.mark.unit

CANARY = "private-value"
EMPTY = "questions: needs at least one question"
ERROR = {"message": EMPTY, "type": "BadRequestError", "param": None, "code": 400}


@pytest.mark.parametrize("asynchronous", [False, True])
@pytest.mark.parametrize(
    "message,reason",
    [
        (EMPTY, "Supply at least one question"),
        (
            f"question '{CANARY}': choice criteria must map option names to a description or null",
            "Check the Choice criteria",
        ),
        (
            f"unknown question type '{CANARY}'; supported: ['choice', 'noul', 'score']",
            "Use a supported question type",
        ),
        (
            f"question '{CANARY}': at most 256 options for this model",
            "Reduce the number of options",
        ),
        (
            (
                f"question '{CANARY}': 5755 prompt tokens exceed max_model_len - 1=2047; "
                "a prompt is read in one step and is not truncated"
            ),
            "Shorten the prompt",
        ),
    ],
)
def test_refusal(
    asynchronous: bool, message: str, reason: str, caplog: pytest.LogCaptureFixture
) -> None:
    """Each adapter reports only the fixed reason and preserves the exception."""

    def respond(request: httpx2.Request) -> httpx2.Response:
        """Return the synthetic refusal for either adapter.

        Args:
            request: The outgoing request, unused.

        Returns:
            A nested error containing the test message.
        """
        return httpx2.Response(400, json={"error": {**ERROR, "message": message}})

    transport = httpx2.MockTransport(respond)

    async def call_async() -> None:
        """Send one request through the async adapter."""
        async with AsyncHTTPSystemOneAdapter(
            api_key=CANARY, transport=transport
        ) as port:
            await port.system_one(state=CANARY, questions={})

    with pytest.raises(JevRequestError) as caught:
        if asynchronous:
            asyncio.run(call_async())
        else:
            with HTTPSystemOneAdapter(api_key=CANARY, transport=transport) as port:
                port.system_one(state=CANARY, questions={})
    error = caught.value
    assert type(error) is JevRequestError
    assert error.status_code == 400
    assert error.retryable is False
    assert CANARY not in str(error) + repr(error) + caplog.text
    assert str(error).endswith(f"; {reason} (status 400)")


@pytest.mark.parametrize(
    "changes",
    [
        {"input": CANARY},
        {"code": "400"},
        {"code": 400.0},
        {"code": 401},
        {"param": CANARY},
        {"type": "Unknown"},
        {"message": {"input": CANARY}},
        {"message": f"{EMPTY}\n{CANARY}"},
        {"message": f"{CANARY} max_tokens_exceeded"},
        {"message": f"question '{CANARY}': at most 999 options for this model"},
        {"message": f"question '{'x' * 257}': at most 256 options for this model"},
        {"message": f"question '{CANARY}\n': at most 256 options for this model"},
    ],
)
def test_unknown_refusal(changes: dict[str, object]) -> None:
    """Unknown shapes and near matches keep the original status line."""
    body = json.dumps({"error": {**ERROR, **changes}}).encode()
    error = translate_status(400, body, "Rejected")
    assert type(error) is JevRequestError
    assert str(error) == "Rejected (status 400)"


def test_conflicting_status_and_detail() -> None:
    """A nested refusal applies only to HTTP 400 without a Jev detail."""
    body = json.dumps({"error": ERROR}).encode()
    assert str(translate_status(422, body, "Invalid")) == "Invalid (status 422)"
    detail = {"error_type": "max_tokens_exceeded"}
    conflict = json.dumps({"detail": detail, "error": ERROR}).encode()
    error = translate_status(400, conflict, "Rejected")
    assert type(error) is JevMaxTokensExceededError
    assert str(error) == "Rejected; max_tokens_exceeded (status 400)"
