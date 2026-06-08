from __future__ import annotations

import unittest
from pathlib import Path

from services.recon.ingest import parse_logistics, parse_orders, parse_payments, parse_triplet
from services.recon.reconcile import reconcile


class ReconStageATests(unittest.TestCase):
    def test_parse_triplet(self) -> None:
        base = Path("data/recon_samples")
        files = {
            "orders.csv": (base / "orders.csv").read_bytes(),
            "payments.csv": (base / "payments.csv").read_bytes(),
            "logistics.csv": (base / "logistics.csv").read_bytes(),
        }
        orders, pays, logs, warnings = parse_triplet(files)
        self.assertEqual(len(orders), 4)
        self.assertEqual(len(pays), 4)
        self.assertEqual(len(logs), 3)

    def test_reconcile_distribution(self) -> None:
        base = Path("data/recon_samples")
        orders, _ = parse_orders((base / "orders.csv").read_bytes())
        pays, _ = parse_payments((base / "payments.csv").read_bytes())
        logs, _ = parse_logistics((base / "logistics.csv").read_bytes())
        report = reconcile(orders, pays, logs)
        self.assertEqual(report["total_orders"], 4)
        self.assertIn("decision_distribution", report)
        self.assertGreaterEqual(report["decision_distribution"]["exception"], 1)

    def test_missing_file_should_fail(self) -> None:
        base = Path("data/recon_samples")
        with self.assertRaises(ValueError):
            parse_triplet(
                {
                    "orders.csv": (base / "orders.csv").read_bytes(),
                    "payments.csv": (base / "payments.csv").read_bytes(),
                }
            )


if __name__ == "__main__":
    unittest.main()

