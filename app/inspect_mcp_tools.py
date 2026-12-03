
from strands.tools.mcp import MCPClient

MCP_ENDPOINT = "http://127.0.0.1:8000/mcp"

with MCPClient(url=MCP_ENDPOINT) as mcp_client:
    tools = mcp_client.list_tools_sync()

    for tool in tools:
        if tool.tool_name == "check_return_eligibility":
            print("\nTOOL NAME:")
            print(tool.tool_name)

            print("\nCOMPLETE TOOL OBJECT:")
            print(tool)

            print("\nTOOL SPEC:")
            print(getattr(tool, "tool_spec", "Not available"))
