import os
from pathlib import Path

BASE_DIR = Path(__file__).parent.resolve()

# Browser settings
HEADLESS = False
BROWSER_WIDTH = 1366
BROWSER_HEIGHT = 768
LOCALE = "en-IN"
TIMEZONE = "Asia/Kolkata"

# Virtual display
DISPLAY = os.environ.get("DISPLAY", ":99")

# Live stream
STREAM_HOST = "0.0.0.0"
STREAM_PORT = int(os.environ.get("STREAM_PORT", 9223))
STREAM_FPS = 15

# Sessions
SESSIONS_DIR = BASE_DIR / "sessions"
SESSIONS_DIR.mkdir(exist_ok=True)

# CAPTCHA
CAPTCHA_WAIT_TIMEOUT = 120  # seconds

# Human simulation
HUMAN_TYPING_DELAY_MIN = 0.06  # 60ms
HUMAN_TYPING_DELAY_MAX = 0.12  # 120ms
MOUSE_MOVE_STEPS = 25
MOUSE_MOVE_DURATION_MIN = 0.3  # seconds
MOUSE_MOVE_DURATION_MAX = 0.8

# Proxy (optional)
PROXY_URL = os.environ.get("PROXY_URL", None)  # e.g. http://user:pass@host:port
PROXY_ROTATION_ENABLED = os.environ.get("PROXY_ROTATION", "false").lower() == "true"
PROXY_LIST_FILE = os.environ.get("PROXY_LIST_FILE", str(BASE_DIR / "proxies.txt"))

# MCP server
MCP_TRANSPORT = os.environ.get("MCP_TRANSPORT", "stdio")  # stdio or sse
MCP_SSE_PORT = int(os.environ.get("MCP_SSE_PORT", 9224))
