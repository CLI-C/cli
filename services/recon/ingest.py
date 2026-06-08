"""Data ingestion — CSV/Excel parsing with field mapping and validation.

Supports:
- CSV and Excel (.xlsx) file formats
- Column name aliasing (e.g. '订单号' → 'order_id', 'Amount' → 'order_amount')
- Row-level data quality validation with warnings
- Keyword-based file matching (no strict filename requirement)
"""
from __future__ import annotations

import csv
from io import BytesIO, StringIO
from typing import Any

from .models import LogisticsRecord, OrderRecord, PaymentRecord


# ── Required columns ─────────────────────────────────────────────────

ORDER_REQUIRED = {"order_id", "order_status", "order_amount", "currency", "order_time", "store_id", "channel"}
PAYMENT_REQUIRED = {"payment_id", "order_id", "pay_status", "pay_amount", "pay_channel", "pay_time"}
LOGISTICS_REQUIRED = {"shipment_id", "order_id", "logistics_status", "ship_time"}


# ── Column alias tables ──────────────────────────────────────────────
# key = 标准列名，value = 可接受的别名（全小写，已 strip）

_ORDER_ALIASES: dict[str, list[str]] = {
    "order_id": ["order_id", "order_no", "orderid", "订单号", "订单编号", "id"],
    "order_status": ["order_status", "status", "订单状态", "状态"],
    "order_amount": ["order_amount", "amount", "金额", "订单金额", "总金额"],
    "currency": ["currency", "币种", "货币", "currency_code"],
    "order_time": ["order_time", "created_at", "下单时间", "创建时间", "order_date"],
    "store_id": ["store_id", "shop_id", "店铺", "店铺id", "shop", "store"],
    "channel": ["channel", "渠道", "支付渠道", "sales_channel"],
}

_PAYMENT_ALIASES: dict[str, list[str]] = {
    "payment_id": ["payment_id", "pay_id", "payment_no", "支付单号", "交易号"],
    "order_id": ["order_id", "order_no", "orderid", "订单号", "订单编号"],
    "pay_status": ["pay_status", "status", "支付状态", "交易状态"],
    "pay_amount": ["pay_amount", "amount", "支付金额", "实付金额", "交易金额"],
    "pay_channel": ["pay_channel", "channel", "支付渠道", "渠道", "payment_method"],
    "pay_time": ["pay_time", "paid_at", "支付时间", "交易时间", "transaction_time"],
    "refund_amount": ["refund_amount", "refund", "退款金额", "退款"],
}

_LOGISTICS_ALIASES: dict[str, list[str]] = {
    "shipment_id": ["shipment_id", "ship_id", "tracking_no", "物流单号", "运单号"],
    "order_id": ["order_id", "order_no", "orderid", "订单号", "订单编号"],
    "logistics_status": ["logistics_status", "status", "物流状态", "配送状态"],
    "ship_time": ["ship_time", "shipped_at", "发货时间", "揽收时间"],
    "sign_time": ["sign_time", "signed_at", "签收时间", "签收"],
}


def _safe_float(value: str | None) -> float:
    """Convert to float, returning 0.0 for invalid values."""
    try:
        return float(value or 0)
    except (ValueError, TypeError):
        return 0.0


# ── Format detection & row reading ───────────────────────────────────

def _read_rows(content: bytes, filename: str = "") -> list[dict[str, str]]:
    """Read rows from CSV or Excel content, auto-detecting format."""
    if filename.lower().endswith((".xlsx", ".xls")):
        return _read_rows_excel(content)
    return _read_rows_csv(content)


def _read_rows_csv(content: bytes) -> list[dict[str, str]]:
    text = content.decode("utf-8", errors="ignore")
    reader = csv.DictReader(StringIO(text))
    return list(reader)


def _read_rows_excel(content: bytes) -> list[dict[str, str]]:
    from openpyxl import load_workbook
    wb = load_workbook(BytesIO(content), read_only=True, data_only=True)
    ws = wb.active
    rows_iter = ws.iter_rows(values_only=True)
    try:
        first_row = next(rows_iter)
    except StopIteration:
        return []
    headers = [str(h).strip() if h else f"col_{i}" for i, h in enumerate(first_row)]
    result = []
    for row in rows_iter:
        record = {}
        for i, cell in enumerate(row):
            key = headers[i] if i < len(headers) else f"col_{i}"
            record[key] = str(cell).strip() if cell is not None else ""
        result.append(record)
    wb.close()
    return result


# ── Column normalization ─────────────────────────────────────────────

def _build_reverse_map(alias_map: dict[str, list[str]]) -> dict[str, str]:
    """Build a reverse lookup: lowercase alias → standard name."""
    reverse: dict[str, str] = {}
    for standard, aliases in alias_map.items():
        for alias in aliases:
            reverse[alias.lower().strip()] = standard
    return reverse


def _normalize_columns(rows: list[dict[str, str]], alias_map: dict[str, list[str]]) -> list[dict[str, str]]:
    """Rename columns to standard names using alias mapping."""
    if not rows:
        return rows
    reverse = _build_reverse_map(alias_map)
    normalized = []
    for row in rows:
        new_row = {}
        for key, value in row.items():
            # strip, lowercase, and remove spaces for matching
            lookup = key.lower().strip().replace(" ", "_")
            norm_key = reverse.get(lookup, key)
            new_row[norm_key] = value
        normalized.append(new_row)
    return normalized


# ── Validation ───────────────────────────────────────────────────────

