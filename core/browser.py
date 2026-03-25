"""Camoufox browser engine: launch, manage tabs, integrate all core modules."""

import asyncio
import logging
from typing import Optional
from pathlib import Path

from config import (
    HEADLESS, BROWSER_WIDTH, BROWSER_HEIGHT, LOCALE, TIMEZONE,
    PROXY_URL, SESSIONS_DIR,
)
from core.session import SessionManager
from core.element_resolver import ElementResolver
from core.captcha_handler import CaptchaHandler
from core.human_sim import (
    human_mouse_move, human_click, human_type, human_type_into_focused, human_scroll,
)

logger = logging.getLogger("agent-browser.core")


class BrowserEngine:
    """Main browser engine wrapping Camoufox + Playwright."""

    def __init__(self, proxy_url: Optional[str] = None):
        self.proxy_url = proxy_url or PROXY_URL
        self.session_mgr = SessionManager()
        self.captcha = CaptchaHandler()

        # Playwright objects (set after launch)
        self._playwright = None
        self._browser = None
        self._context = None
        self._pages: list = []
        self._active_page_index: int = 0

        # Per-page resolvers
        self._resolvers: dict[int, ElementResolver] = {}

        self._current_session_name: Optional[str] = None

    @property
    def page(self):
        """Current active page."""
        if not self._pages:
            return None
        idx = min(self._active_page_index, len(self._pages) - 1)
        return self._pages[idx]

    @property
    def context(self):
        return self._context

    def _resolver(self, page=None) -> ElementResolver:
        """Get or create an ElementResolver for the given page."""
        p = page or self.page
        pid = id(p)
        if pid not in self._resolvers:
            self._resolvers[pid] = ElementResolver(p)
        return self._resolvers[pid]

    async def launch(self, session_name: Optional[str] = None):
        """Launch Camoufox browser via Playwright.

        Falls back to regular Firefox if camoufox is not installed.
        """
        from playwright.async_api import async_playwright

        self._playwright = await async_playwright().start()

        # Build launch kwargs
        launch_kwargs = {
            "headless": HEADLESS,
        }

        # Build context kwargs
        context_kwargs = {
            "viewport": {"width": BROWSER_WIDTH, "height": BROWSER_HEIGHT},
            "locale": LOCALE,
            "timezone_id": TIMEZONE,
            "user_agent": None,  # Let Camoufox handle fingerprint
        }

        if self.proxy_url:
            context_kwargs["proxy"] = {"server": self.proxy_url}

        # Load saved session state if exists
        if session_name:
            state_path = self.session_mgr.get_state_path(session_name)
            if state_path:
                context_kwargs["storage_state"] = state_path
                logger.info(f"Loading saved session: {session_name}")
            self._current_session_name = session_name

        # Try Camoufox first, fallback to stock Firefox
        try:
            from camoufox.sync_api import Camoufox
            # camoufox returns a browser instance directly
            # We need the async version
            from camoufox.async_api import AsyncCamoufox
            logger.info("Launching Camoufox (stealth Firefox)...")
            self._browser = await AsyncCamoufox(headless=HEADLESS).__aenter__()
            # Remove user_agent since Camoufox manages fingerprint
            context_kwargs.pop("user_agent", None)
            self._context = await self._browser.new_context(**{
                k: v for k, v in context_kwargs.items() if v is not None
            })
        except (ImportError, Exception) as e:
            logger.warning(f"Camoufox not available ({e}), falling back to stock Firefox")
            self._browser = await self._playwright.firefox.launch(**launch_kwargs)
            context_kwargs.pop("user_agent", None)
            self._context = await self._browser.new_context(**{
                k: v for k, v in context_kwargs.items() if v is not None
            })

        # Open initial page
        page = await self._context.new_page()
        self._pages.append(page)
        self._active_page_index = 0

        # Start CAPTCHA monitoring on the active page
        await self.captcha.start_monitoring(page)

        # Listen for new pages (popups, window.open)
        self._context.on("page", self._on_new_page)

        logger.info(f"Browser launched — {BROWSER_WIDTH}x{BROWSER_HEIGHT}, locale={LOCALE}")
        return self

    def _on_new_page(self, page):
        """Handle new pages opened by the browser (popups etc)."""
        self._pages.append(page)
        logger.info(f"New page opened: {page.url} (tab {len(self._pages) - 1})")

    async def open(self, url: str, session_name: Optional[str] = None) -> dict:
        """Navigate to URL. Optionally switch session first."""
        if session_name and session_name != self._current_session_name:
            await self._switch_session(session_name)

        page = self.page
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(0.5)  # Let page settle

            # Check for CAPTCHA immediately after navigation
            if await self.captcha._check_for_captcha(page):
                logger.warning("CAPTCHA detected after navigation, waiting for resolution...")
                resolved = await self.captcha.wait_for_captcha_resolution(page)
                if not resolved:
                    return {"status": "captcha_timeout", "url": page.url}

            return {"status": "ok", "url": page.url, "title": await page.title()}
        except Exception as e:
            return {"status": "error", "error": str(e)}

    async def click(self, selector_or_ref: str) -> dict:
        """Click an element using human-like mouse movement."""
        resolver = self._resolver()
        target = await resolver.resolve_with_coordinates(selector_or_ref)

        if not target:
            return {"status": "error", "error": f"Element not found: {selector_or_ref}"}

        if self.captcha.is_captcha_active:
            return {"status": "paused", "reason": "CAPTCHA active, waiting for human"}

        await human_click(self.page, target["x"], target["y"])
        await asyncio.sleep(0.3)
        return {"status": "ok", "clicked": selector_or_ref, "x": target["x"], "y": target["y"]}

    async def type_text(self, selector_or_ref: str, text: str, human_speed: bool = True) -> dict:
        """Type text into an element."""
        if self.captcha.is_captcha_active:
            return {"status": "paused", "reason": "CAPTCHA active"}

        resolver = self._resolver()
        locator = await resolver.resolve(selector_or_ref)

        if not locator:
            return {"status": "error", "error": f"Element not found: {selector_or_ref}"}

        if human_speed:
            # Get the selector string for human_type
            await human_type(self.page, selector_or_ref, text)
        else:
            await locator.fill(text)

        return {"status": "ok", "typed": len(text), "into": selector_or_ref}

    async def scroll(self, direction: str = "down", amount: int = 300) -> dict:
        """Scroll the page with human-like behavior."""
        await human_scroll(self.page, direction, amount)
        return {"status": "ok", "direction": direction, "amount": amount}

    async def snapshot(self) -> list[dict]:
        """Take a snapshot of all interactive elements on the page."""
        resolver = self._resolver()
        return await resolver.take_snapshot()

    async def screenshot(self) -> bytes:
        """Take a screenshot of the current page, returns PNG bytes."""
        return await self.page.screenshot(type="png")

    async def wait(self, seconds: float) -> dict:
        """Wait for specified time."""
        await asyncio.sleep(seconds)
        return {"status": "ok", "waited": seconds}

    async def press_key(self, key: str) -> dict:
        """Press a keyboard key."""
        await self.page.keyboard.press(key)
        await asyncio.sleep(0.1)
        return {"status": "ok", "key": key}

    async def new_tab(self, url: Optional[str] = None) -> dict:
        """Open a new tab, optionally navigating to a URL."""
        page = await self._context.new_page()
        self._pages.append(page)
        self._active_page_index = len(self._pages) - 1

        if url:
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)

        return {
            "status": "ok",
            "tab_index": self._active_page_index,
            "url": page.url,
        }

    async def switch_tab(self, index: int) -> dict:
        """Switch to a tab by index."""
        # Clean up closed pages
        self._pages = [p for p in self._pages if not p.is_closed()]

        if index < 0 or index >= len(self._pages):
            return {"status": "error", "error": f"Tab {index} not found. Have {len(self._pages)} tabs."}

        self._active_page_index = index
        page = self._pages[index]
        await page.bring_to_front()
        return {"status": "ok", "tab_index": index, "url": page.url, "title": await page.title()}

    async def read_text(self, selector: str) -> dict:
        """Read text content from an element."""
        resolver = self._resolver()
        locator = await resolver.resolve(selector)

        if not locator:
            return {"status": "error", "error": f"Element not found: {selector}"}

        text = await locator.inner_text()
        return {"status": "ok", "text": text}

    async def get_url(self) -> dict:
        """Get the current page URL and title."""
        page = self.page
        return {"url": page.url, "title": await page.title()}

    async def save_session(self, name: str) -> dict:
        """Save current browser session to disk."""
        path = await self.session_mgr.save_session(self._context, name)
        self._current_session_name = name
        return {"status": "ok", "session": name, "path": path}

    async def load_session(self, name: str) -> dict:
        """Load a saved session by restarting context with saved state."""
        if not self.session_mgr.session_exists(name):
            return {"status": "error", "error": f"Session '{name}' not found"}

        await self._switch_session(name)
        return {"status": "ok", "session": name}

    async def _switch_session(self, name: str):
        """Close current context and reopen with a different session."""
        state_path = self.session_mgr.get_state_path(name)

        # Stop captcha monitoring
        await self.captcha.stop_monitoring()

        # Close old context
        if self._context:
            await self._context.close()

        # Build new context
        context_kwargs = {
            "viewport": {"width": BROWSER_WIDTH, "height": BROWSER_HEIGHT},
            "locale": LOCALE,
            "timezone_id": TIMEZONE,
        }
        if state_path:
            context_kwargs["storage_state"] = state_path
        if self.proxy_url:
            context_kwargs["proxy"] = {"server": self.proxy_url}

        self._context = await self._browser.new_context(**context_kwargs)
        self._pages.clear()
        self._resolvers.clear()

        page = await self._context.new_page()
        self._pages.append(page)
        self._active_page_index = 0
        self._current_session_name = name

        # Restart captcha monitoring
        await self.captcha.start_monitoring(page)

        self._context.on("page", self._on_new_page)
        logger.info(f"Switched to session: {name}")

    async def get_tab_list(self) -> list[dict]:
        """Return info about all open tabs."""
        self._pages = [p for p in self._pages if not p.is_closed()]
        tabs = []
        for i, page in enumerate(self._pages):
            try:
                tabs.append({
                    "index": i,
                    "url": page.url,
                    "title": await page.title(),
                    "active": i == self._active_page_index,
                })
            except Exception:
                tabs.append({"index": i, "url": "closed", "title": "", "active": False})
        return tabs

    async def close(self):
        """Shut down browser and Playwright."""
        await self.captcha.stop_monitoring()
        if self._context:
            try:
                await self._context.close()
            except Exception:
                pass
        if self._browser:
            try:
                await self._browser.close()
            except Exception:
                pass
        if self._playwright:
            await self._playwright.stop()
        logger.info("Browser engine shut down")
