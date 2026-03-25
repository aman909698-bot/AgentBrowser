#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== Agent Browser Setup ==="

# 1. System dependencies
echo "[1/7] Installing system packages..."
sudo apt-get update -qq
sudo apt-get install -y -qq xvfb x11vnc xdotool python3-pip python3-venv > /dev/null 2>&1
echo "  Done."

# 2. Python virtual environment
echo "[2/7] Setting up Python virtual environment..."
if [ ! -d "venv" ]; then
    python3 -m venv venv
fi
source venv/bin/activate
pip install --upgrade pip -q

# 3. Python dependencies
echo "[3/7] Installing Python dependencies..."
pip install -r requirements.txt -q

# 4. Install Camoufox browser binary
echo "[4/7] Installing Camoufox browser..."
python -c "import camoufox; camoufox.install()" 2>/dev/null || python -m camoufox fetch

# 5. Install Playwright browsers (Firefox + Chromium fallback)
echo "[5/7] Installing Playwright browsers..."
playwright install firefox 2>/dev/null || python -m playwright install firefox
playwright install chromium 2>/dev/null || python -m playwright install chromium
playwright install-deps 2>/dev/null || python -m playwright install-deps

# 6. Start Xvfb virtual display
echo "[6/7] Starting virtual display (Xvfb)..."
if pgrep -x Xvfb > /dev/null; then
    echo "  Xvfb already running."
else
    Xvfb :99 -screen 0 1366x768x24 -ac &
    sleep 1
    echo "  Xvfb started on :99"
fi
export DISPLAY=:99

# 7. Create sessions directory
echo "[7/7] Creating sessions directory..."
mkdir -p sessions

echo ""
echo "=== Setup Complete ==="
echo ""
echo "To activate the environment:"
echo "  source venv/bin/activate"
echo "  export DISPLAY=:99"
echo ""
echo "To start the Agent Browser:"
echo "  python main.py"
echo ""
echo "To start in MCP mode (for Claude Code / OpenClaw):"
echo "  python main.py --mcp"
echo ""
echo "Live stream will be available at:"
echo "  http://<your-ec2-ip>:9223"
echo ""
