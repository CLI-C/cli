# 影刀流程大纲（Phase 2）

## 1. 入口

- 读取目录：`data/inbox/batch_xxx_inbox/mail_*`
- 每个 `mail_*` 目录读取 `metadata.json` 与 `attachments`

## 2. 数据组装

- 从 `metadata.json` 获取 `sample_id`、`invoice_no`、`sender`
- 从附件文本或 OCR 结果提取发票字段
- 组装 API 请求体：`invoice + suppliers + purchase_orders + historical_invoice_keys`

## 3. 调用决策接口

- HTTP `POST http://127.0.0.1:8010/evaluate_with_agent`
- 解析返回：
  - `decision`
  - `next_action`
  - `agent_summary`
  - `supplier_email_subject`
  - `supplier_email_body`

## 4. 分流逻辑

- `decision=auto_post`：进入 Mock ERP 录入流程
- `decision=manual_review`：写入异常队列 + 推送审批
- `decision=reject`：写入拒绝队列 + 供应商通知

## 5. Mock ERP录入

- 打开 `mock_erp/index.html` 或本地URL
- 登录后填充字段映射（见 `docs/Mock_ERP_Field_Mapping.md`）
- 点击 `btn-submit-posting`
- 读取 `posting-document-number` 并回写日志

## 6. 日志输出

- 记录：`sample_id`, `decision`, `exception_type`, `posting_doc_no`, `timestamp`
- 输出：`data/processed` 或 `data/exception` 对应目录

