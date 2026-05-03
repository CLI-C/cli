# Phase 2 API Contract（影刀对接）

## 1. 基础决策接口

- `POST /evaluate`
- 返回：规则引擎结果（不含AI增强）

## 2. AI增强接口

- `POST /evaluate_with_agent`
- 返回：规则引擎结果 + AI Agent 建议

## 3. 请求体（示例）

```json
{
  "invoice": {
    "invoice_no": "INV2026000001",
    "supplier_id": "SUP0001",
    "supplier_name": "SAMPLE Supplier 001",
    "supplier_tax_id": "123456789012345",
    "po_no": "PO2026000001",
    "total_amount": 1000.0,
    "tax_amount": 130.0,
    "invoice_date": "2026-02-01",
    "bank_account": "621234567890123456",
    "ocr_confidence": 0.95,
    "has_attachment": true,
    "currency": "CNY"
  },
  "suppliers": [
    {
      "supplier_id": "SUP0001",
      "supplier_name": "SAMPLE Supplier 001",
      "supplier_tax_id": "123456789012345",
      "bank_account": "621234567890123456"
    }
  ],
  "purchase_orders": [
    {
      "po_no": "PO2026000001",
      "supplier_id": "SUP0001",
      "total_amount": 1000.0,
      "currency": "CNY",
      "status": "open"
    }
  ],
  "historical_invoice_keys": [],
  "agent_options": {
    "include_checklist": true
  }
}
```

## 4. 返回体关键字段

- `decision`: `auto_post | manual_review | reject`
- `risk_level`: `low | medium | high`
- `exception_type`: 异常分类
- `next_action`: `post_to_erp | route_for_approval | send_supplier_email`
- `agent_summary`: AI Agent 对本单据的解释
- `supplier_email_subject`: 给供应商邮件主题（可空）
- `supplier_email_body`: 给供应商邮件正文（可空）
- `review_checklist`: 人工复核要点列表

