"""Exercise the installed text clients against an explicit vLLM System One root.

Source: https://github.com/Alberto-Codes/judgevet/issues/375#issuecomment-7860067762
Source: https://github.com/vllm-project/vllm/blob/28813522cd95f1b49abcffa2d9a47616b507893e/docs/models/structured_decisions_models.md
Source: https://github.com/vllm-project/vllm/blob/28813522cd95f1b49abcffa2d9a47616b507893e/vllm/entrypoints/openai/decisions/question_types.py

Examples:
    With the explicit settings in the Nemotron guide:

    ```bash
    python -m pytest -m live tests/live/test_nemotron_live.py
    ```

See Also:
    - [judgevet.testing.conformance][]: Inherited sync and async rules.
    - [judgevet.adapters.outbound.http][]: Clients under test.
"""

import importlib
import json
import os
import re
import sys
import sysconfig
from collections.abc import Generator
from pathlib import Path
from typing import Any, TextIO

import anyio
import httpx2
import pytest

import judgevet
from judgevet import (
    AsyncHTTPSystemOneAdapter,
    HTTPSystemOneAdapter,
    JevRequestError,
    RetryPolicy,
)
from judgevet.adapters.outbound.request_body import wire_question
from judgevet.domain.response import SystemOneResponse
from judgevet.domain.response_parser import parse_system_one_response
from judgevet.providers import AsyncProviderFactory, ProviderFactory
from judgevet.testing.conformance import (
    CONFORMANCE_QUESTIONS,
    CONFORMANCE_STATE,
    BaseAsyncProviderConformance,
    BaseProviderConformance,
)
from scripts.smoke_release import run_process

pytestmark = pytest.mark.live
URL = "JUDGEVET_NEMOTRON_URL"
MODEL = "JUDGEVET_NEMOTRON_MODEL"
KEY = "JUDGEVET_NEMOTRON_KEY"
BIN = Path(sys.executable).parent
CLOSED = "http://127.0.0.1:9"
UNKNOWN_MODEL = "judgevet-missing-model"
QUESTIONS = {name: wire_question(q) for name, q in CONFORMANCE_QUESTIONS.items()}


def _client() -> httpx2.Client:
    """Build a client for direct checks without proxy or redirect discovery.

    Returns:
        A caller-owned HTTP client for the explicit root.
    """
    return httpx2.Client(
        base_url=os.environ[URL],
        headers={"Authorization": "Bearer " + os.environ[KEY]},
        trust_env=False,
        timeout=30,
    )


@pytest.fixture(scope="module", autouse=True)
def _require_nemotron() -> Generator[None]:
    """Require an installed wheel and a healthy server when opted in.

    Yields:
        A test scope that ignores ambient proxy and Jev settings.

    Raises:
        pytest.fail.Exception: If server readiness or model discovery fails.
    """
    if not any(name in os.environ for name in (URL, MODEL, KEY)):
        pytest.skip("Set the three JUDGEVET_NEMOTRON variables to opt in.")
    if not all(os.environ.get(name, "").strip() for name in (URL, MODEL, KEY)):
        pytest.fail("Set JUDGEVET_NEMOTRON_URL, MODEL and KEY together.", pytrace=False)
    if not re.fullmatch(
        r"(?:http://(?:127\.0\.0\.1|localhost)|https://[A-Za-z0-9.-]+)(?::[0-9]{1,5})?/?",
        os.environ[URL],
    ):
        pytest.fail("Use a loopback or trusted HTTPS server root.", pytrace=False)
    if (
        not Path(judgevet.__file__)
        .resolve()
        .is_relative_to(Path(sysconfig.get_path("purelib")).resolve())
    ):
        pytest.fail("Install the wheel with --no-editable.", pytrace=False)
    with pytest.MonkeyPatch.context() as patch:
        for name in list(os.environ):
            if name.upper().startswith(("JEV_", "TYPESAFE_")) or name.upper().endswith(
                "_PROXY"
            ):
                patch.delenv(name)
        # Let tests/conftest.py scrub the dedicated key from failed reports.
        patch.setenv("JEV_API__KEY", os.environ[KEY])
        try:
            with _client() as client:
                client.get("/health", timeout=5).raise_for_status()
                models = client.get("/v1/models", timeout=5).raise_for_status().json()
                advertised = any(
                    item["id"] == os.environ[MODEL] for item in models["data"]
                )
        except (httpx2.HTTPError, ValueError, KeyError, TypeError):
            raise pytest.fail.Exception(
                "Check server readiness, model discovery and authentication.",
                pytrace=False,
            ) from None
        if not advertised:
            pytest.fail(
                "The server does not advertise the selected model.", pytrace=False
            )
        yield


