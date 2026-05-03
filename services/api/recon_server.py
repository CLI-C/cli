from __future__ import annotations

import cgi
import json
import os
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from services.llm import deepseek_enabled
from services.recon.alert_log import AlertLog
from services.recon.ingest import parse_triplet
from services.recon.reconcile import reconcile
from services.recon.retry_queue import RetryQueue
from services.recon.ticketing import dispatch_tickets_with_env


LAST_REPORT = Path("data/processed/recon_latest.json")
LAST_TICKETS = Path("data/processed/recon_latest_tickets.json")
ALERT_LOG = AlertLog()


def _load_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _dispatch_single_ticket(row: dict[str, Any] | None = None, **_: Any) -> dict[str, Any]:
    if row is None:
        raise RuntimeError("report row not found")
    result = dispatch_tickets_with_env({"results": [row]})
    tickets = result.get("tickets", [])
    if not tickets:
        raise RuntimeError("ticket dispatch returned no ticket")
    return tickets[0]


def _apply_ticket_outcomes(
    report: dict[str, Any],
    tickets: list[dict[str, Any]],
    failed: list[dict[str, Any]],
) -> None:
    rows = {row.get("order_id"): row for row in report.get("results", [])}
    for ticket in tickets:
        row = rows.get(ticket.get("order_id"))
        if not row:
            continue
        row["ticket_no"] = ticket.get("ticket_no")
        row["ticket_status"] = ticket.get("status", "open")
        row["ticket_retry_count"] = ticket.get("retry_count", 0)

    for failure in failed:
        row = rows.get(failure.get("order_id"))
        if not row:
            continue
        row["ticket_failure_reason"] = failure.get("failure_reason")
        row["ticket_retry_count"] = failure.get("retry_count", 0)
        row["ticket_status"] = "failed"


def _longest_failure_streak(report: dict[str, Any], failed_order_ids: set[str]) -> int:
    longest = 0
    current = 0
    for row in report.get("results", []):
        if row.get("order_id") in failed_order_ids:
            current += 1
            longest = max(longest, current)
            continue
        current = 0
    return longest


