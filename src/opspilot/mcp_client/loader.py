"""MCP tools as LangChain tools, namespaced `server.tool`.

Written against the MCP Python SDK 2.x client directly (langchain-mcp-adapters still requires mcp<2).
"""

from typing import Any

from langchain_core.tools import BaseTool, StructuredTool, ToolException
from mcp import Client


def _as_tool(server: str, client: Client, spec) -> BaseTool:
    async def call(**arguments: Any) -> Any:
        result = await client.call_tool(spec.name, arguments)
        text = "\n".join(getattr(c, "text", "") for c in result.content)
        if result.is_error:
            raise ToolException(text or f"{server}.{spec.name} failed")
        if result.structured_content is not None:
            content = result.structured_content
            return content["result"] if set(content) == {"result"} else content
        return text

    return StructuredTool(name=f"{server}.{spec.name}", description=spec.description or "",
                          args_schema=spec.input_schema, coroutine=call, handle_tool_error=True,
                          metadata={"server": server, "mcp_tool": spec.name})


async def load_tools(clients: dict[str, Client]) -> list[BaseTool]:
    """Every tool of every connected server; `clients` maps server name -> connected MCP client."""
    tools: list[BaseTool] = []
    for server, client in clients.items():
        listed = await client.list_tools()
        tools += [_as_tool(server, client, spec) for spec in listed.tools]
    return tools
