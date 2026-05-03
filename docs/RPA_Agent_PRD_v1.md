# 智能供应商对账与发票入账 RPA Agent 平台

版本：`v1.0`  
作者：`候选人项目（影刀 + Python + AI）`  
日期：`2026-04-29`

## 1. 项目目标

构建一个可演示、可测试、可量化的企业级自动化项目，覆盖财务应付账款（AP）中“邮件收件 -> 发票识别 -> 三单匹配 -> 异常处理 -> 审批 -> ERP入账 -> 报表监控”的端到端流程。  
项目用于求职展示，目标同时匹配 `RPA开发`、`AI应用`、`Python自动化` 岗位。

## 2. 业务问题与价值

### 2.1 当前痛点

- 财务人员需要手工下载邮件附件、录入系统、核对金额，流程重复且耗时。
- 票据来源复杂（PDF、图片、Excel、扫描件），容易漏处理或错录。
- 异常（金额不一致、缺PO、重复发票）处理依赖经验，缺乏统一标准。
- 难以追踪自动化效果，管理层看不到清晰指标。

### 2.2 目标收益

- 提高发票处理自动化率，减少人工录入时间。
- 通过规则引擎 + AI 辅助判断，提升异常识别一致性。
- 建立完整审计日志，支持面试中展示“企业级可追溯”能力。
- 形成可复用模板，可平移到采购、人事、客服等流程。

## 3. 范围定义

### 3.1 In Scope（本期实现）

- 影刀机器人自动读取“模拟财务邮箱目录”并下载附件。
- 发票/对账单/PO 数据抽取与标准化。
- Python 规则引擎进行三单匹配与风险判定。
- AI Agent 对异常进行归因与处理建议生成。
- 通过影刀操作 Mock ERP Web 页面完成自动入账。
- 异常单据进入人工审批队列（简化审批页或审批表）。
- 监控看板输出处理量、自动通过率、异常分布等指标。
- 合成测试数据工厂（Synthetic Data Factory）。

### 3.2 Out of Scope（本期不做）

- 对接真实生产 ERP（SAP/金蝶/用友）正式环境。
- 对接真实企业邮箱与真实供应商数据。
- 复杂多级审批权限系统与SSO。
- 深度模型训练与专有OCR模型微调。

## 4. 角色与使用者

- 财务专员：查看待处理单据，处理异常，审批高风险单据。
- 采购专员：响应金额/PO异常，补充业务信息。
- 自动化开发者：维护影刀流程与 Python 服务。
- 管理者：查看自动化效果报表与异常趋势。

## 5. 端到端业务流程

1. 影刀按计划任务扫描模拟邮箱目录并读取邮件元数据。
2. 机器人下载附件（发票、PO、对账单）并归档到批次目录。
3. OCR/解析后得到结构化字段，传入 Python API。
4. 规则引擎执行校验（重复票据、金额匹配、供应商一致性等）。
5. AI Agent 对异常进行分类并生成处理建议与沟通文案。
6. 判定可自动入账的单据，由影刀登录 Mock ERP 执行录入。
7. 高风险或低置信度单据进入人工审批队列。
8. 输出审计日志与看板指标。

## 6. 系统架构与分工

### 6.1 影刀职责（执行层）

- 邮箱/目录监听与附件处理
- OCR触发与基础字段提取
- 调用 Python API（HTTP）
- Web 系统自动操作（Mock ERP）
- 通知与流程编排（成功/失败/审批）

### 6.2 Python职责（决策层）

- 数据清洗与字段标准化（Pandas）
- 规则引擎（三单匹配、风控规则）
- AI Agent 异常归因与建议
- 审计日志写入（SQLite/PostgreSQL）
- 报表聚合接口（供 Streamlit 展示）

### 6.3 推荐技术栈

- RPA：影刀
- Python：FastAPI, Pandas, SQLAlchemy
- 数据库：SQLite（开发）/ PostgreSQL（可选）
- 可视化：Streamlit
- AI：LLM API（可切换供应商）

## 7. AI Agent 设计

### 7.1 Agent输入

- OCR结构化字段
- 供应商主数据
- PO/收货/历史入账记录
- 规则引擎中间结果

### 7.2 Agent输出（统一协议）

