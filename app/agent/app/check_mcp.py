from strands.tools.mcp import MCPClient

with MCPClient(
    url="http://127.0.0.1:8000/mcp"
) as mcp_client:

    tools = mcp_client.list_tools_sync()

    print("\nAvailable MCP tools:\n")

    for tool in tools:
        print(tool.tool_name)