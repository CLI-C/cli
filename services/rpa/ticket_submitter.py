from __future__ import annotations

import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any


DEFAULT_SCREENSHOT_DIR = Path("data/processed/rpa_screenshots")


class SeleniumRpaError(RuntimeError):
    """Raised when Selenium RPA execution cannot complete."""


class SeleniumRpaUnavailable(SeleniumRpaError):
    """Raised when Selenium or a browser driver is not available."""


def submit_tickets_to_mock_system(
    tickets: list[dict[str, Any]],
    *,
    base_url: str,
    screenshot_dir: Path | str = DEFAULT_SCREENSHOT_DIR,
    username: str | None = None,
    password: str | None = None,
) -> dict[str, Any]:
    """Submit generated tickets to the Mock Ticket System through Selenium.

    The function intentionally uses a real browser automation layer instead of
    posting directly to an API, so the project has auditable RPA execution
    evidence: selectors, screenshots, timing, and failure reasons.
    """

    started = time.monotonic()
    screenshot_root = Path(screenshot_dir)
    screenshot_root.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    driver = None

    try:
        driver, wait_factory = _build_driver()
        _login(
            driver=driver,
            wait_factory=wait_factory,
            base_url=base_url,
            username=username or os.getenv("MOCK_TICKET_USERNAME", "ops_user"),
            password=password or os.getenv("MOCK_TICKET_PASSWORD", "P@ssw0rd"),
        )
        for ticket in tickets:
            results.append(
                _submit_one_ticket(
                    driver=driver,
                    wait_factory=wait_factory,
                    base_url=base_url,
                    ticket=ticket,
                    screenshot_root=screenshot_root,
                )
            )
    except Exception as exc:  # noqa: BLE001
        existing_orders = {item.get("order_id") for item in results}
        for ticket in tickets:
            if ticket.get("order_id") in existing_orders:
                continue
            results.append(_failure_result(ticket, exc))
    finally:
        if driver is not None:
            try:
                driver.quit()
            except Exception:
                pass

    elapsed_ms = int((time.monotonic() - started) * 1000)
    success_total = sum(1 for item in results if item.get("status") == "success")
    failed_total = sum(1 for item in results if item.get("status") != "success")
    return {
        "mode": "selenium",
        "target_url": base_url,
        "total": len(tickets),
        "success_total": success_total,
        "failed_total": failed_total,
        "duration_ms": elapsed_ms,
        "results": results,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }


def _build_driver() -> tuple[Any, Any]:
    try:
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options as ChromeOptions
        from selenium.webdriver.chrome.service import Service as ChromeService
        from selenium.webdriver.edge.options import Options as EdgeOptions
        from selenium.webdriver.edge.service import Service as EdgeService
        from selenium.webdriver.support.ui import WebDriverWait
    except ImportError as exc:
        raise SeleniumRpaUnavailable(
            "Selenium 未安装，无法执行浏览器 RPA。请先安装依赖：python -m pip install selenium"
        ) from exc

    browser = os.getenv("RPA_BROWSER", "chrome").strip().lower()
    headless = os.getenv("RPA_HEADLESS", "1").strip() != "0"
    timeout_seconds = int(os.getenv("RPA_WAIT_SECONDS", "10"))
    profile_dir = Path(os.getenv("RPA_BROWSER_PROFILE_DIR", f".tmp/selenium_profile_{os.getpid()}_{int(time.time() * 1000)}"))
    profile_dir.mkdir(parents=True, exist_ok=True)

    use_selenium_manager = os.getenv("RPA_USE_SELENIUM_MANAGER", "0").strip() == "1"
    try:
        if browser == "edge":
            driver_path = os.getenv("EDGEDRIVER_PATH") or os.getenv("RPA_DRIVER_PATH")
            if not driver_path and not use_selenium_manager:
                raise SeleniumRpaUnavailable(
                    "未配置 Edge WebDriver。请设置 EDGEDRIVER_PATH，或设置 RPA_USE_SELENIUM_MANAGER=1 让 Selenium 自动下载。"
                )
            options = EdgeOptions()
            if headless:
                options.add_argument("--headless=new")
            options.add_argument("--disable-gpu")
            options.add_argument("--window-size=1440,1000")
            options.add_argument("--disable-extensions")
            options.add_argument("--disable-dev-shm-usage")
            options.add_argument("--disable-crash-reporter")
            options.add_argument("--disable-breakpad")
            options.add_argument("--no-first-run")
            options.add_argument("--no-default-browser-check")
            options.add_argument("--remote-debugging-port=0")
            options.add_argument(f"--user-data-dir={profile_dir.resolve()}")
            service = EdgeService(executable_path=driver_path) if driver_path else None
            driver = webdriver.Edge(service=service, options=options)
        else:
            driver_path = os.getenv("CHROMEDRIVER_PATH") or os.getenv("RPA_DRIVER_PATH")
            if not driver_path and not use_selenium_manager:
                raise SeleniumRpaUnavailable(
                    "未配置 Chrome WebDriver。请设置 CHROMEDRIVER_PATH，或设置 RPA_USE_SELENIUM_MANAGER=1 让 Selenium 自动下载。"
                )
            options = ChromeOptions()
            if headless:
                options.add_argument("--headless=new")
            options.add_argument("--disable-gpu")
            options.add_argument("--window-size=1440,1000")
            options.add_argument("--no-sandbox")
            options.add_argument("--disable-extensions")
            options.add_argument("--disable-dev-shm-usage")
            options.add_argument("--disable-crash-reporter")
            options.add_argument("--disable-breakpad")
            options.add_argument("--no-first-run")
            options.add_argument("--no-default-browser-check")
            options.add_argument("--remote-debugging-port=0")
            options.add_argument(f"--user-data-dir={profile_dir.resolve()}")
            service = ChromeService(executable_path=driver_path) if driver_path else None
            driver = webdriver.Chrome(service=service, options=options)
    except SeleniumRpaUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001
        raise SeleniumRpaUnavailable(
            f"浏览器或 WebDriver 启动失败：{exc}"
        ) from exc

    return driver, lambda: WebDriverWait(driver, timeout_seconds)


