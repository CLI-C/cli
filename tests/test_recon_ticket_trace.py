from __future__ import annotations

import unittest
from pathlib import Path

from services.recon.ingest import parse_logistics, parse_orders, parse_payments
from services.recon.reconcile import reconcile
from services.recon.ticketing import dispatch_tickets


class ReconTicketTraceTests(unittest.TestCase):
    def test_ticket_includes_agent_trace(self) -> None:
        base = Path("data/recon_samples")
        orders, _ = parse_orders((base / "orders.csv").read_bytes())
        pays, _ = parse_payments((base / "payments.csv").read_bytes())
        logs, _ = parse_logistics((base / "logistics.csv").read_bytes())
        report = reconcile(orders, pays, logs)
        result = dispatch_tickets(report, use_llm=False)
        self.assertGreaterEqual(result["ticket_total"], 1)
        first = result["tickets"][0]
        self.assertIn("agent_trace", first)
        self.assertIsInstance(first["agent_trace"], list)
        self.assertGreaterEqual(len(first["agent_trace"]), 1)
        self.assertEqual(first["agent_trace"][0]["stage"], "agent")


if __name__ == "__main__":
    unittest.main()
