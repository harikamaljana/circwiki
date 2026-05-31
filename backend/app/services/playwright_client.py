"""
Playwright browser singleton.

Initialized once in app lifespan (main.py). All cricket scraping goes
through fetch_page_content() which opens a fresh page, fetches the URL,
and closes the page.
"""

import logging

from playwright.async_api import Browser, Playwright, async_playwright

logger = logging.getLogger(__name__)

_playwright: Playwright | None = None
_browser: Browser | None = None


async def start() -> None:
    global _playwright, _browser
    _playwright = await async_playwright().__aenter__()
    _browser = await _playwright.webkit.launch()
    logger.info("Playwright WebKit browser started")


async def stop() -> None:
    global _playwright, _browser
    if _browser:
        await _browser.close()
        _browser = None
    if _playwright:
        await _playwright.__aexit__(None, None, None)
        _playwright = None
    logger.info("Playwright WebKit browser stopped")


async def fetch_page_content(url: str, wait_ms: int = 1500) -> str:
    """Fetch a URL via WebKit, return full page HTML after JS hydration."""
    if _browser is None:
        raise RuntimeError("Playwright browser not initialised — call start() first")
    page = await _browser.new_page()
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=20000)
        if wait_ms:
            await page.wait_for_timeout(wait_ms)
        return await page.content()
    finally:
        await page.close()
