"""Tests for YAML-based reconciliation rules configuration."""
from __future__ import annotations

import tempfile
from dataclasses import asdict
from pathlib import Path

import pytest
import yaml

from services.recon.rules_config import RuleConfig, load_rules
from services.recon.models import LogisticsRecord, OrderRecord, PaymentRecord
from services.recon.reconcile import reconcile


# ── RuleConfig dataclass ────────────────────────────────────────────

class TestRuleConfig:
    def test_defaults(self):
        r = RuleConfig(id="test_rule")
        assert r.enabled is True
        assert r.risk_level == "high"
        assert r.next_action == "create_ticket"
        assert r.tolerance == 0.01
        assert r.trigger_status == ()
        assert r.description == ""

    def test_frozen(self):
        r = RuleConfig(id="x")
        with pytest.raises(AttributeError):
            r.id = "y"  # type: ignore


# ── load_rules ──────────────────────────────────────────────────────

class TestLoadRules:
    def test_missing_file_returns_empty(self, tmp_path: Path):
        result = load_rules(tmp_path / "nonexistent.yaml")
        assert result == []

    def test_loads_valid_yaml(self, tmp_path: Path):
        rules_yaml = {
            "rules": [
                {
                    "id": "amount_mismatch",
                    "enabled": True,
                    "risk_level": "high",
                    "next_action": "create_ticket",
                    "tolerance": 0.05,
                    "description": "金额不一致",
                },
            ]
        }
        p = tmp_path / "rules.yaml"
        p.write_text(yaml.dump(rules_yaml, allow_unicode=True), encoding="utf-8")

        rules = load_rules(p)
        assert len(rules) == 1
        assert rules[0].id == "amount_mismatch"
        assert rules[0].tolerance == 0.05
        assert rules[0].description == "金额不一致"

    def test_disabled_rule_loaded(self, tmp_path: Path):
        rules_yaml = {
            "rules": [
                {"id": "test_rule", "enabled": False},
            ]
        }
        p = tmp_path / "rules.yaml"
        p.write_text(yaml.dump(rules_yaml), encoding="utf-8")

        rules = load_rules(p)
        assert len(rules) == 1
        assert rules[0].enabled is False

    def test_trigger_status_tuple(self, tmp_path: Path):
        rules_yaml = {
            "rules": [
                {"id": "missing_payment_record", "trigger_status": ["paid", "shipped"]},
            ]
        }
        p = tmp_path / "rules.yaml"
        p.write_text(yaml.dump(rules_yaml), encoding="utf-8")

        rules = load_rules(p)
        assert rules[0].trigger_status == ("paid", "shipped")

    def test_default_rules_file_exists(self):
        """The shipped data/recon_rules.yaml should be loadable."""
        rules = load_rules()  # uses default path
        assert len(rules) == 7
        ids = {r.id for r in rules}
        assert "amount_mismatch" in ids
        assert "over_refund" in ids


# ── Config-driven reconcile ────────────────────────────────────────

def _make_order(order_id="O1", status="paid", amount=100.0):
    return OrderRecord(order_id=order_id, order_status=status, order_amount=amount,
                       currency="CNY", order_time="", store_id="", channel="wechat")


def _make_payment(order_id="O1", status="success", amount=100.0, refund=0.0):
    return PaymentRecord(payment_id="P1", order_id=order_id, pay_status=status,
                         pay_amount=amount, pay_channel="wechat", pay_time="", refund_amount=refund)


def _make_logistics(order_id="O1", status="signed"):
    return LogisticsRecord(shipment_id="S1", order_id=order_id, logistics_status=status,
                           ship_time="", sign_time="2026-01-01")


class TestConfigDrivenReconcile:
    def test_no_rules_uses_hardcoded(self):
        """Without rules parameter, hardcoded _evaluate is used."""
        orders = [_make_order(status="paid")]
        report = reconcile(orders, [], [])
        assert report["total_orders"] == 1
        assert report["decision_distribution"]["exception"] == 1

    def test_custom_rules_disable_rule(self, tmp_path: Path):
        """Disabling missing_payment_record should make the order pass."""
        rules_yaml = {
            "rules": [
                {"id": "missing_payment_record", "enabled": False},
                {"id": "amount_mismatch", "enabled": True, "tolerance": 0.01},
            ]
        }
        p = tmp_path / "rules.yaml"
        p.write_text(yaml.dump(rules_yaml), encoding="utf-8")
        rules = load_rules(p)

        orders = [_make_order(status="paid")]
        report = reconcile(orders, [], [], rules=rules)
        # missing_payment_record is disabled, so this order should auto_pass
        assert report["decision_distribution"]["auto_pass"] == 1
        assert report["decision_distribution"]["exception"] == 0

    def test_custom_tolerance(self, tmp_path: Path):
        """Larger tolerance should let small mismatches pass."""
        rules_yaml = {
            "rules": [
                {"id": "amount_mismatch", "enabled": True, "tolerance": 10.0},
            ]
        }
        p = tmp_path / "rules.yaml"
        p.write_text(yaml.dump(rules_yaml), encoding="utf-8")
        rules = load_rules(p)

        orders = [_make_order(amount=100.0)]
        payments = [_make_payment(amount=105.0)]  # diff = 5.0 < 10.0
        report = reconcile(orders, payments, [], rules=rules)
        assert report["decision_distribution"]["auto_pass"] == 1

    def test_custom_risk_level(self, tmp_path: Path):
        """Custom risk_level should appear in results."""
        rules_yaml = {
            "rules": [
                {"id": "amount_mismatch", "enabled": True, "risk_level": "critical",
                 "next_action": "create_ticket", "tolerance": 0.01},
            ]
        }
        p = tmp_path / "rules.yaml"
        p.write_text(yaml.dump(rules_yaml), encoding="utf-8")
        rules = load_rules(p)

        orders = [_make_order(amount=100.0)]
        payments = [_make_payment(amount=200.0)]
        report = reconcile(orders, payments, [], rules=rules)
        result = report["results"][0]
        assert result["risk_level"] == "critical"
        assert result["exception_type"] == "amount_mismatch"