class TestNemotronSync(BaseProviderConformance):
    """Run the unmodified sync kit with the selected model.

    Attributes:
        provider_model (fixture): Served alias.
        provider_factory (fixture): Fresh authenticated client per scope.
        failing_port (fixture): Closed loopback control with a dummy key.

    Examples:
        ```bash
        python -m pytest -m live tests/live/test_nemotron_live.py::TestNemotronSync
        ```
    """

    @pytest.fixture
    def provider_model(self) -> str:
        """Select the declared model.

        Returns:
            The served alias.
        """
        return os.environ[MODEL]

    @pytest.fixture
    def provider_factory(self) -> ProviderFactory:
        """Provide a client per kit scope.

        Returns:
            A factory for the selected server.
        """
        return lambda: HTTPSystemOneAdapter(
            api_key=os.environ[KEY],
            base_url=os.environ[URL],
            default_model=os.environ[MODEL],
        )

    @pytest.fixture
    def failing_port(self) -> Generator[HTTPSystemOneAdapter]:
        """Exercise transport failure without sending the server key.

        Yields:
            One client pointed at a closed loopback port.
        """
        with HTTPSystemOneAdapter(
            api_key="unused", base_url=CLOSED, retry=RetryPolicy(max_attempts=1)
        ) as adapter:
            yield adapter


class TestNemotronAsync(BaseAsyncProviderConformance):
    """Run the unmodified async kit with the selected model.

    Attributes:
        provider_model (fixture): Served alias.
        provider_factory (fixture): Fresh authenticated client per scope.
        failing_port (fixture): Closed loopback control with a dummy key.

    Examples:
        ```bash
        python -m pytest -m live tests/live/test_nemotron_live.py::TestNemotronAsync
        ```
    """

    @pytest.fixture
    def provider_model(self) -> str:
        """Select the declared model.

        Returns:
            The served alias.
        """
        return os.environ[MODEL]

    @pytest.fixture
    def provider_factory(self) -> AsyncProviderFactory:
        """Provide a client per kit scope.

        Returns:
            A factory for the selected server.
        """
        return lambda: AsyncHTTPSystemOneAdapter(
            api_key=os.environ[KEY],
            base_url=os.environ[URL],
            default_model=os.environ[MODEL],
        )

    @pytest.fixture
    def failing_port(self) -> Generator[AsyncHTTPSystemOneAdapter]:
        """Exercise transport failure without sending the server key.

        Yields:
            One client pointed at a closed loopback port.
        """
        adapter = AsyncHTTPSystemOneAdapter(
            api_key="unused", base_url=CLOSED, retry=RetryPolicy(max_attempts=1)
        )
        yield adapter
        anyio.run(adapter.aclose)


def _check_mixed(response: SystemOneResponse) -> None:
    """Check unpacked reads independently of model accuracy.

    Args:
        response: One parsed mixed response.
    """
    assert response.model == os.environ[MODEL]
    assert response.answers.keys() == CONFORMANCE_QUESTIONS.keys()
    assert response.usage.input_tokens is not None
    assert response.usage.input_tokens > 0
    assert response.usage.output_tokens == len(QUESTIONS)
    assert 0 <= response.nouls["conformance_noul"].noul <= 1
    choice = response.choices["conformance_choice"]
    score = response.scores["conformance_score"]
    assert set(choice.probabilities) == {"billing", "technical"}
    assert choice.probabilities[choice.choice] == max(choice.probabilities.values())
    assert score.legend == {0: "calm", 1: "concerned", 2: "angry"}
    assert score.probabilities.keys() == score.legend.keys()
    expected = sum(level * p for level, p in score.probabilities.items())
    assert score.score == pytest.approx(expected, abs=1e-5)
    for answer in (choice, score):
        values = answer.probabilities.values()
        assert all(0 <= p <= 1 for p in values)
        assert sum(values) == pytest.approx(1, abs=1e-5)
        assert answer.confidence == pytest.approx(max(values), abs=1e-5)


def test_noul_preserves_yes_probability() -> None:
    """Compare the parsed Noul to the same read's wire probabilities."""
    with _client() as client:
        data = (
            client.post(
                "/v1/systemone",
                json={
                    "state": "I lost my passport.",
                    "questions": QUESTIONS,
                    "model": os.environ[MODEL],
                },
            )
            .raise_for_status()
            .json()
        )
    response = parse_system_one_response("system-one", data)
    _check_mixed(response)
    raw = data["answers"]["conformance_noul"]
    p = raw["probabilities"]
    assert p["yes"] + p["no"] == pytest.approx(1)
    assert raw["confidence"] == pytest.approx(max(p["yes"], p["no"]))
    assert response.nouls["conformance_noul"].noul == p["yes"]