```json
{
  "decision": "auto_post | manual_review | reject",
  "risk_level": "low | medium | high",
  "exception_type": "amount_mismatch | missing_po | duplicate_invoice | supplier_mismatch | bank_changed | low_confidence | attachment_missing",
  "reason": "string",
  "next_action": "post_to_erp | send_supplier_email | route_for_approval",
  "draft_message": "string"
}
```

### 7.3 设计原则

- 规则优先：硬规则决定底线，AI负责解释与建议。
- 可审计：每次决策必须落日志，记录输入、输出、耗时。
- 可恢复：审批通过后支持从中间状态继续执行。

## 8. 规则引擎（首批规则）

- 重复发票：`invoice_no + supplier_tax_id` 已存在则拒绝入账。
- 金额匹配：`invoice_total` 不得超出 `po_total` 容差阈值。
- 供应商一致性：发票供应商必须存在主数据且税号一致。
- 银行账号变更：若与主数据不同，进入高风险审批。
- OCR置信度：低于阈值进入人工复核。
- 附件完整性：发票与必要附件缺失时转异常。

## 9. 合成测试数据工厂（关键亮点）

### 9.1 目标

在无真实票据条件下，批量生成可回放、可评估的测试集，覆盖正常和异常场景。

### 9.2 生成内容

- 发票 PDF/PNG（显著标记 `SAMPLE / TEST ONLY`）
- PO、收货单、对账单（CSV/Excel）
- 供应商主数据（CSV）
- 模拟邮件元数据（JSON）
- 每条样本 ground truth（JSON）

### 9.3 异常分布（示例500条）

- 正常通过：300
- 金额不一致：50
- 缺少PO：40
- 供应商税号不一致：30
- 重复发票：25
- 银行账号变更：20
- OCR低置信度：20
- 附件缺失：15

## 10. 数据结构（最小集）

### 10.1 表：`invoices`

- `invoice_id`
- `invoice_no`
- `supplier_id`
- `invoice_date`
- `amount_total`
- `ocr_confidence`
- `status`

### 10.2 表：`exceptions`

- `exception_id`
- `invoice_id`
- `exception_type`
- `risk_level`
- `reason`
- `resolution_status`

### 10.3 表：`run_logs`

- `run_id`
- `step_name`
- `input_hash`
- `output_summary`
- `duration_ms`
- `created_at`

## 11. 验收标准（MVP）

- 可完成 100 条样本端到端自动处理，不中断运行。
- 自动入账成功率 >= 95%（仅针对可自动通过样本）。
- 异常分类准确率 >= 85%。
- 审批后可恢复执行并成功入账。
- 看板可展示处理量、自动化率、异常类型、平均耗时。
- 全链路日志可追溯到单据级别。

## 12. 里程碑（2周版本）

### Week 1

1. 完成目录结构与配置文件。
2. 完成合成数据工厂与 ground truth 生成。
3. 完成 Python 规则引擎 API（不含 LLM）。
4. 完成影刀基础流程（读取 -> 调API -> 结果分流）。

### Week 2

1. 接入 AI Agent 异常解释与建议。
2. 完成 Mock ERP 自动入账流程。
3. 完成审批队列与恢复机制。
4. 完成看板与指标统计。
5. 完成演示脚本与简历项目描述。

## 13. 目录建议

```text
F:\RPA
  docs/
    RPA_Agent_PRD_v1.md
  data/
    synthetic/
    inbox/
    processed/
    exception/
  services/
    api/
    rules/
    agent/
  dashboards/
  mock_erp/
  ydrpa_flows/
  tests/
```

## 14. 风险与应对

- OCR效果波动：引入低置信度复核阈值，保证入账安全。
- LLM输出不稳定：使用固定输出协议 + JSON schema 校验。
- UI自动化脆弱：Mock ERP 元素使用稳定 `id`，并增加重试逻辑。
- 数据过于理想化：合成样本加入噪声、旋转、模糊和格式扰动。

## 15. 简历可量化结果模板

- 搭建影刀 + Python 的 AI Agent 自动化平台，覆盖发票处理全链路。
- 端到端自动处理 `500+` 单据，自动通过率达到 `70%~85%`。
- 异常识别准确率达到 `85%+`，人工录入耗时降低 `60%+`。
- 建立单据级审计日志与监控看板，实现流程可追溯、可运营。

