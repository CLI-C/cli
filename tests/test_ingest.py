"""Tests for services.recon.ingest — field mapping, Excel support, validation."""
from __future__ import annotations

import csv
import unittest
from io import BytesIO, StringIO


class ColumnMappingTests(unittest.TestCase):
    """Test that alias columns are correctly mapped to standard names."""

    def _make_csv_bytes(self, headers: list[str], rows: list[list[str]]) -> bytes:
        buf = StringIO()
        writer = csv.writer(buf)
        writer.writerow(headers)
        writer.writerows(rows)
        return buf.getvalue().encode("utf-8")

    def test_chinese_column_names(self):
        from services.recon.ingest import parse_orders
        content = self._make_csv_bytes(
            ["订单号", "订单状态", "金额", "币种", "下单时间", "店铺", "渠道"],
            [["O1001", "paid", "100.00", "CNY", "2026-04-30T09:00:00", "SHOP_A", "wechat"]],
        )
        records, warnings = parse_orders(content)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].order_id, "O1001")
        self.assertEqual(records[0].order_amount, 100.0)

    def test_english_alias_columns(self):
        from services.recon.ingest import parse_orders
        content = self._make_csv_bytes(
            ["Order ID", "Status", "Amount", "Currency", "Created At", "Store ID", "Channel"],
            [["O2001", "shipped", "250.50", "CNY", "2026-05-01T10:00:00", "SHOP_B", "alipay"]],
        )
        records, warnings = parse_orders(content)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].order_id, "O2001")
        self.assertEqual(records[0].order_amount, 250.5)

    def test_mixed_case_normalization(self):
        from services.recon.ingest import parse_payments
        content = self._make_csv_bytes(
            ["Payment ID", "Order ID", "Pay Status", "Pay Amount", "Pay Channel", "Pay Time"],
            [["P1001", "O1001", "success", "100.00", "wechat", "2026-04-30T09:01:00"]],
        )
        records, warnings = parse_payments(content)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].payment_id, "P1001")

    def test_standard_columns_still_work(self):
        from services.recon.ingest import parse_orders
        content = self._make_csv_bytes(
            ["order_id", "order_status", "order_amount", "currency", "order_time", "store_id", "channel"],
            [["O1001", "paid", "100.00", "CNY", "2026-04-30T09:00:00", "STORE_A", "wechat"]],
        )
        records, warnings = parse_orders(content)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].order_id, "O1001")


class ExcelParsingTests(unittest.TestCase):
    """Test Excel file parsing."""

    def _make_xlsx_bytes(self, headers: list[str], rows: list[list]) -> bytes:
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.append(headers)
        for row in rows:
            ws.append(row)
        buf = BytesIO()
        wb.save(buf)
        buf.seek(0)
        return buf.read()

    def test_parse_orders_from_xlsx(self):
        from services.recon.ingest import parse_orders
        content = self._make_xlsx_bytes(
            ["order_id", "order_status", "order_amount", "currency", "order_time", "store_id", "channel"],
            [["O1001", "paid", 100.0, "CNY", "2026-04-30 09:00:00", "STORE_A", "wechat"]],
        )
        records, warnings = parse_orders(content, filename="orders.xlsx")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].order_id, "O1001")

    def test_parse_payments_from_xlsx(self):
        from services.recon.ingest import parse_payments
        content = self._make_xlsx_bytes(
            ["payment_id", "order_id", "pay_status", "pay_amount", "pay_channel", "pay_time"],
            [["P1001", "O1001", "success", 100.0, "wechat", "2026-04-30 09:01:00"]],
        )
        records, warnings = parse_payments(content, filename="payments.xlsx")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].pay_amount, 100.0)

    def test_excel_with_chinese_columns(self):
        from services.recon.ingest import parse_orders
        content = self._make_xlsx_bytes(
            ["订单号", "订单状态", "金额", "币种", "下单时间", "店铺", "渠道"],
            [["O3001", "paid", 50.0, "CNY", "2026-05-01", "SHOP", "wechat"]],
        )
        records, warnings = parse_orders(content, filename="orders.xlsx")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].order_id, "O3001")

    def test_empty_excel(self):
        from services.recon.ingest import _read_rows_excel
        from openpyxl import Workbook
        wb = Workbook()
        buf = BytesIO()
        wb.save(buf)
        buf.seek(0)
        rows = _read_rows_excel(buf.read())
        self.assertEqual(rows, [])


