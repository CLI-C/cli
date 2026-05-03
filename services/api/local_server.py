from __future__ import annotations

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from services.agent import RuleBasedAdvisor
from services.rules import InvoiceInput, PurchaseOrder, RuleEngine, SupplierMaster
from services.runtime import RunStore


engine = RuleEngine()
advisor = RuleBasedAdvisor()
store = RunStore()


def evaluate_payload(payload: dict[str, Any]) -> dict[str, Any]:
    _, result = _evaluate_core(payload)
    return result.__dict__


def evaluate_with_agent_payload(payload: dict[str, Any]) -> dict[str, Any]:
    invoice, result = _evaluate_core(payload)
    advice = advisor.enrich_decision(invoice=invoice, result=result)
    include_checklist = payload.get("agent_options", {}).get("include_checklist", True)
    response = result.__dict__.copy()
    response.update(
        {
            "agent_summary": advice.agent_summary,
            "supplier_email_subject": advice.supplier_email_subject,
            "supplier_email_body": advice.supplier_email_body,
            "review_checklist": advice.review_checklist if include_checklist else [],
        }
    )
    return response


def _evaluate_core(payload: dict[str, Any]):
    invoice = InvoiceInput(**payload["invoice"])
    suppliers = [SupplierMaster(**row) for row in payload["suppliers"]]
    purchase_orders = [PurchaseOrder(**row) for row in payload["purchase_orders"]]
    historical = set(tuple(row) for row in payload.get("historical_invoice_keys", []))

    result = engine.evaluate(
        invoice=invoice,
        suppliers_by_id={row.supplier_id: row for row in suppliers},
        suppliers_by_tax_id={row.supplier_tax_id: row for row in suppliers},
        po_index={row.po_no: row for row in purchase_orders},
        historical_keys=historical,
    )
    return invoice, result


class Handler(BaseHTTPRequestHandler):
    server_version = "RPAAgentLocalHTTP/0.1"

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._send_json(
                HTTPStatus.OK,
                {
                    "service": "RPA Agent Local API",
                    "status": "running",
                    "endpoints": [
                        "GET /health",
                        "GET /metrics",
                        "GET /exceptions?status=open&limit=100",
                        "POST /evaluate",
                        "POST /evaluate_with_agent",
                    ],
                },
            )
            return
        if parsed.path == "/health":
            self._send_json(HTTPStatus.OK, {"status": "ok"})
            return
        if parsed.path == "/metrics":
            self._send_json(HTTPStatus.OK, store.get_global_metrics())
            return
        if parsed.path == "/exceptions":
            params = parse_qs(parsed.query)
            status = params.get("status", ["open"])[0]
            limit = int(params.get("limit", ["100"])[0])
            self._send_json(
                HTTPStatus.OK,
                {"status": status, "items": store.list_exceptions(status=status, limit=limit)},
            )
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path not in {"/evaluate", "/evaluate_with_agent"}:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            body_bytes = self.rfile.read(length)
            payload = json.loads(body_bytes.decode("utf-8"))
            response = (
                self._evaluate_payload(payload)
                if self.path == "/evaluate"
                else self._evaluate_with_agent_payload(payload)
            )
            self._send_json(HTTPStatus.OK, response)
        except KeyError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Missing key: {exc}"})
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid payload: {exc}"})
        except Exception as exc:  # noqa: BLE001
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

    def _evaluate_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        return evaluate_payload(payload)

    def _evaluate_with_agent_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        return evaluate_with_agent_payload(payload)

    def _send_json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
        self.send_response(status.value)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: Any) -> None:
        # Keep console clean in local testing.
        return


def run_server(host: str = "127.0.0.1", port: int = 8010) -> None:
    with ThreadingHTTPServer((host, port), Handler) as server:
        print(f"Local API server started at http://{host}:{port}")
        server.serve_forever()


if __name__ == "__main__":
    run_server()