def _validate_header(rows: list[dict[str, str]], required: set[str], name: str) -> None:
    if not rows:
        raise ValueError(f"{name} 为空")
    actual = set(rows[0].keys())
    missing = sorted(required - actual)
    if missing:
        raise ValueError(f"{name} 缺少必需列: {', '.join(missing)}")


def _validate_rows(rows: list[dict[str, str]], required: set[str], name: str) -> list[str]:
    """Validate each row, return warning messages (non-fatal)."""
    warnings: list[str] = []
    amount_cols = {col for col in required if "amount" in col}
    for i, row in enumerate(rows, 1):
        for col in required:
            val = row.get(col, "")
            if not val.strip():
                warnings.append(f"{name} 第{i}行: {col} 为空")
        for col in amount_cols:
            val = row.get(col, "")
            if val.strip():
                try:
                    float(val)
                except ValueError:
                    warnings.append(f"{name} 第{i}行: {col} 不是有效数字 ('{val}')")
    return warnings


# ── Parse functions ──────────────────────────────────────────────────

def parse_orders(content: bytes, filename: str = "orders.csv") -> tuple[list[OrderRecord], list[str]]:
    rows = _read_rows(content, filename)
    rows = _normalize_columns(rows, _ORDER_ALIASES)
    _validate_header(rows, ORDER_REQUIRED, filename)
    warnings = _validate_rows(rows, ORDER_REQUIRED, filename)
    records: list[OrderRecord] = []
    for row in rows:
        records.append(
            OrderRecord(
                order_id=row["order_id"].strip(),
                order_status=row["order_status"].strip(),
                order_amount=_safe_float(row.get("order_amount", "0")),
                currency=row["currency"].strip() or "CNY",
                order_time=row["order_time"].strip(),
                store_id=row["store_id"].strip(),
                channel=row["channel"].strip(),
            )
        )
    return records, warnings


def parse_payments(content: bytes, filename: str = "payments.csv") -> tuple[list[PaymentRecord], list[str]]:
    rows = _read_rows(content, filename)
    rows = _normalize_columns(rows, _PAYMENT_ALIASES)
    _validate_header(rows, PAYMENT_REQUIRED, filename)
    warnings = _validate_rows(rows, PAYMENT_REQUIRED, filename)
    records: list[PaymentRecord] = []
    for row in rows:
        records.append(
            PaymentRecord(
                payment_id=row["payment_id"].strip(),
                order_id=row["order_id"].strip(),
                pay_status=row["pay_status"].strip(),
                pay_amount=_safe_float(row.get("pay_amount", "0")),
                pay_channel=row["pay_channel"].strip(),
                pay_time=row["pay_time"].strip(),
                refund_amount=_safe_float(row.get("refund_amount", "0")),
            )
        )
    return records, warnings


def parse_logistics(content: bytes, filename: str = "logistics.csv") -> tuple[list[LogisticsRecord], list[str]]:
    rows = _read_rows(content, filename)
    rows = _normalize_columns(rows, _LOGISTICS_ALIASES)
    _validate_header(rows, LOGISTICS_REQUIRED, filename)
    warnings = _validate_rows(rows, LOGISTICS_REQUIRED, filename)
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
    return records, warnings


# ── File matching ────────────────────────────────────────────────────

def _match_files(files: dict[str, bytes]) -> dict[str, str]:
    """Match uploaded files to their roles by filename keywords.

    Returns a dict mapping role ("orders", "payments", "logistics") to the
    original filename key in the input dict.
    """
    rules = [
        ("orders", ["order", "订单"]),
        ("payments", ["pay", "支付", "payment"]),
        ("logistics", ["logistics", "ship", "物流", "配送"]),
    ]
    matched: dict[str, str] = {}
    used: set[str] = set()
    for role, keywords in rules:
        for fname in files:
            if fname in used:
                continue
            lower = fname.lower()
            if any(kw in lower for kw in keywords):
                matched[role] = fname
                used.add(fname)
                break
    return matched


def parse_triplet(
    files: dict[str, bytes],
) -> tuple[list[OrderRecord], list[PaymentRecord], list[LogisticsRecord], list[str]]:
    """Parse order, payment, and logistics data from uploaded files.

    Accepts CSV and Excel files. Matches files by filename keywords.
    Returns (orders, payments, logistics, warnings).
    """
    matched = _match_files(files)
    missing_roles = sorted({"orders", "payments", "logistics"} - set(matched.keys()))
    if missing_roles:
        raise ValueError(f"无法识别以下数据文件: {', '.join(missing_roles)}。文件名需包含 order/pay/logistics 等关键词。")

    orders, w1 = parse_orders(files[matched["orders"]], matched["orders"])
    payments, w2 = parse_payments(files[matched["payments"]], matched["payments"])
    logistics, w3 = parse_logistics(files[matched["logistics"]], matched["logistics"])
    return orders, payments, logistics, w1 + w2 + w3


# ── Backward-compatible wrapper ──────────────────────────────────────

def parse_triplet_legacy(files: dict[str, bytes]) -> tuple[list[OrderRecord], list[PaymentRecord], list[LogisticsRecord]]:
    """Legacy interface: exact filename matching, no warnings. Used by tests."""
    expected = {"orders.csv", "payments.csv", "logistics.csv"}
    got = set(files.keys())
    missing = sorted(expected - got)
    if missing:
        raise ValueError(f"Missing required files: {', '.join(missing)}")
    orders, _ = parse_orders(files["orders.csv"], "orders.csv")
    payments, _ = parse_payments(files["payments.csv"], "payments.csv")
    logistics, _ = parse_logistics(files["logistics.csv"], "logistics.csv")
    return orders, payments, logistics
