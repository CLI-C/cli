"""RPA task definitions: declarative task descriptions for browser automation.

Instead of hardcoding Selenium selectors, tasks are defined as structured data:
- Target URL
- Steps (action + target + value)
- Verification conditions
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class RpaTask:
    """A declarative RPA task definition."""
    name: str
    description: str
    url: str
    steps: list[dict[str, str]]
    verify: list[dict[str, str]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


def build_ticket_submission_task(
    tickets: list[dict[str, Any]],
    base_url: str,
    username: str | None = None,
    password: str | None = None,
) -> RpaTask:
    """Build an RpaTask for submitting tickets to the mock ticket system."""
    from services.core.config import rpa as rpa_cfg
    if username is None:
        username = rpa_cfg.mock_ticket_username
    if password is None:
        password = rpa_cfg.mock_ticket_password
    steps = [
        {"action": "fill", "target": "#login-username", "value": username},
        {"action": "fill", "target": "#login-password", "value": password},
        {"action": "click", "target": "#btn-login"},
        {"action": "wait", "target": "#ticket-order-id"},
    ]

    for ticket in tickets:
        order_id = ticket.get("order_id", "unknown")
        steps.extend([
            {"action": "navigate", "target": f"{base_url}/new"},
            {"action": "fill", "target": "#ticket-order-id", "value": order_id},
            {"action": "fill", "target": "#ticket-exception-type", "value": ticket.get("exception_type", "")},
            {"action": "fill", "target": "#ticket-priority", "value": ticket.get("priority", "P3")},
            {"action": "fill", "target": "#ticket-title", "value": ticket.get("ticket_title", "")},
            {"action": "fill", "target": "#ticket-description", "value": ticket.get("ticket_description", "")},
            {"action": "fill", "target": "#ticket-agent-source", "value": ticket.get("agent_source", "agent")},
            {"action": "click", "target": "#btn-submit-ticket"},
            {"action": "screenshot", "target": "", "description": f"ticket_{order_id}"},
        ])

    return RpaTask(
        name=f"submit_{len(tickets)}_tickets",
        description=f"Submit {len(tickets)} exception tickets to the ticket system",
        url=f"{base_url}/login",
        steps=steps,
        verify=[
            {"action": "wait", "target": "#external-ticket-no"},
        ],
        metadata={"ticket_count": len(tickets)},
    )