def _login(
    *,
    driver: Any,
    wait_factory: Any,
    base_url: str,
    username: str,
    password: str,
) -> None:
    by, expected = _selenium_helpers()
    driver.get(f"{base_url.rstrip('/')}/login")
    wait = wait_factory()
    wait.until(expected.presence_of_element_located((by.ID, "login-username")))
    _fill(driver, by.ID, "login-username", username)
    _fill(driver, by.ID, "login-password", password)
    driver.find_element(by.ID, "btn-login").click()
    wait_factory().until(expected.presence_of_element_located((by.ID, "ticket-order-id")))


def _submit_one_ticket(
    *,
    driver: Any,
    wait_factory: Any,
    base_url: str,
    ticket: dict[str, Any],
    screenshot_root: Path,
) -> dict[str, Any]:
    by, expected = _selenium_helpers()
    started = time.monotonic()
    trace: list[dict[str, str]] = []
    order_id = str(ticket.get("order_id", "unknown"))
    try:
        driver.get(f"{base_url.rstrip('/')}/new")
        wait_factory().until(expected.presence_of_element_located((by.ID, "ticket-order-id")))
        trace.append({"stage": "open_form", "status": "ok", "message": "打开 Mock 工单录入页"})

        _fill(driver, by.ID, "ticket-order-id", order_id)
        _fill(driver, by.ID, "ticket-exception-type", str(ticket.get("exception_type") or "unknown_exception"))
        _fill(driver, by.ID, "ticket-priority", str(ticket.get("priority") or "P3"))
        _fill(driver, by.ID, "ticket-title", str(ticket.get("ticket_title") or "Order exception"))
        _fill(driver, by.ID, "ticket-description", str(ticket.get("ticket_description") or ""))
        _fill(driver, by.ID, "ticket-agent-source", str(ticket.get("agent_source") or "rule"))
        trace.append({"stage": "fill_form", "status": "ok", "message": "完成工单字段录入"})

        driver.find_element(by.ID, "btn-submit-ticket").click()
        ticket_no_node = wait_factory().until(expected.presence_of_element_located((by.ID, "external-ticket-no")))
        external_ticket_no = ticket_no_node.text.strip()
        trace.append({"stage": "submit_form", "status": "ok", "message": "提交成功并抓取外部工单号"})

        screenshot_path = _save_screenshot(driver, screenshot_root, order_id)
        return {
            "source_ticket_no": ticket.get("ticket_no"),
            "external_ticket_no": external_ticket_no,
            "order_id": order_id,
            "status": "success",
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "screenshot_path": str(screenshot_path) if screenshot_path else None,
            "error": None,
            "trace": trace,
        }
    except Exception as exc:  # noqa: BLE001
        screenshot_path = _save_screenshot(driver, screenshot_root, f"{order_id}_failed")
        failed = _failure_result(ticket, exc)
        failed["elapsed_ms"] = int((time.monotonic() - started) * 1000)
        failed["screenshot_path"] = str(screenshot_path) if screenshot_path else None
        failed["trace"] = [*trace, {"stage": "rpa_error", "status": "failed", "message": str(exc)}]
        return failed


def _selenium_helpers() -> tuple[Any, Any]:
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC

    return By, EC


def _fill(driver: Any, by: str, selector: str, value: str) -> None:
    element = driver.find_element(by, selector)
    element.clear()
    element.send_keys(value)


def _save_screenshot(driver: Any, screenshot_root: Path, prefix: str) -> Path | None:
    try:
        safe_prefix = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in prefix)
        path = screenshot_root / f"{safe_prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        driver.save_screenshot(str(path))
        return path
    except Exception:
        return None


def _failure_result(ticket: dict[str, Any], exc: Exception) -> dict[str, Any]:
    reason = str(exc) or exc.__class__.__name__
    if isinstance(exc, SeleniumRpaUnavailable):
        reason = str(exc)
    return {
        "source_ticket_no": ticket.get("ticket_no"),
        "external_ticket_no": None,
        "order_id": ticket.get("order_id"),
        "status": "failed",
        "elapsed_ms": 0,
        "screenshot_path": None,
        "error": reason,
        "trace": [{"stage": "selenium_rpa", "status": "failed", "message": reason}],
    }
