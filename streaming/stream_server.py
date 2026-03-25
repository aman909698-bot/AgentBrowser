"""WebSocket screenshot streamer: captures virtual display and streams JPEG frames."""

import asyncio
import io
import json
import logging
import time
from pathlib import Path
from typing import Optional, Set

import websockets
from PIL import Image

from config import STREAM_HOST, STREAM_PORT, STREAM_FPS, BROWSER_WIDTH, BROWSER_HEIGHT

logger = logging.getLogger("agent-browser.stream")

STATIC_DIR = Path(__file__).parent.parent / "static"


class StreamServer:
    """Captures screenshots from the browser page and streams via WebSocket."""

    def __init__(self, browser_engine=None):
        self._browser = browser_engine
        self._clients: Set[websockets.WebSocketServerProtocol] = set()
        self._running = False
        self._server = None
        self._capture_task = None
        self._fps = STREAM_FPS
        self._frame_count = 0

    def set_browser(self, browser_engine):
        self._browser = browser_engine

    async def start(self):
        """Start the WebSocket server and HTTP viewer."""
        self._running = True

        # Start WebSocket server with a handler that also serves HTTP
        self._server = await websockets.serve(
            self._ws_handler,
            STREAM_HOST,
            STREAM_PORT,
            process_request=self._serve_http,
        )

        # Start frame capture loop
        self._capture_task = asyncio.create_task(self._capture_loop())

        logger.info(f"Stream server started at http://{STREAM_HOST}:{STREAM_PORT}")
        logger.info(f"WebSocket at ws://{STREAM_HOST}:{STREAM_PORT}/ws")

    async def _serve_http(self, path, request_headers):
        """Serve the viewer HTML page for non-WebSocket requests."""
        if path == "/ws":
            return None  # Let WebSocket handler take over

        # Serve viewer.html for any HTTP request
        viewer_path = STATIC_DIR / "viewer.html"
        if viewer_path.exists():
            html = viewer_path.read_text()
            return (200, [("Content-Type", "text/html")], html.encode())

        return (404, [], b"viewer.html not found")

    async def _ws_handler(self, websocket, path=None):
        """Handle WebSocket connections."""
        self._clients.add(websocket)
        client_addr = websocket.remote_address
        logger.info(f"Stream client connected: {client_addr}")

        try:
            # Send initial info
            await websocket.send(json.dumps({
                "type": "info",
                "width": BROWSER_WIDTH,
                "height": BROWSER_HEIGHT,
                "fps": self._fps,
            }))

            # Keep connection alive, handle any incoming messages
            async for message in websocket:
                try:
                    data = json.loads(message)
                    if data.get("type") == "ping":
                        await websocket.send(json.dumps({"type": "pong"}))
                except json.JSONDecodeError:
                    pass
        except websockets.exceptions.ConnectionClosed:
            pass
        finally:
            self._clients.discard(websocket)
            logger.info(f"Stream client disconnected: {client_addr}")

    async def _capture_loop(self):
        """Continuously capture screenshots and broadcast to all clients."""
        interval = 1.0 / self._fps

        while self._running:
            start = time.monotonic()

            if self._browser and self._browser.page and self._clients:
                try:
                    # Capture screenshot from Playwright page
                    png_bytes = await self._browser.page.screenshot(
                        type="jpeg",
                        quality=70,
                    )

                    # Broadcast to all connected clients
                    if self._clients:
                        dead = set()
                        for client in self._clients.copy():
                            try:
                                await client.send(png_bytes)
                            except Exception:
                                dead.add(client)
                        self._clients -= dead

                    self._frame_count += 1

                except Exception as e:
                    if "Target closed" not in str(e) and "closed" not in str(e).lower():
                        logger.debug(f"Capture error: {e}")

            elapsed = time.monotonic() - start
            sleep_time = max(0, interval - elapsed)
            await asyncio.sleep(sleep_time)

    async def stop(self):
        """Stop the stream server."""
        self._running = False

        if self._capture_task:
            self._capture_task.cancel()
            try:
                await self._capture_task
            except asyncio.CancelledError:
                pass

        if self._server:
            self._server.close()
            await self._server.wait_closed()

        # Close all client connections
        for client in self._clients.copy():
            try:
                await client.close()
            except Exception:
                pass

        logger.info("Stream server stopped")

    def get_status(self) -> dict:
        return {
            "running": self._running,
            "clients": len(self._clients),
            "frames_sent": self._frame_count,
            "fps_target": self._fps,
            "url": f"http://{STREAM_HOST}:{STREAM_PORT}",
        }
