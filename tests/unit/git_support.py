"""Isolate disposable Git repositories from the checkout running the hooks.

Examples:
    ```python
    from tests.unit.git_support import fixture_git_env

    assert "GIT_INDEX_FILE" not in fixture_git_env()
    ```

See Also:
    - [tests.unit.test_harness_build][]: Exercise a temporary checkout.
    - [tests.unit.pre_commit_home_support][]: Install hooks in a seed repository.
"""

import os


def fixture_git_env() -> dict[str, str]:
    """Drop the calling hook's Git settings before targeting a different repo.

    Returns:
        A copy of the environment without inherited Git variables.
    """
    return {
        key: value for key, value in os.environ.items() if not key.startswith("GIT_")
    }
