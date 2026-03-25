"""CAPTCHA detection and pause handler.

Runs passive detection in the background. When a CAPTCHA is found,
pauses all agent actions and waits for human resolution via the live stream.
"""

import asyncio
import logging
import time
from typing import Optional, Callable

from config import CAPTCHA_WAIT_TIMEOUT

logger = logging.getLogger("agent-browser.captcha")


class CaptchaHandler:
    """Detects CAPTCHAs on page and manages the pause/resume flow."""

    CAPTCHA_INDICATORS = [
        # reCAPTCHA
        'iframe[src*="recaptcha"]',
        'iframe[src*="google.com/recaptcha"]',
        "#recaptcha",
        ".g-recaptcha",
        # Cloudflare Turnstile
        'iframe[src*="challenges.cloudflare.com"]',
        "#cf-turnstile",
        ".cf-turnstile",
        # hCaptcha
        'iframe[src*="hcaptcha.com"]',
        ".h-captcha",
        # Generic challenge pages
        "#challenge-running",
        "#challenge-form",
        ".captcha-container",
        "[data-captcha]",
    ]

    CAPTCHA_CLEARED_CHECKS = [
        # reCAPTCHA solved
        '.recaptcha-checkbox-checked',
        # Generic: challenge element gone
    ]

    def __init__(self):
        self.is_captcha_active = False
        self.captcha_detected_at: Optional[float] = None
        self._monitoring = False
        self._monitor_task: Optional[asyncio.Task] = None
        self._on_captcha_detected: Optional[Callable] = None
        self._on_captcha_cleared: Optional[Callable] = None

    def on_captcha_detected(self, callback: Callable):
        self._on_captcha_detected = callback

    def on_captcha_cleared(self, callback: Callable):
        self._on_captcha_cleared = callback

    async def start_monitoring(self, page):
        """Start passive CAPTCHA monitoring in the background."""
        self._monitoring = True
        self._monitor_task = asyncio.create_task(self._monitor_loop(page))

    async def stop_monitoring(self):
        self._monitoring = False
        if self._monitor_task:
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except asyncio.CancelledError:
                pass

    async def _monitor_loop(self, page):
        """Check for CAPTCHAs every 2 seconds."""
        while self._monitoring:
            try:
                detected = await self._check_for_captcha(page)

                if detected and not self.is_captcha_active:
                    self.is_captcha_active = True
                    self.captcha_detected_at = time.time()
                    logger.warning("CAPTCHA detected! Pausing agent actions.")
                    if self._on_captcha_detected:
                        await self._on_captcha_detected()

                elif not detected and self.is_captcha_active:
                    self.is_captcha_active = False
                    elapsed = time.time() - (self.captcha_detected_at or time.time())
                    logger.info(f"CAPTCHA cleared after {elapsed:.1f}s")
                    self.captcha_detected_at = None
                    if self._on_captcha_cleared:
                        await self._on_captcha_cleared()

            except Exception as e:
                logger.debug(f"CAPTCHA monitor error (non-fatal): {e}")

            await asyncio.sleep(2)

    async def _check_for_captcha(self, page) -> bool:
        """Check if any CAPTCHA indicator is visible on the page."""
        for selector in self.CAPTCHA_INDICATORS:
            try:
                locator = page.locator(selector).first
                if await locator.count() > 0:
                    visible = await locator.is_visible()
                    if visible:
                        return True
            except Exception:
                continue

        # Also check via page content for Cloudflare challenge page
        try:
            title = await page.title()
            if title and any(
                t in title.lower()
                for t in ["just a moment", "attention required", "checking your browser"]
            ):
                return True
        except Exception:
            pass

        return False

    async def wait_for_captcha_resolution(self, page, timeout: Optional[int] = None) -> bool:
        """Block until CAPTCHA is cleared or timeout expires.

        Returns True if cleared, False if timed out.
        """
        timeout = timeout or CAPTCHA_WAIT_TIMEOUT
        start = time.time()

        while time.time() - start < timeout:
            if not await self._check_for_captcha(page):
                self.is_captcha_active = False
                self.captcha_detected_at = None
                return True
            await asyncio.sleep(1)

        logger.error(f"CAPTCHA not resolved within {timeout}s timeout")
        return False

    def get_status(self) -> dict:
        """Return current CAPTCHA status for MCP tool."""
        result = {
            "captcha_active": self.is_captcha_active,
            "waiting_for_human": self.is_captcha_active,
        }
        if self.captcha_detected_at:
            result["seconds_waiting"] = round(time.time() - self.captcha_detected_at, 1)
            result["timeout_seconds"] = CAPTCHA_WAIT_TIMEOUT
        return result
