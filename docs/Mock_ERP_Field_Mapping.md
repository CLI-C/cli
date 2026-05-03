# Mock ERP 字段映射（影刀联调）

## 1. 页面入口

- 页面文件：`F:\RPA\mock_erp\index.html`
- 推荐启动方式：`python -m http.server 8877` 后访问 `http://127.0.0.1:8877/mock_erp/index.html`

## 2. 登录区元素

| 功能 | 元素ID |
|---|---|
| 用户名输入 | `login-username` |
| 密码输入 | `login-password` |
| 公司代码输入 | `login-company-code` |
| 登录按钮 | `login-button` |
| 登录状态文本 | `login-status` |

## 3. 菜单元素

| 功能 | 元素ID |
|---|---|
| AP工作区菜单 | `menu-ap` |
| 发票录入菜单 | `menu-invoice-entry` |

## 4. 发票录入字段

| 业务字段 | 元素ID | 来源字段（建议） |
|---|---|---|
| 发票号 | `field-invoice-no` | `invoice.invoice_no` |
| 供应商ID | `field-supplier-id` | `invoice.supplier_id` |
| 供应商名称 | `field-supplier-name` | `invoice.supplier_name` |
| PO号 | `field-po-no` | `invoice.po_no` |
| 含税总额 | `field-amount-total` | `invoice.total_amount` |
| 税额 | `field-tax-amount` | `invoice.tax_amount` |
| 发票日期 | `field-invoice-date` | `invoice.invoice_date` |
| 银行账号 | `field-bank-account` | `invoice.bank_account` |
| 币种 | `field-currency` | 固定 `CNY` |

## 5. 提交与结果

| 功能 | 元素ID |
|---|---|
| 入账提交按钮 | `btn-submit-posting` |
| 清空按钮 | `btn-clear-form` |
| 入账状态文本 | `posting-status` |
| 入账单号文本 | `posting-document-number` |
| 已入账表格 | `posted-table` |
| 已入账表格体 | `posted-table-body` |

## 6. 影刀流程建议

1. 打开页面并登录。
2. 从 `evaluate` 或 `evaluate_with_agent` 结果读取 `decision`。  
3. 当 `decision=auto_post` 时填充字段并点击 `btn-submit-posting`。  
4. 读取 `posting-document-number` 文本，写回运行日志。  
5. 当 `decision=manual_review/reject` 时跳过录入并写异常队列。

