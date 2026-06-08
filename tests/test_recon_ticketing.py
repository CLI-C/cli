from __future__ import annotations

import unittest
from pathlib import Path

from services.recon.ingest import parse_logistics, parse_orders, parse_payments
from services.recon.reconcile import reconcile
from services.recon.ticketing import dispatch_tickets


class ReconTicketingTests(unittest.TestCase):
    def test_dispatch_tickets_for_exceptions(self) -> None:
        base = Path("data/recon_samples")
        orders, _ = parse_orders((base / "orders.csv").read_bytes())
        pays, _ = parse_payments((base / "payments.csv").read_bytes())
        logs, _ = parse_logistics((base / "logistics.csv").read_bytes())
        report = reconcile(orders, pays, logs)
        result = dispatch_tickets(report)
        self.assertGreaterEqual(result["ticket_total"], 1)
        self.assertEqual(result["ticket_total"], len(result["tickets"]))
        self.assertIn("ticket_no", result["tickets"][0])
        enriched = [x for x in report["results"] if x.get("decision") == "exception" and x.get("agent_advice")]
        self.assertGreaterEqual(len(enriched), 1)


if __name__ == "__main__":
    unittest.main()
