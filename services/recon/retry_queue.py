from __future__ import annotations

import inspect
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


DEFAULT_FAILED_QUEUE = Path("data/exception/rpa_failed_queue.json")


@dataclass
class _RetryJob:
    order_id: str
    ticket_fn: Callable[..., Any]


class RetryQueue:
    def __init__(
        self,
        max_retries: int = 3,
        timeout_ms: int = 30000,
        failed_queue_path: Path | str = DEFAULT_FAILED_QUEUE,
        sleep_fn: Callable[[float], None] | None = None,
    ) -> None:
        self.max_retries = max_retries
        self.timeout_ms = timeout_ms
        self.failed_queue_path = Path(failed_queue_path)
        self.backoff_seconds = [1, 2, 4]
        self._sleep = sleep_fn or time.sleep
        self._jobs: list[_RetryJob] = []

    def enqueue(self, order_id: str, ticket_fn: Callable[..., Any]) -> None:
        self._jobs.append(_RetryJob(order_id=order_id, ticket_fn=ticket_fn))

    def process_all(self, report: dict[str, Any]) -> dict[str, Any]:
        started = time.monotonic()
        tickets: list[Any] = []
        failed: list[dict[str, Any]] = []
        retry_total = 0
        max_processing_ms = 0
        jobs = list(self._jobs)
        self._jobs.clear()

        for job in jobs:
            row = self._find_report_row(report, job.order_id)
            result, failure = self._process_job(job, row, report)
            if failure:
                failed.append(failure)
                retry_total += failure["retry_count"]
                max_processing_ms = max(max_processing_ms, int(failure.get("processing_ms", 0)))
                continue
            if isinstance(result, dict):
                retry_total += int(result.get("retry_count", 0))
                max_processing_ms = max(max_processing_ms, int(result.get("processing_ms", 0)))
            tickets.append(result)

        if failed:
            self._append_failed_orders(failed)

        elapsed_ms = int((time.monotonic() - started) * 1000)
        return {
            "processed_total": len(jobs),
            "success_total": len(tickets),
            "failed_total": len(failed),
            "retry_total": retry_total,
            "duration_ms": elapsed_ms,
            "max_processing_ms": max_processing_ms,
            "tickets": tickets,
            "failed": failed,
        }

    def get_failed_orders(self) -> list[dict[str, Any]]:
        if not self.failed_queue_path.exists():
            return []
        try:
            data = json.loads(self.failed_queue_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []
        return data if isinstance(data, list) else []

    def _process_job(
        self,
        job: _RetryJob,
        row: dict[str, Any] | None,
        report: dict[str, Any],
    ) -> tuple[Any | None, dict[str, Any] | None]:
        failure_reason = ""
        last_attempt = ""
        last_elapsed_ms = 0
        attempts_allowed = self.max_retries + 1

        for attempt_no in range(1, attempts_allowed + 1):
            retry_count = attempt_no - 1
            last_attempt = datetime.now().isoformat(timespec="seconds")
            call_started = time.monotonic()
            try:
                result = self._call_ticket_fn(job.ticket_fn, job.order_id, row, report)
                elapsed_ms = max(int((time.monotonic() - call_started) * 1000), self._reported_elapsed_ms(result))
                last_elapsed_ms = elapsed_ms
                if elapsed_ms > self.timeout_ms:
                    raise TimeoutError(f"ticket dispatch timed out after {elapsed_ms}ms")
                if isinstance(result, dict):
                    result.setdefault("retry_count", retry_count)
                    result.setdefault("last_attempt", last_attempt)
                    result.setdefault("processing_ms", elapsed_ms)
                return result, None
            except Exception as exc:  # noqa: BLE001
                last_elapsed_ms = max(last_elapsed_ms, int((time.monotonic() - call_started) * 1000))
                failure_reason = str(exc) or exc.__class__.__name__
                if retry_count >= self.max_retries:
                    break
                self._sleep(self.backoff_seconds[min(retry_count, len(self.backoff_seconds) - 1)])

        failure = {
            "order_id": job.order_id,
            "failure_reason": failure_reason,
            "retry_count": self.max_retries,
            "attempt_count": attempts_allowed,
            "last_attempt": last_attempt,
            "processing_ms": last_elapsed_ms,
            "next_action": self._next_action(row),
        }
        return None, failure

    def _call_ticket_fn(
        self,
        ticket_fn: Callable[..., Any],
        order_id: str,
        row: dict[str, Any] | None,
        report: dict[str, Any],
    ) -> Any:
        try:
            sig = inspect.signature(ticket_fn)
        except (TypeError, ValueError):
            return ticket_fn(order_id)

        params = sig.parameters
        if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
            return ticket_fn(order_id=order_id, row=row, report=report)

        kwargs: dict[str, Any] = {}
        if "order_id" in params:
            kwargs["order_id"] = order_id
        if "row" in params:
            kwargs["row"] = row
        if "report" in params:
            kwargs["report"] = report
        if kwargs:
            return ticket_fn(**kwargs)

        positional = [
            p
            for p in params.values()
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        if not positional:
            return ticket_fn()
        if len(positional) == 1:
            return ticket_fn(order_id)
        if len(positional) == 2:
            return ticket_fn(order_id, row)
        return ticket_fn(order_id, row, report)

    def _reported_elapsed_ms(self, result: Any) -> int:
        if isinstance(result, dict) and "elapsed_ms" in result:
            try:
                return int(result["elapsed_ms"])
            except (TypeError, ValueError):
                return self.timeout_ms + 1
        return 0

    def _append_failed_orders(self, failed: list[dict[str, Any]]) -> None:
        self.failed_queue_path.parent.mkdir(parents=True, exist_ok=True)
        existing = self.get_failed_orders()
        by_order = {item.get("order_id"): item for item in existing if item.get("order_id")}
        for item in failed:
            by_order[item["order_id"]] = item
        self.failed_queue_path.write_text(
            json.dumps(list(by_order.values()), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _find_report_row(self, report: dict[str, Any], order_id: str) -> dict[str, Any] | None:
        for row in report.get("results", []):
            if row.get("order_id") == order_id:
                return row
        return None

    def _next_action(self, row: dict[str, Any] | None) -> str:
        if row and row.get("next_action"):
            return str(row["next_action"])
        return "manual_review"
