"""Replay two Choice distributions with different confidence definitions offline.

The inputs are synthetic except for the Jev numbers from
https://github.com/Alberto-Codes/judgevet/issues/187 (labels uppercased).
See the sources and assumptions in the Python policy guide:
https://alberto-codes.github.io/judgevet/how-to/use-policy-library/#replay-confidence

Examples:
    ```bash
    python examples/replay_confidence.py
    ```

See Also:
    - [judgevet.policy][]
    - [judgevet.domain.answers.ChoiceAnswer][]
"""

from collections.abc import Iterator

from judgevet import Choice, ChoiceAnswer
from judgevet.policy import ChoiceRule, Policy, evaluate_policy, validate_policy

QUESTIONS = {"q": Choice(criteria={"A": "First option", "B": "Second option"})}


def replay_cases() -> Iterator[tuple[str, str, ChoiceAnswer, float]]:
    """Keep the selected option and distribution fixed within each pair.

    Yields:
        Provider, confidence definition, answer and inclusive confidence floor.
    """
    synthetic = {"A": 0.90, "B": 0.10}
    # Transformers 5.23.0 measures the fraction above a uniform baseline.
    uniform = 1 / len(synthetic)
    above_uniform = (synthetic["A"] - uniform) / (1 - uniform)
    for floor in (0.80, 0.85, 0.90, 0.91):
        yield "vLLM", "Winning probability", ChoiceAnswer("A", 0.90, synthetic), floor
        yield (
            "Transformers",
            "Above uniform",
            ChoiceAnswer("A", above_uniform, synthetic),
            floor,
        )

    recorded = {"A": 0.95, "B": 0.05}
    for floor in (0.89, 0.90, 0.95, 0.96):
        yield "Jev", "Historical observation", ChoiceAnswer("A", 0.89, recorded), floor
        yield (
            "typevet",
            "Selected probability",
            ChoiceAnswer("A", recorded["A"], recorded),
            floor,
        )


def main() -> None:
    """Evaluate each answer with the same Choice rule at each floor."""
    print("Provider | Definition | Choice | P(A)/P(B) | Confidence | Floor | Result")
    for provider, definition, answer, floor in replay_cases():
        rule = ChoiceRule("q", "A", min_confidence=floor)
        policy = validate_policy(Policy((rule,)), QUESTIONS)
        report = evaluate_policy(policy, {"q": answer})
        result = "pass" if report.passed else "fail"
        probabilities = answer.probabilities
        print(
            f"{provider} | {definition} | {answer.choice} | "
            f"{probabilities['A']:.2f}/{probabilities['B']:.2f} | "
            f"{answer.confidence:.2f} | {floor:.2f} | {result}"
        )


if __name__ == "__main__":
    main()
