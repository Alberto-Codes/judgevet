# Contributing to judgevet

Start with an issue describing the problem, expected behavior and a reproducible
check. Keep credentials and private inputs out of public reports. Report
vulnerabilities through the private route in [SECURITY.md](SECURITY.md#report-a-vulnerability).

## How changes land

Everyone, including the owner, uses a pull request to change `main`.
Discuss the change on an issue first. Opening an issue does not grant
commit or publication access.

1. Start a topic branch from current `origin/main`. Run the local hooks
   [described below](#set-up-once-keep-the-gates-enabled) and push the branch.
2. Open a PR against `main` with a Conventional Commit title and the issue
   reference. Review the diff and resolve all review threads.
3. Check the reviewed head with `gh pr checks "$PR" --required --watch`.
   Require success for `checks`, `lint`, `test`, `provider-artifacts`, `sbom`
   and CodeQL's `analyze`. If the head changes, review the new revision.
4. Squash-merge with `gh pr merge "$PR" --squash --match-head-commit "$HEAD_SHA"`.
   Use the reviewed commit ID for `HEAD_SHA`. Preserve issue footers and
   attribution in the squash message. Verify CI on the resulting main commit.

The commit-message gate checks an author allowlist in
[pyproject.toml](pyproject.toml). Do not impersonate an allowed author, bypass
the gate or change the list merely to make your commit pass. Contributors
without repository authorization can provide reproductions and proposed changes
through the issue for maintainer review.

Release-please PRs run the same checks. Preserve their generated bodies and
follow the additional [release procedure](docs/maintainers/cut-a-release.md).

## Set up once, keep the gates enabled

Follow the canonical [contributor setup](docs/maintainers/contributor-setup.md).
It covers prerequisites, the cold-clone sequence, test selection and recovery.
Install all three hook stages first: `pre-commit`, `pre-push` and `commit-msg`.
Ordinary setup and the default tests need no live API credentials.

Run the [complete gate stages](docs/maintainers/contributor-setup.md#run-the-gates)
before declaring work ready. Assign one mechanical validation owner under the
[delegation procedure](docs/maintainers/delegate-work.md#validation-ownership).
Reuse evidence only while its relevant inputs remain unchanged. Required hooks
still run at actual commit and push. Fix the cause of a failure. Never silence a gate,
weaken an architecture contract, lower coverage or skip a hook. A focused check
cannot replace the complete stages. Fixing one gate must not break another.

## Define and prove one deliverable

Record the acceptance contract on the issue before behavioral implementation.
Write its test first and record the failing command and output. Check that
it fails for the missing behavior rather than a broken fixture. Keep the test
and implementation in the same round. Preserve existing tests and provide
an independent failure proof before claiming success.

Workers finish their assigned deliverable and stop. Supervisors continue each
authorized slice until the goal reaches its agreed outcome. Require fresh
independent acceptance of supervisor contributions as well as worker changes.
Edit the [verification ledger](docs/reference/verification-ledger.md) only
when a cited call changes a claim. Test counts, coverage and gate state come
from the gate run, not a file. Synthetic tests do not verify live service behavior. Keep unseen
responses and untested models explicitly unverified.

Preserve unrelated workspace changes. Keep MCP dependencies in the optional
adapter and the domain free of IO. Follow the [repository rules](AGENTS.md)
for architecture, size limits, attribution and evidence requirements.

Every new module needs its docstring sections on the first pass, including
runnable `Examples:` and cross-referenced `See Also:` sections. Classes need
`Attributes:`; functions need the relevant `Args:`, `Returns:`
and `Raises:` sections. Ruff and docvet both apply. Follow the
[writing guide](docs/maintainers/writing-guide.md) and canonical glossary.

## Write factual commits

Use Conventional Commits with this closed type vocabulary:

`feat`, `fix`, `docs`, `refactor`, `test`, `chore`, `perf`, `build`, `ci`.

Use a subject such as `docs: explain contributor setup`. Reference the issue
in the message. A commit that finishes an issue uses the footer `Closes #N`;
an incomplete contribution uses `Refs #N`. GitHub closes finished issues from
the pushed commit. Do not replace that link with a manual issue closure.

Local-model attribution is factual and per commit. Use `Specified-By` only
when that model produced the issue-hosted specification. Use `Generated-By`
only when that model wrote the implementation. Keep the roles separate. Follow the exact
[attribution rules](AGENTS.md#commits); do not add an unearned trailer.
