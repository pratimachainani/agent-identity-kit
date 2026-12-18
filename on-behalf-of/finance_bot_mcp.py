"""The finance bot as an MCP server, so a real coding agent (Claude Code, Codex, any MCP client) can use it.

Who is typing and which mode the bot uses come from the environment:
  OBO_USER=rohan  OBO_MODE=service|passthrough|exchange

Add it to Claude Code (from this folder):
  claude mcp add finance-bot -e OBO_USER=rohan -e OBO_MODE=service -- python3 finance_bot_mcp.py

Lab note: with a local stdio server the user is set by OBO_USER. A real remote MCP server gets the
user's token in the Authorization header of each request, after the user signs in.
"""
import json, os

try:  # MCP Python SDK 2.x
    from mcp.server.mcpserver import MCPServer as Server
except ImportError:  # MCP Python SDK 1.x
    from mcp.server.fastmcp import FastMCP as Server

from bot import Bot

bot = Bot(os.environ.get("OBO_MODE", "service"), os.environ.get("OBO_USER", "rohan"))
mcp = Server("finance-bot")


def show(status, data, note) -> str:
    return f"HTTP {status} ({note})\n{json.dumps(data, indent=1)}"


@mcp.tool()
def list_reports() -> str:
    """List the finance reports."""
    return show(*bot.list_reports())


@mcp.tool()
def read_report(report_id: str) -> str:
    """Read one report by its id, for example PUB-101."""
    return show(*bot.read_report(report_id))


@mcp.tool()
def add_comment(report_id: str, text: str) -> str:
    """Add a comment to a report."""
    return show(*bot.add_comment(report_id, text))


if __name__ == "__main__":
    mcp.run()
