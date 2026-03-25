#!/usr/bin/env python3
"""Agent Browser — Entry point.

Starts the browser engine, live stream server, and MCP server.

Usage:
    python main.py              # Start everything (stream + MCP stdio)
    python main.py --mcp        # MCP server only (stdio transport)
    python main.py --stream     # Stream server only (for debugging)
"""

import argparse
import asyncio
import logging
import os
import signal
import subprocess
import sys

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import DISPLAY, STREAM_PORT, BROWSER_WIDTH, BROWSER_HEIGHT

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("agent-browser")


def check_display():
    """Ensure a display is available (Xvfb on headless EC2)."""
    display = os.environ.get("DISPLAY")

    if display:
        logger.info(f"Using existing display: {display}")
        return True

    # Try to start Xvfb
    logger.info("No DISPLAY set, starting Xvfb...")
    try:
        subprocess.Popen(
            ["Xvfb", DISPLAY, "-screen", "0", f"{BROWSER_WIDTH}x{BROWSER_HEIGHT}x24", "-ac"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        os.environ["DISPLAY"] = DISPLAY
        logger.info(f"Xvfb started on {DISPLAY}")
        return True
    except FileNotFoundError:
        logger.error("Xvfb not found. Install with: sudo apt install xvfb")
        return False


async def run_all(args):
    """Start browser + stream + MCP."""
    from core.browser import BrowserEngine
    from streaming.stream_server import StreamServer
    from mcp_bridge.server import set_browser, run_mcp_stdio, run_mcp_sse

    browser = BrowserEngine()
    stream = StreamServer()

    # Graceful shutdown handler
    shutdown_event = asyncio.Event()

    def _signal_handler():
        logger.info("Shutdown signal received")
        shutdown_event.set()

    loop = asyncio.get_event_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _signal_handler)
        except NotImplementedError:
            pass  # Windows

    try:
        # Launch browser
        logger.info("Launching browser...")
        await browser.launch(session_name=args.session)
        logger.info("Browser ready")

        # Wire up stream server
        stream.set_browser(browser)

        if not args.mcp_only:
            await stream.start()
            logger.info(f"Live stream: http://0.0.0.0:{STREAM_PORT}")

        # Wire up MCP server
        set_browser(browser)

        if args.mcp_only:
            # MCP only mode (agent pipes into stdin)
            await run_mcp_stdio()
        elif args.mcp_sse:
            # Stream + MCP SSE (for remote agents on other machines)
            mcp_port = args.mcp_port
            logger.info(f"Stream running at http://0.0.0.0:{STREAM_PORT}")
            logger.info(f"MCP SSE server at http://0.0.0.0:{mcp_port}/sse")
            logger.info("Remote agents can connect via SSE transport.")
            await run_mcp_sse(host="0.0.0.0", port=mcp_port)
        else:
            # Stream only mode — keep alive until Ctrl+C / SIGTERM
            logger.info(f"Stream running at http://0.0.0.0:{STREAM_PORT}")
            logger.info("Open the URL in your browser to watch the agent live.")
            logger.info("Press Ctrl+C to stop.")
            await shutdown_event.wait()

    except asyncio.CancelledError:
        pass
    finally:
        logger.info("Shutting down...")
        await stream.stop()
        await browser.close()
        logger.info("Agent Browser stopped.")


def main():
    parser = argparse.ArgumentParser(description="Agent Browser — AI-controlled browser with MCP")
    parser.add_argument("--mcp", dest="mcp_only", action="store_true", help="Run MCP server only via stdio (local agent)")
    parser.add_argument("--mcp-sse", dest="mcp_sse", action="store_true", help="Run stream + MCP SSE server (for remote agents)")
    parser.add_argument("--mcp-port", type=int, default=8080, help="Port for MCP SSE server (default 8080)")
    parser.add_argument("--stream", dest="stream_only", action="store_true", help="Run stream server only (no MCP)")
    parser.add_argument("--session", type=str, default=None, help="Load a saved session on startup")
    parser.add_argument("--no-display-check", action="store_true", help="Skip Xvfb display check")

    args = parser.parse_args()

    if not args.no_display_check:
        if not check_display():
            sys.exit(1)

    asyncio.run(run_all(args))


if __name__ == "__main__":
    main()
