"""Client side of the MCP connection.

The agent launches the MCP server as a stdio subprocess for the duration of a
turn, lists the tools it advertises and calls them. stdio keeps the demo to one
moving part: no extra port, no extra container, and the same server can be run
by hand or opened in the MCP Inspector.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.config import Settings

log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass
class MCPTool:
    name: str
    description: str
    input_schema: dict = field(default_factory=dict)

    def as_openai_tool(self) -> dict:
        """The same tool in the shape chat-completions expects."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.input_schema or {"type": "object", "properties": {}},
            },
        }


class MCPToolSession:
    def __init__(self, session: ClientSession) -> None:
        self._session = session
        self.tools: list[MCPTool] = []

    async def load_tools(self) -> list[MCPTool]:
        result = await self._session.list_tools()
        self.tools = [
            MCPTool(
                name=tool.name,
                description=" ".join((tool.description or "").split()),
                input_schema=(
                    getattr(tool, "input_schema", None)
                    or getattr(tool, "inputSchema", None)
                    or {"type": "object", "properties": {}}
                ),
            )
            for tool in result.tools
        ]
        return self.tools

    def openai_tools(self) -> list[dict]:
        return [tool.as_openai_tool() for tool in self.tools]

    async def call(self, name: str, arguments: dict[str, Any]) -> dict:
        """Call one tool and return its payload as a dictionary."""
        result = await self._session.call_tool(name, arguments)
        structured = getattr(result, "structuredContent", None)
        if isinstance(structured, dict) and structured:
            # FastMCP wraps non-object returns under a "result" key.
            return structured.get("result", structured) if len(structured) == 1 else structured
        for item in getattr(result, "content", []) or []:
            text = getattr(item, "text", None)
            if text:
                try:
                    return json.loads(text)
                except json.JSONDecodeError:
                    return {"raw": text}
        return {"error": "empty tool response"}


class MCPToolbox:
    """Opens short-lived stdio sessions with the MCP server."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _parameters(self) -> StdioServerParameters:
        env = dict(os.environ)
        env["DATABASE_URL"] = self._settings.database_url
        return StdioServerParameters(
            command=sys.executable,
            args=["-m", self._settings.mcp_server_module],
            env=env,
            cwd=str(PROJECT_ROOT),
        )

    @asynccontextmanager
    async def session(self):
        async with stdio_client(self._parameters()) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tool_session = MCPToolSession(session)
                await tool_session.load_tools()
                yield tool_session
