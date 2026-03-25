"""MCP server exposing 15 browser control tools for AI agents."""

import asyncio
import base64
import json
import logging
from typing import Any

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent, ImageContent

logger = logging.getLogger("agent-browser.mcp")

# Global reference to the browser engine (set by main.py)
_browser = None


def set_browser(browser_engine):
    global _browser
    _browser = browser_engine


def _ok(data: dict) -> list[TextContent]:
    return [TextContent(type="text", text=json.dumps(data, indent=2))]


def _err(msg: str) -> list[TextContent]:
    return [TextContent(type="text", text=json.dumps({"status": "error", "error": msg}))]


def create_mcp_server() -> Server:
    app = Server("agent-browser")

    @app.list_tools()
    async def list_tools() -> list[Tool]:
        return [
            Tool(
                name="browser_open",
                description="Open a URL in the browser. Optionally specify a session name to load saved cookies/login state.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "url": {"type": "string", "description": "URL to navigate to"},
                        "session_name": {"type": "string", "description": "Named session to load (optional)"},
                    },
                    "required": ["url"],
                },
            ),
            Tool(
                name="browser_click",
                description="Click an element by CSS selector or snapshot reference ID (e.g. 'ref:5'). Uses human-like mouse movement.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "selector": {"type": "string", "description": "CSS selector or ref:ID from snapshot"},
                    },
                    "required": ["selector"],
                },
            ),
            Tool(
                name="browser_type",
                description="Type text into an element. Uses human-like typing speed with random delays by default.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "selector": {"type": "string", "description": "CSS selector or ref:ID"},
                        "text": {"type": "string", "description": "Text to type"},
                        "human_speed": {"type": "boolean", "description": "Use human-like typing speed (default true)", "default": True},
                    },
                    "required": ["selector", "text"],
                },
            ),
            Tool(
                name="browser_scroll",
                description="Scroll the page up or down with natural variation.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "direction": {"type": "string", "enum": ["up", "down"], "default": "down"},
                        "amount": {"type": "integer", "description": "Scroll amount in pixels (default 300)", "default": 300},
                    },
                },
            ),
            Tool(
                name="browser_snapshot",
                description="Get a list of all interactive elements on the page with reference IDs. Use ref IDs in click/type commands. Returns: tag, type, text, ref, coordinates, attributes.",
                inputSchema={"type": "object", "properties": {}},
            ),
            Tool(
                name="browser_screenshot",
                description="Take a screenshot of the current page. Returns a base64-encoded PNG image.",
                inputSchema={"type": "object", "properties": {}},
            ),
            Tool(
                name="browser_wait",
                description="Wait for a specified number of seconds before continuing.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "seconds": {"type": "number", "description": "Seconds to wait"},
                    },
                    "required": ["seconds"],
                },
            ),
            Tool(
                name="browser_press",
                description="Press a keyboard key (Enter, Tab, Escape, ArrowDown, Backspace, etc).",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "key": {"type": "string", "description": "Key to press (e.g. Enter, Tab, Escape)"},
                    },
                    "required": ["key"],
                },
            ),
            Tool(
                name="browser_new_tab",
                description="Open a new browser tab, optionally navigating to a URL.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "url": {"type": "string", "description": "URL to open in new tab (optional)"},
                    },
                },
            ),
            Tool(
                name="browser_switch_tab",
                description="Switch to a browser tab by its index number.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "index": {"type": "integer", "description": "Tab index (0-based)"},
                    },
                    "required": ["index"],
                },
            ),
            Tool(
                name="browser_read_text",
                description="Read and return the text content from a specific element.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "selector": {"type": "string", "description": "CSS selector to read text from"},
                    },
                    "required": ["selector"],
                },
            ),
            Tool(
                name="browser_get_url",
                description="Get the current page URL and title.",
                inputSchema={"type": "object", "properties": {}},
            ),
            Tool(
                name="browser_session_save",
                description="Save the current browser session (cookies, localStorage) to disk with a name. Use for persistent logins.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "session_name": {"type": "string", "description": "Name for the session (e.g. 'google-main', 'telegram')"},
                    },
                    "required": ["session_name"],
                },
            ),
            Tool(
                name="browser_session_load",
                description="Load a previously saved browser session by name. Restores cookies and login state.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "session_name": {"type": "string", "description": "Name of saved session to load"},
                    },
                    "required": ["session_name"],
                },
            ),
            Tool(
                name="browser_captcha_status",
                description="Check whether a CAPTCHA is currently blocking the browser. If active, a human needs to solve it via the live stream viewer.",
                inputSchema={"type": "object", "properties": {}},
            ),
        ]

    @app.call_tool()
    async def call_tool(name: str, arguments: dict[str, Any]) -> list[TextContent | ImageContent]:
        if _browser is None:
            return _err("Browser not launched yet")

        try:
            if name == "browser_open":
                result = await _browser.open(
                    arguments["url"],
                    session_name=arguments.get("session_name"),
                )
                return _ok(result)

            elif name == "browser_click":
                result = await _browser.click(arguments["selector"])
                return _ok(result)

            elif name == "browser_type":
                result = await _browser.type_text(
                    arguments["selector"],
                    arguments["text"],
                    human_speed=arguments.get("human_speed", True),
                )
                return _ok(result)

            elif name == "browser_scroll":
                result = await _browser.scroll(
                    direction=arguments.get("direction", "down"),
                    amount=arguments.get("amount", 300),
                )
                return _ok(result)

            elif name == "browser_snapshot":
                elements = await _browser.snapshot()
                # Trim to essential fields for readability
                trimmed = []
                for el in elements:
                    entry = {
                        "ref": el["ref"],
                        "type": el["type"],
                        "text": el["text"][:80] if el.get("text") else "",
                    }
                    if el.get("href"):
                        entry["href"] = el["href"][:120]
                    if el.get("placeholder"):
                        entry["placeholder"] = el["placeholder"]
                    if el.get("aria_label"):
                        entry["aria_label"] = el["aria_label"]
                    if el.get("value"):
                        entry["value"] = el["value"]
                    if el.get("name"):
                        entry["name"] = el["name"]
                    trimmed.append(entry)
                return _ok({"elements": trimmed, "count": len(trimmed)})

            elif name == "browser_screenshot":
                png_bytes = await _browser.screenshot()
                b64 = base64.b64encode(png_bytes).decode("utf-8")
                return [ImageContent(type="image", data=b64, mimeType="image/png")]

            elif name == "browser_wait":
                result = await _browser.wait(arguments["seconds"])
                return _ok(result)

            elif name == "browser_press":
                result = await _browser.press_key(arguments["key"])
                return _ok(result)

            elif name == "browser_new_tab":
                result = await _browser.new_tab(url=arguments.get("url"))
                return _ok(result)

            elif name == "browser_switch_tab":
                result = await _browser.switch_tab(arguments["index"])
                return _ok(result)

            elif name == "browser_read_text":
                result = await _browser.read_text(arguments["selector"])
                return _ok(result)

            elif name == "browser_get_url":
                result = await _browser.get_url()
                return _ok(result)

            elif name == "browser_session_save":
                result = await _browser.save_session(arguments["session_name"])
                return _ok(result)

            elif name == "browser_session_load":
                result = await _browser.load_session(arguments["session_name"])
                return _ok(result)

            elif name == "browser_captcha_status":
                result = _browser.captcha.get_status()
                return _ok(result)

            else:
                return _err(f"Unknown tool: {name}")

        except Exception as e:
            logger.error(f"Tool {name} error: {e}", exc_info=True)
            return _err(str(e))

    return app


