---
status: draft
---

# Check Nemotron Decision through vLLM

Status: **draft**.

Connect judgevet directly when vLLM serves NVIDIA Nemotron 3.5 Decision
8B BF16 at [System One](https://github.com/vllm-project/vllm/blob/28813522cd95f1b49abcffa2d9a47616b507893e/docs/models/structured_decisions_models.md#nemotronfordecision).
For a chat model such as Gemma, use the
[typevet provider bridge](use-a-self-hosted-provider.md#choose-a-backend)
to score options from token probabilities.

## Select the server

Start the [typevet serving recipe](https://github.com/Alberto-Codes/typevet/issues/472#issuecomment-7861493078)
on an idle GPU. Use the unpacked layout `state_sees_own_question` and
a 2,048-token limit. The [original 4090 run](https://github.com/Alberto-Codes/judgevet/issues/375#issuecomment-7860067762)
shows how packing changed the Score distribution.

Set `JUDGEVET_NEMOTRON_KEY` in a separate Bash shell through your secret manager.
Use the dedicated server key. Keep tracing off. Use a loopback address,
an SSH tunnel to loopback or a trusted HTTPS host. Supply the server root
without `/v1`. Use the alias that the server advertises at `/v1/models`.

## Check limits before a Python call

Pass `profile=NEMOTRON_PROFILE` to either HTTP adapter to check question counts.
Import the profile from `judgevet.domain.provider_profiles`.
The [profile limits](../reference/compatibility.md) apply to the tested checkpoint and server.
The profile leaves the model and the [confidence rule](use-policy-library.md#replay-confidence) unchanged.

## Run the installed clients

Run this block from a judgevet checkout with uv and Python 3.12 or newer.
It builds and installs the wheel with the MCP extra in a temporary environment.
The tests send only synthetic questions. The checks include an oversized
request for servers configured with up to 32,768 tokens.

```bash
(
  set -eu
  : "${JUDGEVET_NEMOTRON_KEY:?Set the dedicated server key first}"
  export JUDGEVET_NEMOTRON_KEY
  export JUDGEVET_NEMOTRON_URL=http://127.0.0.1:8375
  export JUDGEVET_NEMOTRON_MODEL=nemotron
  D=$(mktemp -d)
  trap 'rm -r -- "$D"' EXIT
  UV_PROJECT_ENVIRONMENT="$D/venv" uv run --locked --extra mcp --no-editable \
    python -m pytest -m live -q -x -rs --no-showlocals --show-capture=no \
    tests/live/test_nemotron_live.py
)
```

The synchronous and asynchronous adapters run the provider conformance tests.
The installed CLI uses `--model nemotron`. The installed `judgevet-mcp` server
reads `JEV_API__DEFAULT_MODEL=nemotron`. Both children get the selected root
as `JEV_API__BASE_URL` and the dedicated key as `JEV_API__KEY`.

Check that all text tests pass. Only the four media tests should skip.
The test checks question names, Noul P(true), Choice options, the Score
legend and expected value, confidence, token counts and the model alias.
A failed rule gives [CLI exit 3](use-cli-policy.md) and an MCP policy result
of `fail`. A service failure gives CLI exit 1 and an MCP tool error.

If every test skips, check the three environment variables. If setup fails,
check `/health`, the server key and the alias. An unavailable endpoint or
a wrong alias must fail after you opt in. Run the default suite without
`-m live` to stay offline.
