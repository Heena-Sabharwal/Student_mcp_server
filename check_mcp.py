from mcp_client import get_tools_sync

for tool in get_tools_sync():
    print(f"- {tool['name']}: {tool['description']}")