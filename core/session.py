"""Session management: save/load browser profiles with cookies and storage."""

import json
import shutil
from pathlib import Path
from typing import Optional

from config import SESSIONS_DIR


class SessionManager:
    """Manages isolated browser sessions per account/profile.

    Each session has its own directory with:
    - cookies.json: browser cookies
    - storage.json: localStorage data
    - state.json: Playwright storage state (combines cookies + storage)
    """

    def __init__(self, sessions_dir: Optional[Path] = None):
        self.sessions_dir = sessions_dir or SESSIONS_DIR
        self.sessions_dir.mkdir(parents=True, exist_ok=True)

    def _session_path(self, name: str) -> Path:
        safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in name)
        return self.sessions_dir / safe_name

    def session_exists(self, name: str) -> bool:
        path = self._session_path(name)
        return (path / "state.json").exists()

    def list_sessions(self) -> list[str]:
        sessions = []
        for p in self.sessions_dir.iterdir():
            if p.is_dir() and (p / "state.json").exists():
                sessions.append(p.name)
        return sorted(sessions)

    async def save_session(self, context, name: str) -> str:
        """Save the current browser context state (cookies + storage) to disk."""
        path = self._session_path(name)
        path.mkdir(parents=True, exist_ok=True)

        state_file = path / "state.json"
        state = await context.storage_state()

        with open(state_file, "w") as f:
            json.dump(state, f, indent=2)

        return str(state_file)

    def get_state_path(self, name: str) -> Optional[str]:
        """Return the path to a saved session's state.json, or None if not found."""
        path = self._session_path(name)
        state_file = path / "state.json"
        if state_file.exists():
            return str(state_file)
        return None

    def delete_session(self, name: str) -> bool:
        path = self._session_path(name)
        if path.exists():
            shutil.rmtree(path)
            return True
        return False

    def get_session_info(self, name: str) -> Optional[dict]:
        """Get metadata about a saved session."""
        path = self._session_path(name)
        state_file = path / "state.json"
        if not state_file.exists():
            return None

        with open(state_file) as f:
            state = json.load(f)

        return {
            "name": name,
            "path": str(path),
            "cookie_count": len(state.get("cookies", [])),
            "origins": [o.get("origin", "") for o in state.get("origins", [])],
        }
