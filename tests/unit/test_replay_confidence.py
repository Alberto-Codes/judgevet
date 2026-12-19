"""Check each offline confidence replay row against the expected policy outcome.

Examples:
    ```bash
    uv run pytest -q tests/unit/test_replay_confidence.py
    ```

See Also:
    - [judgevet.policy][]
"""

import runpy
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


def test_replay_confidence(capsys: pytest.CaptureFixture[str]) -> None:
    """Check both splits, inclusive floors and the shared pass and fail controls."""
    example = Path(__file__).resolve().parents[2] / "examples" / "replay_confidence.py"
    runpy.run_path(str(example), run_name="__main__")
    assert capsys.readouterr().out.splitlines() == [
        "Provider | Definition | Choice | P(A)/P(B) | Confidence | Floor | Result",
        "vLLM | Winning probability | A | 0.90/0.10 | 0.90 | 0.80 | pass",
        "Transformers | Above uniform | A | 0.90/0.10 | 0.80 | 0.80 | pass",
        "vLLM | Winning probability | A | 0.90/0.10 | 0.90 | 0.85 | pass",
        "Transformers | Above uniform | A | 0.90/0.10 | 0.80 | 0.85 | fail",
        "vLLM | Winning probability | A | 0.90/0.10 | 0.90 | 0.90 | pass",
        "Transformers | Above uniform | A | 0.90/0.10 | 0.80 | 0.90 | fail",
        "vLLM | Winning probability | A | 0.90/0.10 | 0.90 | 0.91 | fail",
        "Transformers | Above uniform | A | 0.90/0.10 | 0.80 | 0.91 | fail",
        "Jev | Historical observation | A | 0.95/0.05 | 0.89 | 0.89 | pass",
        "typevet | Selected probability | A | 0.95/0.05 | 0.95 | 0.89 | pass",
        "Jev | Historical observation | A | 0.95/0.05 | 0.89 | 0.90 | fail",
        "typevet | Selected probability | A | 0.95/0.05 | 0.95 | 0.90 | pass",
        "Jev | Historical observation | A | 0.95/0.05 | 0.89 | 0.95 | fail",
        "typevet | Selected probability | A | 0.95/0.05 | 0.95 | 0.95 | pass",
        "Jev | Historical observation | A | 0.95/0.05 | 0.89 | 0.96 | fail",
        "typevet | Selected probability | A | 0.95/0.05 | 0.95 | 0.96 | fail",
    ]