@pytest.mark.parametrize("case", ["empty-choice", "oversized", "unknown-model"])
def test_request_refusals(case: str) -> None:
    """Require a nonretryable client error for each invalid request.

    Args:
        case: The one request property to change.
    """
    state = " x" * 32769 if case == "oversized" else CONFORMANCE_STATE
    questions = (
        {"bad": {"type": "choice", "criteria": {}}}
        if case == "empty-choice"
        else QUESTIONS
    )
    model = UNKNOWN_MODEL if case == "unknown-model" else os.environ[MODEL]
    with (
        HTTPSystemOneAdapter(
            api_key=os.environ[KEY], base_url=os.environ[URL]
        ) as adapter,
        pytest.raises(JevRequestError) as error,
    ):
        adapter.system_one(state, questions, model=model)
    assert error.value.status_code == (404 if case == "unknown-model" else 400)
    assert not error.value.retryable


def _environment(model: str) -> dict[str, str]:
    """Build a fresh environment without inherited credentials or destinations.

    Args:
        model: The served alias or the unsupported model control.

    Returns:
        Child settings for the selected model.
    """
    return {
        "JEV_API__BASE_URL": os.environ[URL],
        "JEV_API__DEFAULT_MODEL": model,
        "JEV_API__KEY": os.environ[KEY],
        "JEV_API__MAX_ATTEMPTS": "1",
    }


def _check_policy(data: dict[str, Any], expected: str) -> None:
    """Check the CLI or MCP envelope and the one configured rule.

    Args:
        data: Structured output from the child.
        expected: Expected policy verdict.
    """
    _check_mixed(parse_system_one_response("system-one", data))
    assert data["policy"]["result"] == expected
    (rule,) = data["policy"]["rules"]
    assert rule["question"] == "conformance_noul"
    assert rule["pass"] is (expected == "pass")


@pytest.mark.e2e
@pytest.mark.parametrize(
    ("bound", "expected"), [("min", "pass"), ("max", "fail"), ("min", "error")]
)
def test_installed_policy(tmp_path: Path, bound: str, expected: str) -> None:
    """Distinguish a negative verdict from an unknown model on both tools.

    Args:
        tmp_path: Private working directory for both children.
        bound: Inclusive lower or upper bound on P(true).
        expected: Policy verdict or a service error.
    """
    policy = {
        "rules": [{"question": "conformance_noul", "pass": {"noul": {bound: 0.0}}}]
    }
    model = UNKNOWN_MODEL if expected == "error" else os.environ[MODEL]
    path = tmp_path / "policy.json"
    path.write_text(json.dumps(policy), encoding="utf-8")
    result = run_process(
        [
            str(BIN / "judgevet"),
            CONFORMANCE_STATE,
            json.dumps(QUESTIONS),
            "--model",
            model,
            "--policy",
            str(path),
            "--json",
        ],
        _environment(model),
        tmp_path,
        timeout=45,
    )
    assert result.returncode == {"pass": 0, "fail": 3, "error": 1}[expected]
    if expected == "error":
        assert not result.stdout
        assert "404" in json.loads(result.stderr)["error"]
    else:
        _check_policy(json.loads(result.stdout), expected)
    with Path(os.devnull).open("w") as log:
        anyio.run(_check_mcp, tmp_path, model, policy, expected, log)


async def _check_mcp(
    tmp_path: Path, model: str, policy: dict[str, Any], expected: str, log: TextIO
) -> None:
    """Call the installed MCP server over stdio with the same policy.

    Args:
        tmp_path: Private working directory for the server.
        model: The CLI model argument.
        policy: The CLI policy object.
        expected: Expected policy verdict.
        log: Private error stream for the child.
    """
    mcp = importlib.import_module("mcp")
    server = mcp.StdioServerParameters(
        command=str(BIN / "judgevet-mcp"), env=_environment(model), cwd=tmp_path
    )
    arguments = {"state": CONFORMANCE_STATE, "questions": QUESTIONS, "policy": policy}
    with anyio.fail_after(45):
        async with (
            mcp.stdio_client(server, errlog=log) as (read, write),
            mcp.ClientSession(read, write) as session,
        ):
            await session.initialize()
            result = await session.call_tool("evaluate_policy", arguments)
    if expected == "error":
        assert result.is_error is True
        assert result.structured_content is None
        (block,) = result.content
        assert block.type == "text" and "404" in block.text
        return
    assert result.is_error is False
    assert result.structured_content is not None
    _check_policy(result.structured_content, expected)
