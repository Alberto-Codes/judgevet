"""Check a request against the documented limits of one compatible server.

A provider profile records the question limits a server documents. The Jev
API has no 26-option maximum, so a profile is opt-in. A caller passes one to
the hosted adapter or the fakes. `check_profile` refuses a breach before any
request. The refusal names the profile and the broken rule. A criteria
breach also names the question key. It omits criteria text and option labels.

Attributes:
    NEMOTRON_PROFILE (ProviderProfile): Count limits for Nemotron 3.5
        Decision 8B BF16 on vLLM. See the measured boundaries at
        https://github.com/Alberto-Codes/judgevet/issues/255#issuecomment-7861309207.
    OLLAMA_PROFILE (ProviderProfile): Ollama's `POST /v1/systemone` limits,
        per https://docs.ollama.com/api/systemone, verified on v0.35.1.

Examples:
    ```python
    from judgevet.domain.provider_errors import ProviderRequestError
    from judgevet.domain.provider_profiles import OLLAMA_PROFILE, check_profile
    from judgevet.domain.questions import Choice

    check_profile({"queue": Choice(criteria={"a": "A", "b": "B"})}, OLLAMA_PROFILE)
    try:
        check_profile({"queue": Choice(criteria={"a": "A"})}, OLLAMA_PROFILE)
    except ProviderRequestError as exc:
        assert "'ollama'" in str(exc)
    else:
        raise AssertionError("a one-option Choice must raise")
    ```

See Also:
    - [judgevet.domain.questions][]: The Choice and Score questions it checks
    - [judgevet.domain.provider_errors.ProviderRequestError][]: The refusal
    - [judgevet.domain.choice_options][]: The key truncation it follows
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from judgevet.domain.provider_errors import ProviderRequestError
from judgevet.domain.questions import Choice, Score

__all__ = ["NEMOTRON_PROFILE", "OLLAMA_PROFILE", "ProviderProfile", "check_profile"]


@dataclass(frozen=True)
class ProviderProfile:
    """The documented question limits of one compatible server.

    Attributes:
        name (str): The profile name the refusal message carries.
        choice_options (tuple[int, int]): Inclusive minimum and maximum
            number of Choice options.
        score_levels (tuple[int, int]): Inclusive minimum and maximum number
            of Score levels.
        text_criteria_only (bool): True when every Choice or Score
            description must be text. A Choice label with no description
            passes.
        source_url (str): The page that documents the limits.
        verified_version (str): The server version a call verified.
        max_questions (int | None): Inclusive limit on named questions in
            one request. None leaves the count unchecked.

    Examples:
        ```python
        profile = ProviderProfile("demo", (2, 4), (2, 4), False, "https://x", "v1")
        assert profile.choice_options == (2, 4)
        ```
    """

    name: str
    choice_options: tuple[int, int]
    score_levels: tuple[int, int]
    text_criteria_only: bool
    source_url: str
    verified_version: str
    max_questions: int | None = None


NEMOTRON_PROFILE = ProviderProfile(
    name="nemotron-3.5-decision-8b-bf16",
    choice_options=(1, 256),
    score_levels=(2, 256),
    text_criteria_only=False,
    source_url="https://github.com/Alberto-Codes/judgevet/issues/255#issuecomment-7861309207",
    verified_version="vllm@28813522cd95f1b49abcffa2d9a47616b507893e",
    max_questions=512,
)
"""Counts for checkpoint cb83b363. The server still checks text and token limits."""


OLLAMA_PROFILE = ProviderProfile(
    name="ollama",
    choice_options=(2, 26),
    score_levels=(2, 26),
    text_criteria_only=True,
    source_url="https://docs.ollama.com/api/systemone",
    verified_version="v0.35.1",
)
"""Ollama's decision-model limits: 2 to 26 options and levels, text only."""


def _descriptions(question: Any) -> tuple[str, list[Any]] | None:
    """Return the question kind and its criteria descriptions.

    Args:
        question: A typed question or a raw question mapping.

    Returns:
        `("choice", descriptions)` or `("score", descriptions)`, or None for
        a Noul or for a question whose criteria cannot be counted.
    """
    if isinstance(question, Choice):
        return "choice", list(question.criteria.values())
    if isinstance(question, Score):
        return "score", list(question.criteria)
    if not isinstance(question, Mapping):
        return None
    kind = question.get("type")
    criteria = question.get("criteria")
    if kind == "choice" and isinstance(criteria, Mapping):
        return "choice", list(criteria.values())
    if kind == "score" and isinstance(criteria, Sequence):
        return None if isinstance(criteria, str) else ("score", list(criteria))
    return None


def _breach(kind: str, descriptions: list[Any], profile: ProviderProfile) -> str:
    """Return the value-free rule the descriptions break, or an empty string.

    Args:
        kind: `choice` or `score`.
        descriptions: The question's criteria descriptions.
        profile: The profile to check against.

    Returns:
        A short rule description, or an empty string when the question passes.
    """
    low, high = profile.choice_options if kind == "choice" else profile.score_levels
    noun = "option" if kind == "choice" else "level"
    if not low <= len(descriptions) <= high:
        return f"its {noun} count is outside {low} to {high}"
    allowed = (str, type(None)) if kind == "choice" else (str,)
    if profile.text_criteria_only and not all(
        isinstance(entry, allowed) for entry in descriptions
    ):
        return "a criteria description is not text"
    return ""


def check_profile(
    questions: Mapping[str, Any], profile: ProviderProfile | None
) -> None:
    """Refuse a request that breaks the profile's limits.

    Every named question counts toward the request limit. Only Choice and
    Score questions with countable criteria have per-question checks.
    Instructions go unchecked. A None profile checks nothing.

    Args:
        questions: Question names mapped to typed or raw questions.
        profile: The server profile, or None for no check.

    Raises:
        ProviderRequestError: If the request exceeds the question limit. Also raised if
            a Choice or Score count falls outside its
            range, or a text-only profile receives a non-text description.
    """
    if profile is None:
        return
    if profile.max_questions is not None and len(questions) > profile.max_questions:
        noun = "question" if profile.max_questions == 1 else "questions"
        raise ProviderRequestError(
            f"The {profile.name!r} provider profile allows at most "
            f"{profile.max_questions} {noun} per request"
        )
    for name, question in questions.items():
        found = _descriptions(question)
        if found is None:
            continue
        rule = _breach(*found, profile)
        if rule:
            raise ProviderRequestError(
                f"Question {name[:80]!r} breaks the {profile.name!r} "
                f"provider profile: {rule}"
            )
