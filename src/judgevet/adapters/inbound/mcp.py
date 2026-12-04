"""Inbound MCP stdio server.

This module provides the original judgment tools: ``ask_noul``,
``ask_choice``, and ``ask_score``. Each takes a state and an instruction,
then returns the corresponding answer as MCP structured content.
The evaluate_policy tool preserves keyed questions and returns a strict policy report.
The factory wires module-level schemas and handlers and resolves the optional
SDK only when a caller constructs a server. It passes the host-selected model
to a serialized worker dispatcher. The initialize result carries server
instructions: cross-tool guidance a client may add to the model's system
prompt. A launcher may replace the default text with its own, such as its
limits of use, and may append an addendum after a blank line.
Source: https://modelcontextprotocol.io/specification/2026-07-28/schema.
Claude Code truncates each server's instructions at 2,048 characters by
default, so the default text stays short and puts the purpose first.
Source: https://code.claude.com/docs/en/mcp.md.
The server lifespan owns the worker while the application retains ownership
of its borrowed provider.

The server was tested with MCP Python SDK v2.2.0. Its
[Server.run](https://github.com/modelcontextprotocol/python-sdk/blob/v2.2.0/src/mcp/server/lowlevel/server.py)
delegates to the
[compatibility loop](https://github.com/modelcontextprotocol/python-sdk/blob/v2.2.0/src/mcp/server/runner.py).
The client's first request selects the legacy initialization path or the modern
per-request-envelope path. judgevet's subprocess test exercises the legacy
[2025-03-26 lifecycle](https://modelcontextprotocol.io/specification/2025-03-26/basic/lifecycle):
initialize, list tools and call all three tools. The modern path has not been
exercised here. The floor ``mcp>=2.2`` reflects the tested SDK baseline.

Examples:
    ```python
    from judgevet.adapters.inbound.mcp import create_mcp_server
    from judgevet.adapters.outbound.http import HTTPSystemOneAdapter

    # The server takes a SystemOnePort, it does NOT construct an HTTP adapter
    port = HTTPSystemOneAdapter(api_key="your-key")
    server = create_mcp_server(port)

    # Run the server over stdio
    import anyio
    from mcp.server.stdio import stdio_server


    async def main():
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())


    try:
        anyio.run(main)
    finally:
        port.close()
    ```

    The SDK uses snake_case for Python attributes (``server_info``,
    ``structured_content``, ``is_error``) and camelCase for wire JSON fields
    (``serverInfo``, ``structuredContent``, ``isError``). See the tagged
    [SDK type definitions](https://github.com/modelcontextprotocol/python-sdk/blob/v2.2.0/src/mcp-types/mcp_types/_types.py).

See Also:
    - [judgevet.ports.SystemOnePort][]: Protocol definition
    - [judgevet.adapters.outbound.http][]: HTTP adapter implementation
    - [judgevet.domain.answers][]: Answer types
    - [judgevet.domain.response][]: Response types

Attributes:
    SERVER_NAME (str): The MCP server name.
    SERVER_VERSION (str): The MCP server version, sourced from installed distribution metadata.
    SERVER_INSTRUCTIONS (str): Default instructions sent in the initialize
        result when the launcher gives no replacement.

Note:
    ``mcp`` is an optional extra (``uv sync --extra mcp``). An import-linter
    contract forbids importing it in ``judgevet.domain``, ``judgevet.ports`` and
    ``judgevet.adapters.outbound``. Factory and stdio entrypoint are inbound
    adapters.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from functools import partial
from importlib import import_module
from importlib.metadata import version
from typing import Any

from judgevet.adapters.inbound.mcp_dispatch import ProviderDispatch, dispatch_for
from judgevet.adapters.inbound.mcp_handlers import (
    handle_ask_choice,
    handle_ask_noul,
    handle_ask_score,
)
from judgevet.adapters.inbound.mcp_policy import handle_evaluate_policy
from judgevet.adapters.inbound.mcp_schemas import (
    create_choice_tool,
    create_noul_tool,
    create_policy_tool,
    create_score_tool,
)
from judgevet.ports import SystemOnePort

SERVER_NAME = "judgevet-mcp"
"""str: The MCP server name."""

SERVER_VERSION = version("judgevet")
"""str: The MCP server version."""

SERVER_INSTRUCTIONS = (
    "judgevet answers judgment questions about a state. "
    "Each call sends the state to the configured judgment backend. "
    "Send no secret. "
    "Pick the tool by the decision. "
    "Use ask_noul to test one proposition. "
    "Use ask_choice to pick one of several unordered labels. "
    "Use ask_score to place the state on ordered levels. "
    "Use evaluate_policy to ask several questions under one acceptance rule. "
    "Write criteria that define each label or level in plain terms. "
    "Vague labels give vague answers. "
    "A probability or a confidence is not measured accuracy. "
    "The caller decides what to do with an answer. "
    "Each tool refuses unknown arguments. "
    "Send only the declared fields. "
    "Question design guide: "
    "https://alberto-codes.github.io/judgevet/explanation/judgments/"
)
"""str: Default server instructions; they do not repeat tool descriptions."""

__all__ = [
    "SERVER_INSTRUCTIONS",
    "SERVER_NAME",
    "SERVER_VERSION",
    "create_mcp_server",
    "server_instructions",
]


def server_instructions(
    addendum: str | None = None, *, instructions: str | None = None
) -> str:
    """Return the server instructions with an optional launcher addendum.

    Args:
        addendum: Provider facts a self-hosted launcher appends, or None.
        instructions: Consumer text that replaces the default text, or None
            to send ``SERVER_INSTRUCTIONS``.

    Returns:
        The default or replacement text, then a blank line and the addendum
        when one is given.

    Raises:
        TypeError: If the replacement or the addendum is given and is not a str.
    """
    if instructions is None:
        instructions = SERVER_INSTRUCTIONS
    elif not isinstance(instructions, str):
        raise TypeError("instructions must be a str")
    if addendum is None:
        return instructions
    if not isinstance(addendum, str):
        raise TypeError("instructions_addendum must be a str")
    return f"{instructions}\n\n{addendum}"


async def _list_tools(mcp_types: Any, ctx: Any, params: Any | None) -> Any:
    """Return the original judgment schemas plus the keyed policy tool.

    Args:
        mcp_types: SDK type constructors.
        ctx: Server request context.
        params: Optional list parameters.

    Returns:
        SDK tool list.
    """
    return mcp_types.ListToolsResult(
        tools=[
            create_noul_tool(mcp_types),
            create_choice_tool(mcp_types),
            create_score_tool(mcp_types),
            create_policy_tool(mcp_types),
        ],
    )


async def _call_tool(
    port: ProviderDispatch, mcp_types: Any, model: str, ctx: Any, params: Any
) -> Any:
    """Dispatch a single judgment or policy tool through the selected provider.

    Args:
        port: Judgment port.
        mcp_types: SDK type constructors.
        model: Host-selected model.
        ctx: Server request context.
        params: Tool call parameters.

    Returns:
        SDK tool result, including policy failures as ordinary judgments and
        invalid arguments or policy requests as error results.

    Raises:
        ValueError: If the tool is unknown or an answer is absent.
        TypeError: If the answer has the wrong type.
    """
    match params.name:
        case "ask_noul":
            return await handle_ask_noul(port, mcp_types, params, model=model)
        case "ask_choice":
            return await handle_ask_choice(port, mcp_types, params, model=model)
        case "ask_score":
            return await handle_ask_score(port, mcp_types, params, model=model)
        case "evaluate_policy":
            return await handle_evaluate_policy(port, mcp_types, params, model=model)
        case _:
            raise ValueError(f"Unknown tool: {params.name}")


def create_mcp_server(
    port: SystemOnePort,
    *,
    model: str = "jev-latest",
    instructions: str | None = None,
    instructions_addendum: str | None = None,
) -> Any:
    """Create an MCP stdio server exposing judgment tools and keyed policy evaluation.

    Args:
        port: Borrowed judgment port used for API calls.
        model: Host-selected model passed unchanged to the provider.
        instructions: Consumer text that replaces the default server
            instructions, such as its limits of use, or None.
        instructions_addendum: Provider facts appended to the server
            instructions after a blank line, or None.

    Returns:
        An SDK server with discovery, tool handlers and instructions.

    Raises:
        ModuleNotFoundError: If the optional MCP runtime is unavailable.
        TypeError: If the replacement or the addendum is given and is not
            a str.

    Note:
        Resolve SDK modules only when constructing a server. Library and CLI
        imports do not require the optional runtime. Architecture contracts
        keep MCP dependencies inside inbound adapters.
    """
    text = server_instructions(instructions_addendum, instructions=instructions)
    mcp_types = import_module("mcp.types")
    server_type = import_module("mcp.server").Server
    dispatch = dispatch_for(port)
    return server_type(
        name=SERVER_NAME,
        version=SERVER_VERSION,
        instructions=text,
        on_list_tools=partial(_list_tools, mcp_types),
        on_call_tool=partial(_call_tool, dispatch, mcp_types, model),
        lifespan=partial(_lifespan, dispatch),
    )


@asynccontextmanager
async def _lifespan(
    dispatch: ProviderDispatch, server: Any
) -> AsyncGenerator[dict[str, Any]]:
    """Own the worker for the SDK session without closing a borrowed provider.

    Args:
        dispatch: Serialized provider dispatcher.
        server: SDK server entering its lifetime.

    Yields:
        Empty SDK lifespan state.
    """
    async with dispatch.session():
        yield {}
