from __future__ import annotations

from dataclasses import asdict
from typing import Any

from .models import LogisticsRecord, OrderRecord, PaymentRecord, ReconException, ReconRow


def _pick_payment(records: list[PaymentRecord]) -> PaymentRecord | None:
    if not records:
        return None
    priority = {"success": 3, "partial_refunded": 2, "refunded": 1, "failed": 0}
    return sorted(records, key=lambda r: priority.get(r.pay_status, -1), reverse=True)[0]


def _pick_logistics(records: list[LogisticsRecord]) -> LogisticsRecord | None:
    if not records:
        return None
    priority = {"signed": 4, "in_transit": 3, "to_ship": 2, "timeout": 1, "returned": 0, "lost": 0}
    return sorted(records, key=lambda r: priority.get(r.logistics_status, -1), reverse=True)[0]


def _evaluate(order: OrderRecord, pay: PaymentRecord | None, lg: LogisticsRecord | None) -> ReconException | None:
    if pay is None and order.order_status in {"paid", "shipped", "signed"}:
        return ReconException(order.order_id, "missing_payment_record", "high", "Order state requires payment but payment record is missing.", "route_for_manual_review")
    if lg is None and order.order_status in {"shipped", "signed"}:
        return ReconException(order.order_id, "missing_logistics_record", "medium", "Order state requires logistics but logistics record is missing.", "route_for_manual_review")
    if pay is not None and abs(order.order_amount - pay.pay_amount) > 0.01:
        return ReconException(order.order_id, "amount_mismatch", "high", "Order amount differs from payment amount.", "create_ticket")
    if pay is not None and pay.refund_amount > pay.pay_amount + 0.01:
        return ReconException(order.order_id, "over_refund", "high", "Refund amount exceeds paid amount.", "create_ticket")
    if pay is not None and pay.pay_status == "success" and order.order_status == "closed":
        return ReconException(order.order_id, "paid_but_closed", "high", "Payment succeeded but order is closed.", "create_ticket")
    if lg is not None and lg.logistics_status == "signed" and (pay is None or pay.pay_status != "success"):
        return ReconException(order.order_id, "signed_without_pay", "high", "Order signed without successful payment.", "create_ticket")
    if lg is not None and lg.logistics_status == "timeout":
        return ReconException(order.order_id, "timeout_not_signed", "medium", "Shipment timed out without sign-off.", "route_for_manual_review")
    return None


def reconcile(
    orders: list[OrderRecord],
    payments: list[PaymentRecord],
    logistics: list[LogisticsRecord],
) -> dict[str, Any]:
    pay_map: dict[str, list[PaymentRecord]] = {}
    lg_map: dict[str, list[LogisticsRecord]] = {}
    for row in payments:
        pay_map.setdefault(row.order_id, []).append(row)
    for row in logistics:
        lg_map.setdefault(row.order_id, []).append(row)

    results: list[ReconRow] = []
    decision_dist = {"auto_pass": 0, "exception": 0}
    exception_dist: dict[str, int] = {}

    for order in orders:
        pay = _pick_payment(pay_map.get(order.order_id, []))
        lg = _pick_logistics(lg_map.get(order.order_id, []))
        exception = _evaluate(order, pay, lg)
        if exception is None:
            decision = "auto_pass"
            decision_dist["auto_pass"] += 1
            results.append(
                ReconRow(
                    order_id=order.order_id,
                    order_status=order.order_status,
                    order_amount=order.order_amount,
                    pay_status=pay.pay_status if pay else "",
                    pay_amount=pay.pay_amount if pay else 0.0,
                    refund_amount=pay.refund_amount if pay else 0.0,
                    logistics_status=lg.logistics_status if lg else "",
                    channel=order.channel,
                    decision=decision,
                    exception_type=None,
                    risk_level="low",
                    reason="Reconciliation checks passed.",
                    next_action="none",
                )
            )
            continue

        decision_dist["exception"] += 1
        exception_dist[exception.exception_type] = exception_dist.get(exception.exception_type, 0) + 1
        results.append(
            ReconRow(
                order_id=order.order_id,
                order_status=order.order_status,
                order_amount=order.order_amount,
                pay_status=pay.pay_status if pay else "",
                pay_amount=pay.pay_amount if pay else 0.0,
                refund_amount=pay.refund_amount if pay else 0.0,
                logistics_status=lg.logistics_status if lg else "",
                channel=order.channel,
                decision="exception",
                exception_type=exception.exception_type,
                risk_level=exception.risk_level,
                reason=exception.reason,
                next_action=exception.next_action,
            )
        )

    total = len(results)
    return {
        "total_orders": total,
        "decision_distribution": decision_dist,
        "exception_distribution": exception_dist,
        "automation_rate": round(decision_dist["auto_pass"] / total, 4) if total else 0.0,
        "results": [asdict(x) for x in results],
    }

