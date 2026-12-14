import importlib.util
from pathlib import Path
import sys
import unittest


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "score" / "design.json"


@unittest.skipUnless(importlib.util.find_spec("mcp"), "未安装可选 MCP 依赖")
class ProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_stdio(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        server = StdioServerParameters(command=sys.executable, args=[
            "-B", "-m", "acf", "mcp", "serve", str(EXAMPLE)])
        async with stdio_client(server) as pipes:
            async with ClientSession(*pipes) as session:
                await session.initialize()
                names = {tool.name for tool in (await session.list_tools()).tools}
                self.assertEqual({"validate_design", "render_design", "get_function"}, names)
                result = await session.call_tool("get_function", {"function_id": "FUNC-01"})
                self.assertIn("int Score(int points)", result.content[0].text)
                invalid = await session.call_tool("get_function", {"function_id": "../README.md"})
                self.assertTrue(invalid.isError)
