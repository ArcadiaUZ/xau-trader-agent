# -*- coding: utf-8 -*-
"""MCP stdio handshake + xau_status smoke test (no orders)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import asyncio, json, os, sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def load_env():
    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(REPO, ".env"))
    except Exception:
        pass
    return {"PYTHONIOENCODING": "utf-8",
            "XAU_TRADER_LOGINS": os.environ.get("XAU_TRADER_LOGINS", "")}

async def main():
    params = StdioServerParameters(command=sys.executable, args=["-m", "trader.mcp_server"],
                                   cwd=REPO, env=load_env())
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = await s.list_tools()
            print(json.dumps([t.name for t in tools.tools]))
            res = await s.call_tool("xau_status", {})
            txt = "".join(c.text for c in res.content if getattr(c, "text", None))
            print(txt[:400])

asyncio.run(main())