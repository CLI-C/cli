from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class OrderRecord:
    order_id: str
    order_status: str
    order_amount: float
    currency: str
    order_time: str
    store_id: str
    channel: str


@dataclass(frozen=True)
class PaymentRecord:
    payment_id: str
    order_id: str
    pay_status: str
    pay_amount: float
    pay_channel: str
    pay_time: str
    refund_amount: float = 0.0


@dataclass(frozen=True)
class LogisticsRecord:
    shipment_id: str
    order_id: str
    logistics_status: str
    ship_time: str
    sign_time: str = ""


@dataclass(frozen=True)
class ReconException:
    order_id: str
    exception_type: str
    risk_level: str
    reason: str
    next_action: str


@dataclass(frozen=True)
class ReconRow:
    order_id: str
    order_status: str
    order_amount: float
    pay_status: str
    pay_amount: float
    refund_amount: float
    logistics_status: str
    channel: str
    decision: str
    exception_type: Optional[str]
    risk_level: str
    reason: str
    next_action: str

