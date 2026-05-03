# 基于 RPA + AI Agent 的智能票据自动化助手（E2E 开发文档 v2）

版本：`v2.0`  
日期：`2026-04-30`  
定位：`求职可演示 + 可落地开发`

## 1. 文档目标

本版本用于解决“流程未打通”的问题，明确从上传票据到执行完成反馈的端到端标准，约束开发边界、验收口径和迭代优先级。

---

## 2. 业务目标（必须达成）

用户在界面上传票据文件后，系统应完成以下闭环：

1. 自动解析票据数据；
2. 基于主数据与规则引擎进行校验；
3. 由 AI Agent 输出异常归因与处理建议；
4. 将可自动处理项交给 RPA 执行（Mock ERP/真实系统）；
5. 将异常项入队等待人工处理；
6. 输出统计看板与可下载报告。

---

## 3. 端到端主流程

### 3.1 正常流（Happy Path）

1. 用户上传 `.txt/.csv` 票据文件。
2. 系统解析并结构化票据字段。
3. 规则引擎判定 `decision=auto_post`。
4. RPA 执行器将数据录入 ERP（当前为 Mock ERP）。
5. 记录入账单号、执行耗时、审计日志。
6. 前端展示成功结果和汇总统计。

### 3.2 异常流（Exception Path）

1. 解析失败或字段缺失 -> 标记 `parse_failed`。
2. 规则判定 `manual_review/reject` -> 入异常队列。
3. AI Agent 输出：
   - `exception_type`
   - `reason`
   - `review_checklist`
   - `supplier_email_subject/body`
4. 结果进入待处理清单，并可导出 CSV/JSON。

---

## 4. 功能需求（按模块）

## 4.1 上传与解析模块

### 必选

- 支持多文件上传；
- 支持 `.txt` 单票据与 `.csv` 批量票据；
- 支持自定义主数据目录（supplier/PO）；
- 记录每个文件解析状态（成功/失败/条数/错误原因）；
- 生成 `upload_analysis_*.json` 报告。

### 可选（后续）

- 支持 PDF/图片上传并 OCR；
- 上传模板校验与示例下载。

## 4.2 决策与 Agent 模块

### 必选

- 规则引擎输出：`decision/risk_level/exception_type/next_action/reason`；
- Agent 补充输出：`agent_summary/review_checklist/supplier_email_subject/body`；
- 重复票据识别（invoice_no + supplier_tax_id）；
- 主数据一致性校验（税号、银行账号、PO 映射）。

## 4.3 RPA 执行模块

### 必选

- 对 `auto_post` 单据触发执行器；
- 执行器录入后返回 `posting_doc_no`；
- 执行失败自动重试（默认 3 次）；
- 失败后转异常队列。

### 当前阶段约束

- 先对接 Mock ERP；
- 与影刀流程保持字段 ID 映射稳定。

## 4.4 日志与报表模块

### 必选

- 持久化 run 级别日志（SQLite）；
- 异常队列可查询、可导出；
- Dashboard 展示：
  - 总处理量
  - 自动化率
  - 异常率
  - 异常分布
  - 最近批次执行结果

---

## 5. 数据契约（核心）

## 5.1 Invoice 标准字段

- `invoice_no`
- `supplier_id`（可空）
- `supplier_name`
- `supplier_tax_id`
- `po_no`（可空）
- `total_amount`
- `tax_amount`
- `invoice_date`
- `bank_account`
- `ocr_confidence`
- `has_attachment`
- `currency`

## 5.2 决策输出字段

- `decision`: `auto_post | manual_review | reject`
- `risk_level`: `low | medium | high`
- `exception_type`
- `reason`
- `next_action`
- `agent_summary`
- `review_checklist`

---

## 6. 非功能需求（NFR）

- 响应：上传后 3 秒内返回首屏统计（<= 50 条样本）；
- 成功率：同批次处理成功率 >= 95%（不含数据本身缺陷）；
- 稳定性：连续 100 条样本处理无崩溃；
- 可追溯：任意结果可回溯到输入文件、决策依据和执行日志；
- 安全：敏感信息不明文写日志（账号密码、密钥）。

---

## 7. 验收标准（E2E）

## 7.1 功能验收

1. 上传 1 个 `.txt` 文件可完成分析并出结果；
2. 上传 1 个 `.csv`（>=50 条）可完成批量分析；
3. `auto_post` 与 `manual_review/reject` 分流正确；
4. 异常队列可导出；
5. Dashboard 数据与 run 日志一致。

## 7.2 一致性验收

1. 上传结果中的 `decision_distribution` 与数据库统计一致；
2. 异常类型数量与异常队列条目一致；
3. ERP 入账数量与 `auto_post` 成功数一致。

---

## 8. 当前实现状态与缺口

## 已实现

- 上传分析页面（`.txt/.csv`）
- 规则引擎 + Agent 建议输出
- 批处理、异常队列、SQLite、Dashboard
- Mock ERP 页面与字段映射

## 未完全打通（必须补）

1. 上传分析结果到 RPA 执行器的自动触发链路（目前偏离线）；
2. RPA 执行结果回写上传分析页面实时状态；
3. 文件级失败重试与恢复机制（断点续跑）；
4. PDF/图片 OCR 上传链路；
5. 统一任务编排器（upload run 与 inbox run 需要统一 run_id 体系）。

---

## 9. 开发计划（建议 3 天）

### Day 1：流程打通

- 上传分析 -> 自动生成执行任务列表；
- 建立 `run_id` 贯通上传、决策、执行、报表。

### Day 2：执行联动

- `auto_post` 任务自动触发 RPA；
- 执行结果（成功/失败/单号）回写。

### Day 3：稳定性与演示

- 异常重试/断点续跑；
- 验收脚本；
- 生成演示版报告与简历项目成果数据。

---

## 10. 面试可讲的“打通定义”

项目是否打通，以这 4 条为准：

1. 上传即触发分析；
2. 分析结果自动驱动执行；
3. 执行结果回写形成闭环；
4. 全链路可查、可导出、可复盘。