def render_page(message: str = "", report: dict | None = None, ticket_result: dict | None = None) -> str:
    total_orders = 0
    auto_pass = 0
    exceptions = 0
    automation_rate_pct = 0.0
    rows = ""
    if report:
        d = report["decision_distribution"]
        total_orders = int(report["total_orders"])
        auto_pass = int(d.get("auto_pass", 0))
        exceptions = int(d.get("exception", 0))
        automation_rate_pct = float(report["automation_rate"]) * 100
        for row in report["results"][:200]:
            decision_class = "badge-pass" if row["decision"] == "auto_pass" else "badge-exception"
            rows += (
                "<tr>"
                f"<td>{row['order_id']}</td>"
                f"<td><span class='badge {decision_class}'>{row['decision']}</span></td>"
                f"<td>{row.get('exception_type') or '-'}</td>"
                f"<td>{row['risk_level']}</td>"
                f"<td>{row['reason']}</td>"
                "</tr>"
            )

    tickets_html = "<p>No ticket dispatch result yet.</p>"
    if ticket_result:
        ticket_rows = ""
        for t in ticket_result.get("tickets", [])[:200]:
            priority_class = "badge-pri-high" if t["priority"] == "P1" else ("badge-pri-mid" if t["priority"] == "P2" else "badge-pri-low")
            trace = t.get("agent_trace") or []
            trace_summary = " -> ".join(f"{x.get('stage')}:{x.get('status')}" for x in trace) if trace else "-"
            ticket_rows += (
                "<tr>"
                f"<td>{t['ticket_no']}</td>"
                f"<td>{t['order_id']}</td>"
                f"<td>{t['exception_type']}</td>"
                f"<td><span class='badge {priority_class}'>{t['priority']}</span></td>"
                f"<td>{t.get('agent_source', '-')}</td>"
                f"<td title='{t.get('fallback_reason') or ''}'>{trace_summary}</td>"
                f"<td>{t['status']}</td>"
                "</tr>"
            )
        tickets_html = (
            f"<p class='inline-meta'><b>Tickets dispatched:</b> {ticket_result.get('ticket_total', 0)} | "
            f"<b>Agent mode:</b> {ticket_result.get('agent_mode', 'unknown')}</p>"
            "<div class='table-wrap'><table><thead><tr><th>Ticket No.</th><th>Order ID</th><th>Exception</th><th>Priority</th><th>Agent Source</th><th>Trace</th><th>Status</th></tr></thead>"
            f"<tbody>{ticket_rows}</tbody></table></div>"
        )

    return f"""<!doctype html><html lang="en"><head>
<meta charset="UTF-8" /><meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>RPA + AI Reconciliation Assistant</title>
<style>
@import url('https://fonts.googleapis.com/css2?family=Sora:wght@400;600;700&family=JetBrains+Mono:wght@500&display=swap');
:root {{
  --bg-0: #f8fafc;
  --bg-1: #eef2ff;
  --ink-1: #0f172a;
  --ink-2: #334155;
  --card: #ffffffd9;
  --line: #d9e1f2;
  --brand: #0f766e;
  --brand-2: #0ea5e9;
  --danger: #be123c;
  --warn: #b45309;
  --ok: #166534;
}}
*{{box-sizing:border-box}}
body{{font-family:"Sora","Microsoft YaHei",sans-serif;margin:0;color:var(--ink-1);background:radial-gradient(circle at 10% 5%,#bae6fd 0%,transparent 35%),radial-gradient(circle at 85% 12%,#a7f3d0 0%,transparent 42%),linear-gradient(130deg,var(--bg-0),var(--bg-1));min-height:100vh;padding:28px}}
.shell{{max-width:1180px;margin:0 auto;display:grid;gap:14px}}
.hero{{background:linear-gradient(135deg,#0f172a 0%,#1e293b 55%,#0f766e 100%);color:#f8fafc;border-radius:20px;padding:22px 24px;box-shadow:0 14px 32px #0f172a3d;animation:floatIn .5s ease-out both}}
.hero h1{{margin:0 0 8px;font-size:24px;letter-spacing:.2px}}
.hero p{{margin:0;color:#dbeafe;font-size:14px}}
.metrics{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}}
.metric{{background:var(--card);backdrop-filter:blur(6px);border:1px solid var(--line);border-radius:16px;padding:12px 14px;box-shadow:0 6px 14px #94a3b81a;animation:floatIn .55s ease-out both}}
.metric .k{{font-size:11px;color:var(--ink-2);text-transform:uppercase;letter-spacing:.8px}}
.metric .v{{font-size:22px;font-weight:700;margin-top:4px}}
.panel{{background:var(--card);backdrop-filter:blur(6px);border:1px solid var(--line);border-radius:16px;padding:14px 16px;box-shadow:0 6px 16px #94a3b81f;animation:floatIn .6s ease-out both}}
.panel h3{{margin:0 0 12px;font-size:16px}}
.actions{{display:grid;grid-template-columns:1fr 1fr;gap:14px}}
.form-title{{margin:0 0 8px;font-size:13px;color:var(--ink-2)}}
.file-input{{width:100%;padding:9px;border:1px dashed #94a3b8;border-radius:10px;background:#ffffffcf}}
.btn{{height:38px;border:0;background:linear-gradient(90deg,var(--brand),var(--brand-2));color:#fff;border-radius:10px;padding:0 14px;cursor:pointer;font-family:"Sora",sans-serif;font-weight:600;transition:transform .2s ease,box-shadow .2s ease}}
.btn:hover{{transform:translateY(-1px);box-shadow:0 8px 16px #0ea5e93b}}
.msg{{color:var(--brand);font-weight:600;font-size:13px;margin:6px 0 0}}
.links{{display:flex;gap:12px;flex-wrap:wrap;margin-top:10px}}
a{{color:#0f4c81;text-decoration:none;font-weight:600;font-size:13px}}
.table-wrap{{overflow:auto;border-radius:12px;border:1px solid var(--line)}}
table{{width:100%;border-collapse:collapse;font-size:12px;background:#fff}}
th,td{{border-bottom:1px solid #e2e8f0;padding:9px 10px;text-align:left;white-space:nowrap}}
th{{background:#f1f5f9;color:#334155;position:sticky;top:0}}
.badge{{display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700}}
.badge-pass{{background:#dcfce7;color:var(--ok)}}
.badge-exception{{background:#ffe4e6;color:var(--danger)}}
.badge-pri-high{{background:#ffe4e6;color:var(--danger)}}
.badge-pri-mid{{background:#fef3c7;color:var(--warn)}}
.badge-pri-low{{background:#dcfce7;color:var(--ok)}}
.inline-meta{{margin:0 0 10px;color:var(--ink-2);font-size:13px}}
code{{font-family:"JetBrains Mono",monospace;background:#f1f5f9;padding:2px 5px;border-radius:6px;font-size:12px}}
@keyframes floatIn{{from{{opacity:0;transform:translateY(10px)}}to{{opacity:1;transform:translateY(0)}}}}
@media (max-width:920px){{
  body{{padding:14px}}
  .metrics{{grid-template-columns:1fr 1fr}}
  .actions{{grid-template-columns:1fr}}
  .hero h1{{font-size:20px}}
}}
</style></head><body>
<div class="shell">
<section class="hero">
  <h1>Ecommerce Reconciliation + AI Ticket Dispatch</h1>
  <p>Upload triple CSV files, run deterministic checks, and generate exception tickets with optional LLM function-calling.</p>
</section>

<section class="metrics">
  <div class="metric"><div class="k">Total Orders</div><div class="v">{total_orders}</div></div>
  <div class="metric"><div class="k">Auto Pass</div><div class="v">{auto_pass}</div></div>
  <div class="metric"><div class="k">Exceptions</div><div class="v">{exceptions}</div></div>
  <div class="metric"><div class="k">Automation Rate</div><div class="v">{automation_rate_pct:.1f}%</div></div>
</section>

<section class="panel">
  <div class="actions">
    <form method="post" enctype="multipart/form-data" action="/reconcile">
      <p class="form-title">Step 1: Upload <code>orders.csv</code>, <code>payments.csv</code>, <code>logistics.csv</code></p>
      <input class="file-input" type="file" name="files" multiple />
      <p style="margin:10px 0 0"><button class="btn" type="submit">Run Reconciliation</button></p>
    </form>
    <form method="post" action="/dispatch">
      <p class="form-title">Step 2: Generate exception tickets from the latest run</p>
      <p style="margin:24px 0 0"><button class="btn" type="submit">Dispatch Exception Tickets</button></p>
    </form>
  </div>
  <p class="msg">{message}</p>
  <div class="links">
    <a href="/last-report" target="_blank">Latest report JSON</a>
    <a href="/last-tickets" target="_blank">Latest tickets JSON</a>
    <a href="/runtime-config" target="_blank">Runtime config JSON</a>
  </div>
</section>

<section class="panel"><h3>Reconciliation Result</h3>
<div class="table-wrap"><table><thead><tr><th>Order ID</th><th>Decision</th><th>Exception Type</th><th>Risk</th><th>Reason</th></tr></thead>
<tbody>{rows}</tbody></table></div></section>
<section class="panel"><h3>Ticket Dispatch Result</h3>{tickets_html}</section>
</div></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/last-report":
            self._send_json_from_file(LAST_REPORT)
            return
        if parsed.path == "/last-tickets":
            self._send_json_from_file(LAST_TICKETS)
            return
        if parsed.path == "/alerts":
            params = parse_qs(parsed.query)
            try:
                limit = int(params.get("n", ["50"])[0])
            except ValueError:
                limit = 50
            self._send_json({"alerts": ALERT_LOG.get_recent_alerts(limit)})
            return
        if parsed.path == "/failed-orders":
            self._send_json({"failed_orders": RetryQueue().get_failed_orders()})
            return
        if parsed.path == "/runtime-config":
            self._send_json(
                {
                    "deepseek_enabled": deepseek_enabled(),
                    "deepseek_model": os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash"),
                    "deepseek_base_url": os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
                    "server_time": datetime.now().isoformat(timespec="seconds"),
                }
            )
            return
        if parsed.path != "/":
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")
            return
        self._send_html(render_page(report=_load_json(LAST_REPORT), ticket_result=_load_json(LAST_TICKETS)))

    def do_POST(self) -> None:  # noqa: N802
        if self.path == "/reconcile":
            self._handle_reconcile()
            return
        if self.path == "/dispatch":
            self._handle_dispatch()
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def _handle_reconcile(self) -> None:
        form = cgi.FieldStorage(
            fp=self.rfile,
            headers=self.headers,
            environ={"REQUEST_METHOD": "POST", "CONTENT_TYPE": self.headers["Content-Type"]},
        )
        entries = form["files"] if "files" in form else []
        if not isinstance(entries, list):
            entries = [entries]

        files: dict[str, bytes] = {}
        for entry in entries:
            if not getattr(entry, "filename", None):
                continue
            files[Path(entry.filename).name.lower()] = entry.file.read()

        ALERT_LOG.log("INFO", "reconcile_start", "Reconcile upload received.", {"file_count": len(files)})
        try:
            orders, pays, logs = parse_triplet(files)
            report = reconcile(orders, pays, logs)
        except Exception as exc:  # noqa: BLE001
            ALERT_LOG.log("ERROR", "reconcile_failed", "Reconcile run failed.", {"error": str(exc)})
            self._send_html(
                render_page(
                    message=f"Reconciliation failed: {exc}",
                    report=_load_json(LAST_REPORT),
                    ticket_result=_load_json(LAST_TICKETS),
                )
            )
            return

        out = Path(f"data/processed/recon_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(report, ensure_ascii=False, indent=2)
        out.write_text(payload, encoding="utf-8")
        LAST_REPORT.write_text(payload, encoding="utf-8")
        ALERT_LOG.log(
            "INFO",
            "reconcile_completed",
            "Reconcile run completed.",
            {
                "total_orders": report.get("total_orders", 0),
                "exception_total": report.get("decision_distribution", {}).get("exception", 0),
                "output": str(out),
            },
        )
        self._send_html(render_page(message=f"Reconciliation completed. Report saved: {out}", report=report, ticket_result=None))

    def _handle_dispatch(self) -> None:
        report = _load_json(LAST_REPORT)
        if not report:
            ALERT_LOG.log("WARN", "dispatch_blocked", "Dispatch requested before reconcile report exists.", {})
            self._send_html(render_page(message="Please run reconciliation first, then dispatch tickets."))
            return
        exception_rows = [row for row in report.get("results", []) if row.get("decision") == "exception"]
        ALERT_LOG.log(
            "INFO",
            "dispatch_start",
            "Ticket dispatch started.",
            {"exception_total": len(exception_rows)},
        )

        retry_queue = RetryQueue()
        for row in exception_rows:
            retry_queue.enqueue(row["order_id"], _dispatch_single_ticket)

        queue_result = retry_queue.process_all(report)
        tickets = queue_result["tickets"]
        failed = queue_result["failed"]
        _apply_ticket_outcomes(report, tickets, failed)

        ticket_result = {
            "ticket_total": queue_result["success_total"],
            "skipped": report.get("decision_distribution", {}).get("auto_pass", 0),
            "failed_total": queue_result["failed_total"],
            "retry_total": queue_result["retry_total"],
            "duration_ms": queue_result["duration_ms"],
            "agent_mode": "llm_function_calling" if deepseek_enabled() else "rule_based",
            "tickets": tickets,
            "failed": failed,
        }

        failed_order_ids = {item["order_id"] for item in failed}
        stats = {
            "processed_total": queue_result["processed_total"],
            "failed_total": queue_result["failed_total"],
            "consecutive_ticket_failures": _longest_failure_streak(report, failed_order_ids),
            "max_processing_ms": queue_result.get("max_processing_ms", 0),
            "duration_ms": queue_result["duration_ms"],
        }
        ALERT_LOG.log(
            "WARN" if failed else "INFO",
            "dispatch_completed",
            "Ticket dispatch completed.",
            {**stats, "ticket_total": ticket_result["ticket_total"]},
        )
        for failure in failed:
            ALERT_LOG.log("ERROR", "ticket_dispatch_failed", "Ticket dispatch failed after retries.", failure)
        ALERT_LOG.check_thresholds(stats)

        out = Path(f"data/processed/recon_tickets_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(ticket_result, ensure_ascii=False, indent=2), encoding="utf-8")
        LAST_TICKETS.write_text(json.dumps(ticket_result, ensure_ascii=False, indent=2), encoding="utf-8")
        LAST_REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        self._send_html(
            render_page(
                message=f"Ticket dispatch completed. Generated {ticket_result['ticket_total']} tickets.",
                report=report,
                ticket_result=ticket_result,
            )
        )

    def _send_json(self, data: dict[str, Any]) -> None:
        payload = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(HTTPStatus.OK.value)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _send_json_from_file(self, path: Path) -> None:
        if not path.exists():
            self.send_error(HTTPStatus.NOT_FOUND, "No data")
            return
        payload = path.read_bytes()
        self.send_response(HTTPStatus.OK.value)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _send_html(self, page: str) -> None:
        payload = page.encode("utf-8")
        self.send_response(HTTPStatus.OK.value)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, fmt: str, *args) -> None:  # noqa: ANN001
        return


def run_server(host: str = "127.0.0.1", port: int = 8030) -> None:
    with ThreadingHTTPServer((host, port), Handler) as server:
        print(f"Recon server started at http://{host}:{port}")
        server.serve_forever()


if __name__ == "__main__":
    run_server()
