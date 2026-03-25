"""Proxy rotation manager: load proxies from file/env, rotate on detection."""

import logging
import random
from pathlib import Path
from typing import Optional

from config import PROXY_URL, PROXY_ROTATION_ENABLED, PROXY_LIST_FILE

logger = logging.getLogger("agent-browser.proxy")


class ProxyManager:
    """Manages proxy rotation for browser sessions."""

    def __init__(self):
        self._proxies: list[str] = []
        self._current_index: int = 0
        self._current_proxy: Optional[str] = PROXY_URL
        self._rotation_enabled = PROXY_ROTATION_ENABLED

        if self._rotation_enabled:
            self._load_proxies()

    def _load_proxies(self):
        """Load proxy list from file."""
        path = Path(PROXY_LIST_FILE)
        if not path.exists():
            logger.warning(f"Proxy list file not found: {path}")
            return

        with open(path) as f:
            self._proxies = [
                line.strip() for line in f
                if line.strip() and not line.startswith("#")
            ]

        if self._proxies:
            random.shuffle(self._proxies)
            self._current_proxy = self._proxies[0]
            logger.info(f"Loaded {len(self._proxies)} proxies")
        else:
            logger.warning("Proxy list file is empty")

    @property
    def current_proxy(self) -> Optional[str]:
        return self._current_proxy

    def rotate(self) -> Optional[str]:
        """Rotate to the next proxy in the list."""
        if not self._proxies:
            return self._current_proxy

        self._current_index = (self._current_index + 1) % len(self._proxies)
        self._current_proxy = self._proxies[self._current_index]
        logger.info(f"Rotated to proxy: {self._current_proxy}")
        return self._current_proxy

    def get_proxy_for_session(self, session_name: str) -> Optional[str]:
        """Get a consistent proxy for a named session (hash-based)."""
        if not self._proxies:
            return self._current_proxy

        idx = hash(session_name) % len(self._proxies)
        return self._proxies[idx]

    def remove_current(self):
        """Remove current proxy from the pool (detected/blocked) and rotate."""
        if self._current_proxy in self._proxies:
            self._proxies.remove(self._current_proxy)
            logger.warning(f"Removed blocked proxy. {len(self._proxies)} remaining.")

        if self._proxies:
            self._current_index = 0
            self._current_proxy = self._proxies[0]
        else:
            self._current_proxy = None
            logger.error("No proxies remaining in pool")

    def get_status(self) -> dict:
        return {
            "rotation_enabled": self._rotation_enabled,
            "current_proxy": self._current_proxy,
            "pool_size": len(self._proxies),
        }
