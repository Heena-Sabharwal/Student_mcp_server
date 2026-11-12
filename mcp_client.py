
import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

PROJECT_DIR = Path(__file__).resolve().parent


def get_server_params():
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "src.server"],
        cwd=str(PROJECT_DIR),
        env=os.environ.copy(),
    )


async def get_mcp_tools():
    async with stdio_client(get_server_params()) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            result = await session.list_tools()

            return [
                {
                    "name": tool.name,
                    "description": tool.description or "",
                    "inputSchema": tool.inputSchema,
                }
                for tool in result.tools
            ]


async def call_mcp_tool(tool_name, arguments):
    async with stdio_client(get_server_params()) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            result = await session.call_tool(tool_name, arguments)

            output = []

            for item in result.content:
                if hasattr(item, "text"):
                    text = item.text

                    try:
                        output.append(json.loads(text))
                    except (json.JSONDecodeError, TypeError):
                        output.append(text)
                else:
                    output.append(str(item))

            if result.isError:
                raise RuntimeError(str(output))

            if len(output) == 1:
                return output[0]

            return output


def get_tools_sync():
    return asyncio.run(get_mcp_tools())


def call_tool_sync(tool_name, arguments):
    return asyncio.run(call_mcp_tool(tool_name, arguments))
