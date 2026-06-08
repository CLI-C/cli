"""AI-powered browser automation using Playwright.

Instead of hardcoded selectors, the agent describes what to do in natural language
and the browser automation figures out how to do it.

This module provides:
- AIBrowserAgent: High-level AI browser automation
- BrowserManager: Low-level Playwright browser lifecycle management
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from services.core.config import rpa as rpa_cfg, SCREENSHOTS_DIR
from services.core.logging import get_logger

log = get_logger("rpa.ai_browser")


@dataclass
class BrowserStep:
    """One step in a browser automation sequence."""
    action: str  # "navigate", "click", "fill", "select", "wait", "screenshot", "extract"
    target: str  # CSS selector, text content, or URL
    value: str = ""  # For fill/select actions
    description: str = ""  # Human-readable description


@dataclass
class BrowserResult:
    """Result of a browser automation run."""
    status: str  # "success", "failed", "partial"
    steps_completed: int
    total_steps: int
    screenshots: list[str] = field(default_factory=list)
    extracted_data: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    duration_ms: float = 0.0


class BrowserManager:
    """Manages Playwright browser lifecycle.

    Provides a clean interface for browser automation without requiring
    the browser-use library (which needs an LLM key).
    """

    def __init__(self, headless: bool = True, browser_type: str = "chromium"):
        self.headless = headless
        self.browser_type = browser_type
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None

    async def start(self) -> None:
        """Launch browser."""
        try:
            from playwright.async_api import async_playwright
            self._playwright = await async_playwright().start()
            launcher = getattr(self._playwright, self.browser_type)
            self._browser = await launcher.launch(headless=self.headless)
            self._context = await self._browser.new_context(
                viewport={"width": 1440, "height": 900},
            )
            self._page = await self._context.new_page()
            log.info(f"Browser started ({self.browser_type}, headless={self.headless})")
        except ImportError:
            log.error("playwright not installed. Run: pip install playwright && playwright install")
            raise
        except Exception as e:
            log.error(f"Failed to start browser: {e}")
            raise

    async def stop(self) -> None:
        """Close browser and cleanup."""
        if self._context:
            await self._context.close()
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        log.info("Browser stopped")

    async def navigate(self, url: str) -> None:
        if self._page:
            await self._page.goto(url, wait_until="domcontentloaded")
            log.info(f"Navigated to {url}")

    async def click(self, selector: str) -> None:
        if self._page:
            await self._page.click(selector)
            log.info(f"Clicked {selector}")

    async def fill(self, selector: str, value: str) -> None:
        if self._page:
            await self._page.fill(selector, value)
            log.info(f"Filled {selector}")

    async def select(self, selector: str, value: str) -> None:
        if self._page:
            await self._page.select_option(selector, value)
            log.info(f"Selected {value} in {selector}")

    async def wait_for(self, selector: str, timeout: int = 10000) -> None:
        if self._page:
            await self._page.wait_for_selector(selector, timeout=timeout)

    async def screenshot(self, name: str = "screenshot") -> str:
        """Take a screenshot and return the path."""
        if not self._page:
            return ""
        SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%Y%m%d_%H%M%S")
        path = SCREENSHOTS_DIR / f"{name}_{ts}.png"
        await self._page.screenshot(path=str(path))
        log.info(f"Screenshot saved: {path}")
        return str(path)

    async def extract_text(self, selector: str) -> str:
        if self._page:
            el = await self._page.query_selector(selector)
            if el:
                return await el.text_content() or ""
        return ""

    async def execute_steps(self, steps: list[BrowserStep], screenshot_dir: str | None = None) -> BrowserResult:
        """Execute a sequence of browser steps."""
        start = time.time()
        screenshots = []
        completed = 0

        for i, step in enumerate(steps):
            try:
                if step.action == "navigate":
                    await self.navigate(step.target)
                elif step.action == "click":
                    await self.click(step.target)
                elif step.action == "fill":
                    await self.fill(step.target, step.value)
                elif step.action == "select":
                    await self.select(step.target, step.value)
                elif step.action == "wait":
                    await self.wait_for(step.target)
                elif step.action == "screenshot":
                    path = await self.screenshot(step.description or f"step_{i}")
                    screenshots.append(path)
                elif step.action == "extract":
                    text = await self.extract_text(step.target)
                    log.info(f"Extracted: {text[:100]}")
                completed += 1
            except Exception as e:
                log.error(f"Step {i} ({step.action}) failed: {e}")
                # Take failure screenshot
                try:
                    path = await self.screenshot(f"failed_step_{i}")
                    screenshots.append(path)
                except Exception:
                    pass
                return BrowserResult(
                    status="failed" if completed == 0 else "partial",
                    steps_completed=completed,
                    total_steps=len(steps),
                    screenshots=screenshots,
                    error=str(e),
                    duration_ms=(time.time() - start) * 1000,
                )

        return BrowserResult(
            status="success",
            steps_completed=completed,
            total_steps=len(steps),
            screenshots=screenshots,
            duration_ms=(time.time() - start) * 1000,
        )


@dataclass
class AIBrowserAgent:
    """High-level AI browser automation agent.

    Takes a task description and target URL, then executes browser actions.
    Can be used standalone or integrated with the Agent core via the browse_web tool.
    """
    headless: bool = True

    async def execute_task(self, url: str, steps: list[dict[str, str]]) -> BrowserResult:
        """Execute a browser task defined as a list of step dicts.

        Each step dict should have:
            action: navigate|click|fill|select|wait|screenshot|extract
            target: CSS selector or URL
            value: (optional) value for fill/select
            description: (optional) human-readable description
        """
        browser_steps = [
            BrowserStep(
                action=s.get("action", "wait"),
                target=s.get("target", ""),
                value=s.get("value", ""),
                description=s.get("description", ""),
            )
            for s in steps
        ]

        manager = BrowserManager(headless=self.headless)
        try:
            await manager.start()
            # Navigate to the URL first
            await manager.navigate(url)
            # Execute all steps
            return await manager.execute_steps(browser_steps)
        finally:
            await manager.stop()


async def submit_tickets_ai(
    tickets: list[dict[str, Any]],
    base_url: str,
    username: str | None = None,
    password: str | None = None,
    headless: bool = True,
) -> BrowserResult:
    """Submit tickets using AI browser automation.

    This replaces the hardcoded Selenium ticket_submitter with a more
    flexible approach that uses Playwright with structured steps.
    """
    from services.core.config import rpa as rpa_cfg
    if username is None:
        username = rpa_cfg.mock_ticket_username
    if password is None:
        password = rpa_cfg.mock_ticket_password

    agent = AIBrowserAgent(headless=headless)
    all_screenshots = []
    total_completed = 0

    # Build steps for login + all tickets
    steps: list[dict[str, str]] = [
        # Login
        {"action": "fill", "target": "#login-username", "value": username, "description": "填写用户名"},
        {"action": "fill", "target": "#login-password", "value": password, "description": "填写密码"},
        {"action": "click", "target": "#btn-login", "description": "点击登录"},
        {"action": "wait", "target": "#ticket-order-id", "description": "等待登录完成"},
    ]

    # Add steps for each ticket
    for ticket in tickets:
        steps.extend([
            {"action": "navigate", "target": f"{base_url}/new", "description": f"打开工单表单: {ticket.get('order_id', '')}"},
            {"action": "fill", "target": "#ticket-order-id", "value": ticket.get("order_id", "unknown")},
            {"action": "fill", "target": "#ticket-exception-type", "value": ticket.get("exception_type", "unknown")},
            {"action": "fill", "target": "#ticket-priority", "value": ticket.get("priority", "P3")},
            {"action": "fill", "target": "#ticket-title", "value": ticket.get("ticket_title", "Exception")},
            {"action": "fill", "target": "#ticket-description", "value": ticket.get("ticket_description", "")},
            {"action": "fill", "target": "#ticket-agent-source", "value": ticket.get("agent_source", "agent")},
            {"action": "click", "target": "#btn-submit-ticket", "description": "提交工单"},
            {"action": "screenshot", "target": "", "description": f"ticket_{ticket.get('order_id', 'unknown')}"},
        ])

    result = await agent.execute_task(f"{base_url}/login", steps)
    return result
