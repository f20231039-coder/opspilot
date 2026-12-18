import asyncio

from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from opspilot.mcp_client.loader import load_tools


def demo_server():
    s = MCPServer("demo")

    @s.tool()
    def add(a: int, b: int) -> int:
        """Add two numbers."""
        return a + b

    @s.tool()
    def boom() -> str:
        """Always fails."""
        raise ToolError("nope")

    return s


def test_tools_are_namespaced_and_callable_and_errors_surface():
    async def go():
        async with Client(demo_server()) as c:
            tools = {t.name: t for t in await load_tools({"demo": c})}
            assert set(tools) == {"demo.add", "demo.boom"}
            assert tools["demo.add"].description == "Add two numbers."
            assert set(tools["demo.add"].args_schema["properties"]) == {"a", "b"}
            assert await tools["demo.add"].ainvoke({"a": 2, "b": 3}) == 5
            err = await tools["demo.boom"].ainvoke({})
            assert "nope" in str(err)
    asyncio.run(go())
