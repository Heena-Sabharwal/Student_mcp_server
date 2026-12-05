"""Real stdio MCP transport, with stable results for existing UI callers."""
import asyncio
import json
import os
import sys
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

PROJECT_DIR=Path(__file__).resolve().parent
LIST_TOOLS={'list_upcoming_assignments','view_marks','find_notes','get_study_schedule_tool','list_subjects','get_semester_grades','get_timetable','list_assignments'}


def get_server_params():
    return StdioServerParameters(command=sys.executable,args=['-m','src.server'],cwd=str(PROJECT_DIR),env=os.environ.copy())


async def get_mcp_tools():
    async with stdio_client(get_server_params()) as (read,write):
        async with ClientSession(read,write) as session:
            await session.initialize()
            tools=[]
            cursor=None
            while True:
                result=await session.list_tools(cursor=cursor) if cursor else await session.list_tools()
                tools.extend({'name':t.name,'description':t.description or '', 'inputSchema':t.inputSchema} for t in result.tools)
                cursor=getattr(result,'nextCursor',None)
                if not cursor:
                    return tools


def normalize_result(tool_name,result):
    parts=[]
    for item in result.content:
        if hasattr(item,'text'):
            try:
                parts.append(json.loads(item.text))
            except (json.JSONDecodeError,TypeError):
                parts.append(item.text)
    if result.isError:
        raise RuntimeError(f'{tool_name}: {parts or "MCP execution failed"}')
    structured=getattr(result,'structuredContent',None)
    if structured is not None:
        value=structured
    elif len(parts)==1:
        value=parts[0]
    else:
        value=parts
    # FastMCP may wrap non-object structured output in a result key.
    if isinstance(value,dict) and set(value)=={'result'}:
        value=value['result']
    if tool_name in LIST_TOOLS:
        if isinstance(value,dict):
            value=[value]
        if not isinstance(value,list):
            raise RuntimeError(f'{tool_name}: expected a list, got {type(value).__name__}')
        if not all(isinstance(row,dict) for row in value):
            raise RuntimeError(f'{tool_name}: expected record dictionaries')
        for row in value:
            if 'error' in row or row.get('success') is False:
                raise RuntimeError(f'{tool_name}: {row.get("error", "Tool failed")}')
    return value


async def call_mcp_tool(tool_name,arguments):
    async with stdio_client(get_server_params()) as (read,write):
        async with ClientSession(read,write) as session:
            await session.initialize()
            result=await session.call_tool(tool_name,arguments)
            return normalize_result(tool_name,result)


def get_tools_sync():
    return asyncio.run(get_mcp_tools())


def call_tool_sync(tool_name,arguments):
    return asyncio.run(call_mcp_tool(tool_name,arguments))
