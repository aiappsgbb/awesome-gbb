"""Canonical MAF consumer for Tool Search Toolbox versions on MCP 2 (KI-003).

Source of truth for the prose example in `../../SKILL.md § Tool Search`.

With `agent-framework~=1.26.0`, `agent-framework-foundry-hosting==1.0.0b261112`
and `mcp~=2.3.0`, `FoundryToolbox` negotiates MCP protocol 2026-07-28. A
Toolbox version with `ToolSearchToolboxTool` answers `tools/list` without the
`cacheScope`, `resultType` and `ttlMs` fields that revision requires, so
`FoundryToolbox` fails to connect. A legacy-mode MCP 2 session negotiates
2025-11-25 and lists `tool_search` and `call_tool`.

This workaround is NOT equivalent to `FoundryToolbox`: it does not forward the
hosted request's `x-agent-foundry-call-id` and does not rebind the session to
the caller identity per request. Keep `FoundryToolbox` for Toolbox versions
without Tool Search. Re-test `FoundryToolbox` on any drift of the pinned
`agent-framework-foundry-hosting` or `mcp` packages.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Generator
from contextlib import asynccontextmanager

import httpx2
from agent_framework import MCPStreamableHTTPTool
from azure.core.credentials import TokenCredential
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

TOOLBOX_SCOPE = "https://ai.azure.com/.default"


class ToolboxBearerAuth(httpx2.Auth):
    """Attach a fresh Toolbox-scoped Entra token to every MCP request."""

    def __init__(self, credential: TokenCredential) -> None:
        self._credential = credential

    def auth_flow(
        self, request: httpx2.Request
    ) -> Generator[httpx2.Request, httpx2.Response, None]:
        token = self._credential.get_token(TOOLBOX_SCOPE).token
        request.headers["Authorization"] = " ".join(("Bearer", token))
        yield request


@asynccontextmanager
async def tool_search_toolbox(
    credential: TokenCredential,
    url: str,
    *,
    name: str = "toolbox",
) -> AsyncIterator[MCPStreamableHTTPTool]:
    """Yield a connected MCP tool for a Tool Search Toolbox version endpoint."""
    async with httpx2.AsyncClient(
        auth=ToolboxBearerAuth(credential),
        timeout=httpx2.Timeout(30.0, read=300.0),
    ) as http_client:
        async with Client(
            streamable_http_client(url, http_client=http_client),
            mode="legacy",
        ) as mcp_client:
            async with MCPStreamableHTTPTool(
                name=name,
                mcp_client=mcp_client,
                load_prompts=False,
            ) as toolbox:
                yield toolbox
