"""Replay saved Choice confidences across Python, CLI and MCP offline.

Examples:
    ```bash
    uv run pytest -q tests/unit/test_confidence_parity.py
    ```

See Also:
    - [judgevet.policy][]: Shared policy evaluator.
    - [judgevet.testing][]: Scripted provider.
"""

import asyncio
import json
from pathlib import Path

import pytest
from mcp.types import CallToolRequestParams, CallToolResult
from typer.testing import CliRunner, Result

from examples.replay_confidence import QUESTIONS, replay_cases
from judgevet import ChoiceAnswer
from judgevet.adapters.inbound.cli import create_cli_app
from judgevet.adapters.inbound.mcp import create_mcp_server
from judgevet.policy import (
    ChoiceRule,
    Policy,
    PolicyAnswerError,
    evaluate_policy,
    validate_policy,
)
from judgevet.ports import SystemOnePort
from judgevet.providers import ProviderTransportError
from judgevet.testing import FakeSystemOnePort
from tests.unit.test_cli_provider import RecordingProvider
from tests.unit.test_mcp_entrypoint import RecordingPort
from tests.unit.test_mcp_provider_policy import STATE

pytestmark = pytest.mark.unit
MODEL = "fixture-requested"
WIRE = {"q": {"type": "choice", "criteria": QUESTIONS["q"].criteria}}
PASSING_FLOORS = {
    "vLLM": {0.80, 0.85, 0.90},
    "Transformers": {0.80},
    "Jev": {0.89},
    "typevet": {0.89, 0.90, 0.95},
}


def _python(port: SystemOnePort, floor: float) -> bool:
    """Apply the single validated Choice rule to the provider response.

    Args:
        port: Injected provider.
        floor: Inclusive confidence floor.

    Returns:
        The decision on the Choice rule.
    """
    policy = validate_policy(
        Policy((ChoiceRule("q", "A", min_confidence=floor),)), QUESTIONS
    )
    response = port.system_one(STATE, QUESTIONS, MODEL)
    report = evaluate_policy(policy, response.answers)
    (rule,) = report.rules
    assert rule.question == "q"
    assert report.passed is rule.passed
    return rule.passed


def _adapters(
    port: SystemOnePort, floor: float, tmp_path: Path
) -> tuple[Result, CallToolResult]:
    """Send the same JSON rule and fixture to both application entry points.

    Args:
        port: Injected provider.
        floor: Inclusive confidence floor.
        tmp_path: Directory for the CLI policy file.

    Returns:
        The CLI invocation result and the MCP tool response.
    """
    predicate = {"choice": "A", "confidence": {"min": floor}}
    policy = {"rules": [{"question": "q", "pass": predicate}]}
    path = tmp_path / "policy.json"
    path.write_text(json.dumps(policy), encoding="utf-8")
    args = [
        json.dumps(STATE),
        json.dumps(WIRE),
        "--model",
        MODEL,
        "--json",
        "--policy",
        str(path),
    ]
    cli = CliRunner().invoke(create_cli_app(port=port), args)

    async def call() -> CallToolResult:
        """Invoke the policy tool within the server lifetime.

        Returns:
            The MCP tool response.
        """
        server = create_mcp_server(port, model=MODEL)
        params = CallToolRequestParams(
            name="evaluate_policy",
            arguments={"state": STATE, "questions": WIRE, "policy": policy},
        )
        async with server.lifespan(server):
            return await server._request_handlers["tools/call"].handler(None, params)

    return cli, asyncio.run(call())


@pytest.mark.parametrize("provider,definition,answer,floor", list(replay_cases()))
def test_confidence_parity(
    tmp_path: Path, provider: str, definition: str, answer: ChoiceAnswer, floor: float
) -> None:
    """Check each saved verdict against its own expectation before comparing."""
    expected = floor in PASSING_FLOORS[provider]
    verdict = "pass" if expected else "fail"
    port = FakeSystemOnePort(answers={"q": answer})
    python_pass = _python(port, floor)
    cli, mcp = _adapters(port, floor, tmp_path)
    assert python_pass is expected, definition
    assert cli.exit_code == (0 if expected else 3), cli.output
    cli_policy = json.loads(cli.stdout)["policy"]
    assert cli_policy["result"] == verdict
    assert not mcp.is_error
    assert mcp.structured_content is not None
    mcp_policy = mcp.structured_content["policy"]
    assert mcp_policy["result"] == verdict
    for policy in (cli_policy, mcp_policy):
        (rule,) = policy["rules"]
        assert rule["question"] == "q"
        assert rule["pass"] is expected
    assert (
        python_pass == cli_policy["rules"][0]["pass"] == mcp_policy["rules"][0]["pass"]
    )
    assert len(port.calls) == 3


@pytest.mark.parametrize(
    "port,error,message",
    [
        (RecordingPort(), PolicyAnswerError, "missing answer"),
        (
            RecordingProvider(fail=True),
            ProviderTransportError,
            "synthetic transport failure",
        ),
    ],
)
def test_confidence_parity_errors(
    tmp_path: Path, port: SystemOnePort, error: type[Exception], message: str
) -> None:
    """A missing answer or a transport failure must never produce a verdict."""
    with pytest.raises(error, match=message):
        _python(port, 0.85)
    cli, mcp = _adapters(port, 0.85, tmp_path)
    assert cli.exit_code == 1
    assert cli.stdout == ""
    assert message in json.loads(cli.stderr)["error"]
    assert mcp.is_error
    assert not mcp.structured_content
    (block,) = mcp.content
    assert block.type == "text" and message in block.text