async def run_mcp_stdio():
    """Run MCP server over stdio transport."""
    app = create_mcp_server()

    async with stdio_server() as (read_stream, write_stream):
        logger.info("MCP server running on stdio")
        await app.run(read_stream, write_stream, app.create_initialization_options())


async def run_mcp_sse(host: str = "0.0.0.0", port: int = 8080):
    """Run MCP server over SSE transport (HTTP, for remote agents)."""
    from starlette.applications import Starlette
    from starlette.routing import Route, Mount
    from starlette.responses import JSONResponse
    from mcp.server.sse import SseServerTransport
    import uvicorn

    app = create_mcp_server()
    sse = SseServerTransport("/messages/")

    async def handle_sse(request):
        async with sse.connect_sse(request.scope, request.receive, request._send) as (read_stream, write_stream):
            await app.run(read_stream, write_stream, app.create_initialization_options())

    async def health(request):
        return JSONResponse({"status": "ok", "server": "agent-browser"})

    # Serve the live stream viewer on the same port
    from starlette.staticfiles import StaticFiles
    from starlette.responses import HTMLResponse
    from pathlib import Path

    viewer_path = Path(__file__).parent.parent / "static" / "viewer.html"

    async def stream_viewer(request):
        html = viewer_path.read_text()
        return HTMLResponse(html)

    starlette_app = Starlette(
        routes=[
            Route("/health", health),
            Route("/sse", endpoint=handle_sse),
            Route("/stream", stream_viewer),
            Mount("/messages/", app=sse.handle_post_message),
        ],
    )

    logger.info(f"MCP SSE server running at http://{host}:{port}/sse")
    config = uvicorn.Config(starlette_app, host=host, port=port, log_level="info")
    server = uvicorn.Server(config)
    await server.serve()
