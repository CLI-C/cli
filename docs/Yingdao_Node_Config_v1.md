# 影刀逐节点配置稿（可直接照搭）

版本：`v1`  
适用流程：`inbox -> evaluate_with_agent -> auto_post/mock_erp or exception_queue`

## 1. 流程输入与目录

- `inbox_dir`：`F:\RPA\data\inbox\batch_xxx_inbox`
- `dataset_dir`：`F:\RPA\data\synthetic\batch_xxx`
- `api_base`：`http://127.0.0.1:8010`
- `mock_erp_url`：`http://127.0.0.1:8877/mock_erp/index.html`

## 2. 全局变量（建议命名）

| 变量名 | 类型 | 示例 |
|---|---|---|
| `g_inbox_dir` | 文本 | `F:\RPA\data\inbox\batch_20260429_133631_inbox` |
| `g_dataset_dir` | 文本 | `F:\RPA\data\synthetic\batch_20260429_133631` |
| `g_api_base` | 文本 | `http://127.0.0.1:8010` |
| `g_mock_erp_url` | 文本 | `http://127.0.0.1:8877/mock_erp/index.html` |
| `g_historical_keys` | 列表/文本 | `[]` |
| `g_run_log_csv` | 文本 | `F:\RPA\data\processed\yd_flow_run_log.csv` |

## 3. 节点清单（按顺序）

### 节点 01：读取邮件目录列表

- 类型：文件/文件夹遍历
- 输入：`g_inbox_dir`
- 过滤：目录名匹配 `mail_*`
- 输出：`v_mail_dir_list`

### 节点 02：循环邮件目录

- 类型：循环
- 循环体变量：`v_mail_dir`

### 节点 03：读取 metadata.json

- 类型：读取文本文件
- 路径：`{v_mail_dir}\metadata.json`
- 输出：`v_metadata_text`

### 节点 04：JSON 解析 metadata

- 类型：JSON 解析
- 输入：`v_metadata_text`
- 输出对象：`v_metadata`
- 关键字段：`sample_id`

### 节点 05：从 invoices.csv 查询当前 sample

- 类型：读取 CSV + 过滤
- CSV 路径：`{g_dataset_dir}\invoices.csv`
- 过滤条件：`sample_id == v_metadata.sample_id`
- 输出：`v_invoice_row`

### 节点 06：读取 suppliers.csv

- 类型：读取 CSV
- 路径：`{g_dataset_dir}\suppliers.csv`
- 输出：`v_suppliers_rows`

### 节点 07：读取 purchase_orders.csv

- 类型：读取 CSV
- 路径：`{g_dataset_dir}\purchase_orders.csv`
- 输出：`v_po_rows`

### 节点 08：组装 invoice 对象

- 类型：变量赋值 / JSON 构造
- 输出：`v_invoice_obj`
- 字段映射：
  - `invoice_no <- v_invoice_row.invoice_no`
  - `supplier_id <- v_invoice_row.supplier_id`
  - `supplier_name <- v_invoice_row.supplier_name`
  - `supplier_tax_id <- v_invoice_row.supplier_tax_id`
  - `po_no <- v_invoice_row.po_no`
  - `total_amount <- number(v_invoice_row.total_amount)`
  - `tax_amount <- number(v_invoice_row.tax_amount)`
  - `invoice_date <- v_invoice_row.invoice_date`
  - `bank_account <- v_invoice_row.bank_account`
  - `ocr_confidence <- number(v_invoice_row.ocr_confidence)`
  - `has_attachment <- bool(v_invoice_row.has_attachment)`
  - `currency <- v_invoice_row.currency`

### 节点 09：组装 API 请求体

- 类型：JSON 构造
- 输出：`v_api_payload`
- 模板见：[evaluate_with_agent_template.json](F:/RPA/ydrpa_flows/payload_templates/evaluate_with_agent_template.json)

### 节点 10：HTTP 调用 evaluate_with_agent

- 类型：HTTP 请求
- 方法：`POST`
- URL：`{g_api_base}/evaluate_with_agent`
- Header：`Content-Type: application/json`
- Body：`v_api_payload`
- 超时：`15000 ms`
- 重试：`3 次`
- 输出：`v_result_json`

### 节点 11：解析 decision

- 类型：JSON 解析
- 输入：`v_result_json`
- 输出：`v_result`
- 关键字段：
  - `v_decision = v_result.decision`
  - `v_exception_type = v_result.exception_type`
  - `v_next_action = v_result.next_action`

### 节点 12：分支判断

- 条件 A：`v_decision == "auto_post"` -> 进入 ERP 录入子流程
- 条件 B：否则 -> 进入异常子流程

### 节点 13A：打开 Mock ERP 并登录

- 类型：网页自动化
- URL：`g_mock_erp_url`
- 点击：`id=login-button`

### 节点 14A：填写录入字段

- 类型：网页输入
- 元素映射见：[Mock_ERP_Field_Mapping.md](F:/RPA/docs/Mock_ERP_Field_Mapping.md)

### 节点 15A：提交并读取单号

- 点击：`id=btn-submit-posting`
- 读取文本：`id=posting-document-number`
- 输出：`v_posting_doc_text`

### 节点 13B：异常处理写文件

- 类型：写文本/JSON
- 路径建议：`F:\RPA\data\exception\yd_flow\{sample_id}.json`
- 内容：`sample_id, decision, exception_type, reason, review_checklist, supplier_email_subject`

### 节点 16：写运行日志（每单）

- 类型：追加写 CSV
- 路径：`g_run_log_csv`
- 字段：
  - `sample_id`
  - `invoice_no`
  - `decision`
  - `exception_type`
  - `next_action`
  - `posting_doc_text`
  - `processed_at`

### 节点 17：循环结束后拉取指标

- HTTP `GET {g_api_base}/metrics`
- 保存：`F:\RPA\data\processed\yd_metrics_snapshot.json`

## 4. API 模板

- `POST /evaluate_with_agent` 请求体模板：  
  [evaluate_with_agent_template.json](F:/RPA/ydrpa_flows/payload_templates/evaluate_with_agent_template.json)

## 5. 异常处理策略

1. HTTP 超时：重试 3 次后写失败队列，不中断整批。
2. 页面元素找不到：截图并写失败记录，继续下一单。
3. CSV 行为空：写数据质量异常，不中断流程。

## 6. 面试演示最短路径（15分钟）

1. 先处理 `mail_00001` 到 `mail_00005` 五单。
2. 展示一单 `auto_post` 成功录入和 `posting document no`。
3. 展示一单 `manual_review` 异常分流和 `supplier_email_subject`。
4. 展示 `GET /metrics` 返回数据。
5. 打开 `dashboards/ap_dashboard.html` 展示统计面板。

