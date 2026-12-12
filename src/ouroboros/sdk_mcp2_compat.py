"""Exact, experimental stdio profile. Never infer consent from installed extras."""

from importlib import metadata

PINS = {"mcp": "2.3.0", "claude-agent-sdk": "0.2.176", "anthropic": "2.3.0"}


def sdk_mcp2_error() -> str | None:
    """Reject missing, unknown or untested distributions before server startup."""
    for package, pin in PINS.items():
        try:
            actual = metadata.version(package)
        except metadata.PackageNotFoundError:
            actual = "missing"
        if actual != pin:
            return f"[sdk-mcp2] requires {package}=={pin} (found {actual})"
    try:
        from claude_agent_sdk import ClaudeSDKClient, create_sdk_mcp_server
        from mcp.server import MCPServer
    except ImportError:
        return "[sdk-mcp2] cannot import the required SDK or MCP server API"
    if not all(map(callable, (ClaudeSDKClient, create_sdk_mcp_server, MCPServer))):
        return "[sdk-mcp2] invalid SDK or MCP server API"
    return None
