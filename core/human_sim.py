"""Human simulation layer: Bezier mouse movement, realistic typing, natural scrolling."""

import asyncio
import random
import math
from typing import Tuple, List


def _bezier_curve(
    start: Tuple[float, float],
    end: Tuple[float, float],
    steps: int = 25,
) -> List[Tuple[int, int]]:
    """Generate points along a cubic Bezier curve between start and end.

    Uses two random control points to create a natural-looking arc,
    not a straight line.
    """
    sx, sy = start
    ex, ey = end

    dx = ex - sx
    dy = ey - sy

    # Two random control points offset from the straight line
    cp1x = sx + dx * random.uniform(0.2, 0.4) + random.uniform(-40, 40)
    cp1y = sy + dy * random.uniform(0.2, 0.4) + random.uniform(-40, 40)
    cp2x = sx + dx * random.uniform(0.6, 0.8) + random.uniform(-40, 40)
    cp2y = sy + dy * random.uniform(0.6, 0.8) + random.uniform(-40, 40)

    points = []
    for i in range(steps + 1):
        t = i / steps
        inv = 1 - t
        # Cubic Bezier formula
        x = (inv**3 * sx
             + 3 * inv**2 * t * cp1x
             + 3 * inv * t**2 * cp2x
             + t**3 * ex)
        y = (inv**3 * sy
             + 3 * inv**2 * t * cp1y
             + 3 * inv * t**2 * cp2y
             + t**3 * ey)
        points.append((int(x), int(y)))

    return points


async def human_mouse_move(
    page,
    target_x: float,
    target_y: float,
    steps: int = 25,
    duration_min: float = 0.3,
    duration_max: float = 0.8,
):
    """Move mouse from current position to target using a Bezier curve.

    The mouse follows a natural arc with variable speed (faster in the
    middle, slower at start/end).
    """
    # Get current mouse position from page evaluate
    current = await page.evaluate("""() => {
        return {x: window._mouseX || 0, y: window._mouseY || 0};
    }""")
    start_x = current.get("x", 0)
    start_y = current.get("y", 0)

    points = _bezier_curve((start_x, start_y), (target_x, target_y), steps)
    total_duration = random.uniform(duration_min, duration_max)
    step_delay = total_duration / max(len(points), 1)

    for i, (px, py) in enumerate(points):
        await page.mouse.move(px, py)
        # Variable delay: slower at start/end, faster in middle (ease-in-out)
        progress = i / max(len(points) - 1, 1)
        speed_factor = 0.5 + 0.5 * math.sin(progress * math.pi)
        delay = step_delay * (2.0 - speed_factor)
        await asyncio.sleep(delay)

    # Track position for next call
    await page.evaluate(f"() => {{ window._mouseX = {target_x}; window._mouseY = {target_y}; }}")


async def human_click(
    page,
    x: float,
    y: float,
    steps: int = 25,
    button: str = "left",
):
    """Move to target with Bezier curve, then click with a small random offset."""
    # Add small random offset to avoid pixel-perfect clicking
    offset_x = x + random.uniform(-2, 2)
    offset_y = y + random.uniform(-2, 2)

    await human_mouse_move(page, offset_x, offset_y, steps)

    # Small pre-click pause (like a human confirming the target)
    await asyncio.sleep(random.uniform(0.05, 0.15))

    await page.mouse.click(offset_x, offset_y, button=button)

    # Small post-click pause
    await asyncio.sleep(random.uniform(0.1, 0.3))


async def human_type(
    page,
    selector: str,
    text: str,
    delay_min: float = 0.06,
    delay_max: float = 0.12,
):
    """Type text character by character with random delays like a real human.

    Occasionally pauses longer (simulating thinking) and varies speed
    between characters.
    """
    element = page.locator(selector).first
    await element.click()
    await asyncio.sleep(random.uniform(0.1, 0.3))

    for i, char in enumerate(text):
        await element.press_sequentially(char, delay=0)

        # Base delay between keystrokes
        delay = random.uniform(delay_min, delay_max)

        # Occasional longer pause (1 in 15 chance) to simulate thinking
        if random.random() < 0.07:
            delay += random.uniform(0.2, 0.5)

        # Slightly faster for spaces (natural typing rhythm)
        if char == " ":
            delay *= 0.7

        await asyncio.sleep(delay)


async def human_type_into_focused(
    page,
    text: str,
    delay_min: float = 0.06,
    delay_max: float = 0.12,
):
    """Type text into the currently focused element."""
    for char in text:
        await page.keyboard.press(char) if len(char) > 1 else await page.keyboard.type(char, delay=0)

        delay = random.uniform(delay_min, delay_max)
        if random.random() < 0.07:
            delay += random.uniform(0.2, 0.5)
        if char == " ":
            delay *= 0.7
        await asyncio.sleep(delay)


async def human_scroll(
    page,
    direction: str = "down",
    amount: int = 300,
):
    """Scroll the page with natural variation in distance and speed."""
    actual_amount = amount + random.randint(-50, 50)
    if direction == "up":
        actual_amount = -abs(actual_amount)
    else:
        actual_amount = abs(actual_amount)

    # Scroll in chunks for smoothness
    chunks = random.randint(3, 6)
    chunk_size = actual_amount / chunks

    for _ in range(chunks):
        await page.mouse.wheel(0, chunk_size)
        await asyncio.sleep(random.uniform(0.02, 0.08))

    # Post-scroll pause
    await asyncio.sleep(random.uniform(0.2, 0.5))
