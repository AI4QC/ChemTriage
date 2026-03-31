"""Browser-assisted supplier page fetching helpers."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - exercised when Playwright is unavailable
    sync_playwright = None


_DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122.0.0.0 Safari/537.36"
)

_BROWSER_CHANNEL_CANDIDATES: tuple[tuple[str, str], ...] = (
    ("chrome", "/Applications/Google Chrome.app"),
    ("msedge", "/Applications/Microsoft Edge.app"),
)


def _available_browser_channel() -> str | None:
    for channel, app_path in _BROWSER_CHANNEL_CANDIDATES:
        if Path(app_path).exists():
            return channel
    return None


def fetch_page_html(
    url: str,
    *,
    timeout_ms: int = 30_000,
    locale: str = "en-US",
    user_agent: str = _DEFAULT_USER_AGENT,
    wait_until: str = "domcontentloaded",
) -> str | None:
    """Fetch rendered page HTML through Playwright when available."""
    if sync_playwright is None:
        return None

    launch_attempts: list[dict[str, Any]] = []
    preferred_channel = os.environ.get("CHEMCONSENSUS_BROWSER_CHANNEL", "").strip() or _available_browser_channel()
    if preferred_channel:
        launch_attempts.append({"headless": True, "channel": preferred_channel})
    launch_attempts.append({"headless": True})

    for launch_kwargs in launch_attempts:
        try:
            with sync_playwright() as playwright_instance:
                browser = playwright_instance.chromium.launch(**launch_kwargs)
                try:
                    page = browser.new_page(locale=locale, user_agent=user_agent)
                    page.goto(url, wait_until=wait_until, timeout=timeout_ms)
                    return page.content()
                finally:
                    browser.close()
        except Exception:
            continue
    return None


def browser_fetch_available() -> bool:
    """Return True when Playwright browser fetch is available."""
    return sync_playwright is not None
