"""Element resolver: handles Shadow DOM, iframes, coordinate fallback, and element snapshots."""

import asyncio
from typing import Optional


class ElementResolver:
    """Resolves elements across Shadow DOM boundaries and nested iframes.

    Provides a snapshot system that assigns reference IDs to all interactive
    elements on the page, so agents can refer to elements by ID.
    """

    def __init__(self, page):
        self.page = page
        self._snapshot_cache: dict[str, dict] = {}
        self._snapshot_counter = 0

    async def resolve(self, selector_or_ref: str):
        """Resolve a selector or reference ID to a Playwright locator.

        Tries in order:
        1. Reference ID from snapshot cache (e.g. "ref:12")
        2. Standard CSS/Playwright selector
        3. Shadow DOM piercing selector
        4. iframe traversal
        """
        # Check if it's a snapshot reference ID
        if selector_or_ref.startswith("ref:"):
            ref_id = selector_or_ref
            if ref_id in self._snapshot_cache:
                info = self._snapshot_cache[ref_id]
                return await self._resolve_from_snapshot(info)

        # Try standard selector first
        locator = self.page.locator(selector_or_ref).first
        try:
            if await locator.count() > 0:
                return locator
        except Exception:
            pass

        # Try Shadow DOM piercing
        locator = await self._resolve_shadow_dom(selector_or_ref)
        if locator:
            return locator

        # Try iframes
        locator = await self._resolve_in_iframes(selector_or_ref)
        if locator:
            return locator

        return None

    async def resolve_with_coordinates(self, selector_or_ref: str) -> Optional[dict]:
        """Resolve element and return its center coordinates for clicking.

        Returns dict with {locator, x, y} or None.
        """
        locator = await self.resolve(selector_or_ref)
        if locator:
            try:
                box = await locator.bounding_box()
                if box:
                    return {
                        "locator": locator,
                        "x": box["x"] + box["width"] / 2,
                        "y": box["y"] + box["height"] / 2,
                    }
            except Exception:
                pass

        # Fallback: try coordinate-based lookup from snapshot
        if selector_or_ref.startswith("ref:") and selector_or_ref in self._snapshot_cache:
            info = self._snapshot_cache[selector_or_ref]
            if "x" in info and "y" in info:
                return {"locator": None, "x": info["x"], "y": info["y"]}

        return None

    async def _resolve_shadow_dom(self, selector: str):
        """Attempt to find element inside Shadow DOM roots."""
        try:
            result = await self.page.evaluate(f"""() => {{
                function queryShadow(root, sel) {{
                    let el = root.querySelector(sel);
                    if (el) return true;
                    const shadows = root.querySelectorAll('*');
                    for (const node of shadows) {{
                        if (node.shadowRoot) {{
                            el = queryShadow(node.shadowRoot, sel);
                            if (el) return true;
                        }}
                    }}
                    return false;
                }}
                return queryShadow(document, {repr(selector)});
            }}""")
            if result:
                # Use Playwright's built-in shadow piercing
                locator = self.page.locator(f"css:light({selector})").first
                if await locator.count() > 0:
                    return locator
                # Try with >> shadow piercing syntax
                locator = self.page.locator(selector).first
                return locator if await locator.count() > 0 else None
        except Exception:
            return None

    async def _resolve_in_iframes(self, selector: str):
        """Search for element inside all iframes on the page."""
        frames = self.page.frames
        for frame in frames:
            if frame == self.page.main_frame:
                continue
            try:
                locator = frame.locator(selector).first
                if await locator.count() > 0:
                    return locator
            except Exception:
                continue
        return None

    async def _resolve_from_snapshot(self, info: dict):
        """Resolve element from cached snapshot info."""
        if "frame_url" in info and info["frame_url"]:
            for frame in self.page.frames:
                if info["frame_url"] in (frame.url or ""):
                    try:
                        locator = frame.locator(info["selector"]).first
                        if await locator.count() > 0:
                            return locator
                    except Exception:
                        continue

        try:
            locator = self.page.locator(info["selector"]).first
            if await locator.count() > 0:
                return locator
        except Exception:
            pass
        return None

    async def take_snapshot(self) -> list[dict]:
        """Capture all interactive elements on the page with reference IDs.

        Returns a list of elements with:
        - ref: reference ID (e.g. "ref:1")
        - tag: HTML tag name
        - type: element type (button, input, link, etc.)
        - text: visible text content
        - selector: CSS selector
        - attributes: relevant attributes (href, placeholder, name, etc.)
        - x, y: center coordinates
        """
        self._snapshot_cache.clear()
        self._snapshot_counter = 0

        js_code = """() => {
            const results = [];
            const interactiveSelectors = [
                'a[href]', 'button', 'input', 'textarea', 'select',
                '[role="button"]', '[role="link"]', '[role="tab"]',
                '[role="menuitem"]', '[role="checkbox"]', '[role="radio"]',
                '[onclick]', '[tabindex]', 'label[for]',
                'summary', 'details', '[contenteditable="true"]'
            ];

            function getSelector(el) {
                if (el.id) return '#' + CSS.escape(el.id);
                if (el.name) return el.tagName.toLowerCase() + '[name="' + el.name + '"]';

                let path = [];
                let current = el;
                while (current && current !== document.body) {
                    let selector = current.tagName.toLowerCase();
                    if (current.id) {
                        selector = '#' + CSS.escape(current.id);
                        path.unshift(selector);
                        break;
                    }
                    const parent = current.parentElement;
                    if (parent) {
                        const siblings = Array.from(parent.children).filter(
                            c => c.tagName === current.tagName
                        );
                        if (siblings.length > 1) {
                            const idx = siblings.indexOf(current) + 1;
                            selector += ':nth-of-type(' + idx + ')';
                        }
                    }
                    path.unshift(selector);
                    current = current.parentElement;
                }
                return path.join(' > ');
            }

            function processElements(root, frameUrl) {
                const selector = interactiveSelectors.join(', ');
                let elements;
                try {
                    elements = root.querySelectorAll(selector);
                } catch(e) {
                    return;
                }

                for (const el of elements) {
                    const rect = el.getBoundingClientRect();
                    if (rect.width === 0 && rect.height === 0) continue;
                    if (rect.top > window.innerHeight + 500) continue;

                    const text = (el.innerText || el.textContent || '').trim().slice(0, 100);
                    const tag = el.tagName.toLowerCase();
                    let elType = tag;
                    if (tag === 'input') elType = 'input[' + (el.type || 'text') + ']';
                    if (tag === 'a') elType = 'link';
                    if (el.getAttribute('role')) elType = el.getAttribute('role');

                    results.push({
                        tag: tag,
                        type: elType,
                        text: text,
                        selector: getSelector(el),
                        frame_url: frameUrl || '',
                        x: Math.round(rect.x + rect.width / 2),
                        y: Math.round(rect.y + rect.height / 2),
                        href: el.href || '',
                        placeholder: el.placeholder || '',
                        name: el.name || '',
                        aria_label: el.getAttribute('aria-label') || '',
                        value: (tag === 'input' || tag === 'textarea') ? (el.value || '').slice(0, 50) : '',
                    });
                }

                // Recurse into shadow roots
                const allEls = root.querySelectorAll('*');
                for (const el of allEls) {
                    if (el.shadowRoot) {
                        processElements(el.shadowRoot, frameUrl);
                    }
                }
            }

            processElements(document, '');
            return results;
        }"""

        elements = []

        # Main page
        try:
            main_elements = await self.page.evaluate(js_code)
            elements.extend(main_elements or [])
        except Exception:
            pass

        # Iframes
        for frame in self.page.frames:
            if frame == self.page.main_frame:
                continue
            try:
                frame_elements = await frame.evaluate(js_code)
                for el in (frame_elements or []):
                    el["frame_url"] = frame.url
                elements.extend(frame_elements or [])
            except Exception:
                continue

        # Assign reference IDs
        snapshot = []
        for el in elements:
            self._snapshot_counter += 1
            ref_id = f"ref:{self._snapshot_counter}"
            el["ref"] = ref_id
            self._snapshot_cache[ref_id] = el
            snapshot.append(el)

        return snapshot
