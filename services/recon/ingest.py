from __future__ import annotations

import csv
from io import StringIO
from typing import Any

from .models import LogisticsRecord, OrderRecord, PaymentRecord


ORDER_REQUIRED = {
    "order_id",
    "order_status",
    "order_amount",
    "currency",
    "order_time",
    "store_id",
    "channel",
}
PAYMENT_REQUIRED = {
    "payment_id",
    "order_id",
    "pay_status",
    "pay_amount",
    "pay_channel",
    "pay_time",
}
LOGISTICS_REQUIRED = {
    "shipment_id",
    "order_id",
    "logistics_status",
    "ship_time",
}


def _read_rows(content: bytes) -> list[dict[str, str]]:
    text = content.decode("utf-8", errors="ignore")
    reader = csv.DictReader(StringIO(text))
    return list(reader)


def _validate_header(rows: list[dict[str, str]], required: set[str], name: str) -> None:
    if not rows:
        raise ValueError(f"{name} is empty")
    actual = set(rows[0].keys())
    missing = sorted(required - actual)
    if missing:
        raise ValueError(f"{name} missing required columns: {', '.join(missing)}")


def parse_orders(content: bytes) -> list[OrderRecord]:
    rows = _read_rows(content)
    _validate_header(rows, ORDER_REQUIRED, "orders.csv")
    records: list[OrderRecord] = []
    for row in rows:
        records.append(
            OrderRecord(
                order_id=row["order_id"].strip(),
                order_status=row["order_status"].strip(),
                order_amount=float(row["order_amount"] or 0),
                currency=row["currency"].strip() or "CNY",
                order_time=row["order_time"].strip(),
                store_id=row["store_id"].strip(),
                channel=row["channel"].strip(),
            )
        )
    return records


def parse_payments(content: bytes) -> list[PaymentRecord]:
    rows = _read_rows(content)
    _validate_header(rows, PAYMENT_REQUIRED, "payments.csv")
    records: list[PaymentRecord] = []
    for row in rows:
        records.append(
            PaymentRecord(
                payment_id=row["payment_id"].strip(),
                order_id=row["order_id"].strip(),
                pay_status=row["pay_status"].strip(),
                pay_amount=float(row["pay_amount"] or 0),
                pay_channel=row["pay_channel"].strip(),
                pay_time=row["pay_time"].strip(),
                refund_amount=float(row.get("refund_amount", "0") or 0),
            )
        )
    return records


def parse_logistics(content: bytes) -> list[LogisticsRecord]:
    rows = _read_rows(content)
    _validate_header(rows, LOGISTICS_REQUIRED, "logistics.csv")
    records: list[LogisticsRecord] = []
    for row in rows:
        records.append(
            LogisticsRecord(
                shipment_id=row["shipment_id"].strip(),
                order_id=row["order_id"].strip(),
                logistics_status=row["logistics_status"].strip(),
                ship_time=row["ship_time"].strip(),
                sign_time=(row.get("sign_time", "") or "").strip(),
            )
        )
    return records


def parse_triplet(files: dict[str, bytes]) -> tuple[list[OrderRecord], list[PaymentRecord], list[LogisticsRecord]]:
    expected = {"orders.csv", "payments.csv", "logistics.csv"}
    got = set(files.keys())
    missing = sorted(expected - got)
    if missing:
        raise ValueError(f"Missing required files: {', '.join(missing)}")

    orders = parse_orders(files["orders.csv"])
    payments = parse_payments(files["payments.csv"])
    logistics = parse_logistics(files["logistics.csv"])
    return orders, payments, logistics