class RowValidationTests(unittest.TestCase):
    """Test row-level validation warnings."""

    def _make_csv_bytes(self, headers: list[str], rows: list[list[str]]) -> bytes:
        buf = StringIO()
        writer = csv.writer(buf)
        writer.writerow(headers)
        writer.writerows(rows)
        return buf.getvalue().encode("utf-8")

    def test_empty_field_generates_warning(self):
        from services.recon.ingest import parse_orders
        content = self._make_csv_bytes(
            ["order_id", "order_status", "order_amount", "currency", "order_time", "store_id", "channel"],
            [["O1001", "", "100.00", "CNY", "2026-04-30", "STORE_A", "wechat"]],
        )
        _, warnings = parse_orders(content)
        self.assertTrue(any("order_status" in w and "为空" in w for w in warnings))

    def test_invalid_amount_generates_warning(self):
        from services.recon.ingest import parse_payments
        content = self._make_csv_bytes(
            ["payment_id", "order_id", "pay_status", "pay_amount", "pay_channel", "pay_time"],
            [["P1001", "O1001", "success", "not_a_number", "wechat", "2026-04-30"]],
        )
        _, warnings = parse_payments(content)
        self.assertTrue(any("pay_amount" in w for w in warnings))

    def test_clean_data_no_warnings(self):
        from services.recon.ingest import parse_orders
        content = self._make_csv_bytes(
            ["order_id", "order_status", "order_amount", "currency", "order_time", "store_id", "channel"],
            [["O1001", "paid", "100.00", "CNY", "2026-04-30", "STORE_A", "wechat"]],
        )
        _, warnings = parse_orders(content)
        self.assertEqual(len(warnings), 0)


class FileMatchTests(unittest.TestCase):
    """Test keyword-based file matching."""

    def test_standard_csv_names(self):
        from services.recon.ingest import _match_files
        files = {"orders.csv": b"", "payments.csv": b"", "logistics.csv": b""}
        matched = _match_files(files)
        self.assertEqual(matched["orders"], "orders.csv")
        self.assertEqual(matched["payments"], "payments.csv")
        self.assertEqual(matched["logistics"], "logistics.csv")

    def test_excel_with_chinese_names(self):
        from services.recon.ingest import _match_files
        files = {"订单数据.xlsx": b"", "支付明细.xlsx": b"", "物流信息.xlsx": b""}
        matched = _match_files(files)
        self.assertEqual(matched["orders"], "订单数据.xlsx")
        self.assertEqual(matched["payments"], "支付明细.xlsx")
        self.assertEqual(matched["logistics"], "物流信息.xlsx")

    def test_mixed_formats(self):
        from services.recon.ingest import _match_files
        files = {"my_orders.csv": b"", "payment_report.xlsx": b"", "shipping_data.csv": b""}
        matched = _match_files(files)
        self.assertEqual(matched["orders"], "my_orders.csv")
        self.assertEqual(matched["payments"], "payment_report.xlsx")
        self.assertEqual(matched["logistics"], "shipping_data.csv")

    def test_unrecognizable_file_raises(self):
        from services.recon.ingest import parse_triplet
        with self.assertRaises(ValueError):
            parse_triplet({"data1.csv": b"a\n1", "data2.csv": b"b\n2", "data3.csv": b"c\n3"})


class ParseTripletIntegrationTests(unittest.TestCase):
    """Test the full parse_triplet with real sample files."""

    def test_parse_with_standard_csv(self):
        from pathlib import Path
        from services.recon.ingest import parse_triplet
        base = Path("data/recon_samples")
        files = {
            "orders.csv": (base / "orders.csv").read_bytes(),
            "payments.csv": (base / "payments.csv").read_bytes(),
            "logistics.csv": (base / "logistics.csv").read_bytes(),
        }
        orders, payments, logistics, warnings = parse_triplet(files)
        self.assertEqual(len(orders), 4)
        self.assertEqual(len(payments), 4)
        self.assertEqual(len(logistics), 3)


if __name__ == "__main__":
    unittest.main()
