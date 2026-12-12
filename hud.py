import os,sys,asyncio
from pathlib import Path
from mcp import Client
from mcp.client.stdio import StdioServerParameters
async def main():
    params=StdioServerParameters(command=sys.executable,
        args=[str(Path("conformance-t3/delta.py").resolve()),"child"],
        cwd=Path.home(),env=dict(os.environ,T3_OFFLINE="1"))
    async with Client(params) as client:
        async def read(cursor):
            return await client.call_tool("ouroboros_ac_tree_hud",
                dict(session_id="sess",cursor=cursor,max_nodes=1.0))
        a,b=await read(2),await read(2.0)
        assert not a.is_error and a.model_dump_json()==b.model_dump_json()
        assert "reported error 0.375" in a.content[0].text, a.content
        assert "No AC tree change" in (await read(3.0)).content[0].text
        assert (await read(2.5)).is_error
        print("HUD 2=2.0, 3 unchanged, fractional denied")
asyncio.run(main())
