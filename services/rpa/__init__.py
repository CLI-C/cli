"""RPA execution adapters for browser-based business system automation."""

from .ai_browser import AIBrowserAgent, BrowserManager, BrowserResult, BrowserStep, submit_tickets_ai
from .task import RpaTask, build_ticket_submission_task
from .ticket_submitter import submit_tickets_to_mock_system

__all__ = [
    "AIBrowserAgent", "BrowserManager", "BrowserResult", "BrowserStep", "submit_tickets_ai",
    "RpaTask", "build_ticket_submission_task",
    "submit_tickets_to_mock_system",
]

