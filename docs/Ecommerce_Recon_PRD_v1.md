# 基于 RPA + AI Agent 的电商订单对账与异常工单自动化平台（开发文档 v1）

版本：`v1.0`  
日期：`2026-04-30`  
适用对象：`RPA开发 / Python自动化 / AI应用岗位项目交付`

---

## 1. 项目定义

## 1.1 目标

构建一套端到端自动化系统，实现：

1. 上传或批量接入订单、支付、物流数据；
2. 自动完成三方对账；
3. 自动识别异常并分级；
4. AI Agent 生成异常解释与处置建议；
5. RPA 自动创建工单并回写结果；
6. 输出可追溯日志与运营看板。

## 1.2 范围边界

### In Scope

- 电商订单、支付、物流三方数据对账；
- 工单自动创建（先对接 Mock 工单系统，后可替换真实系统）；
- 邮件/IM 通知；
- 异常状态流转；
- 报表与导出。

### Out of Scope（首版）

- 真实资金操作（打款、退款执行）；
- 多云多区域复杂部署；
- 深度模型训练与私有 OCR 模型训练。

---

## 2. 业务流程（E2E）

1. 用户上传 `orders.csv`、`payments.csv`、`logistics.csv`（或系统目录监听批次文件）；
2. 系统校验文件结构与字段完整性；
3. 数据标准化（字段映射、时间/金额统一、去重）；
4. 对账引擎执行规则；
5. 输出正常单、异常单；
6. Agent 对异常单生成归因、处理建议与工单摘要；
7. RPA 执行器自动录入工单系统；
8. 回写工单号与执行状态；
9. 输出看板、下载报告、审计日志。

---

## 3. 角色与权限

1. 运营专员：上传数据、查看对账结果、跟进异常工单。  
2. 财务专员：关注金额相关异常（支付不一致、退款异常）。  
3. 客服主管：查看工单优先级与处理 SLA。  
4. 自动化管理员：维护规则配置、任务调度、告警策略。  

权限模型（首版）：

- `viewer`：只读看板与报告
- `operator`：可上传、可触发任务、可导出
- `admin`：可改配置、可重跑任务、可手动关闭异常

---

## 4. 数据契约与字典

## 4.1 输入文件

### `orders.csv`（订单表）

必填字段：

- `order_id`
- `order_status`（created/paid/shipped/signed/closed/refunded）
- `order_amount`
- `currency`
- `order_time`
- `store_id`
- `channel`

可选字段：

- `buyer_id`
- `sku_count`
- `discount_amount`

### `payments.csv`（支付表）

必填字段：

- `payment_id`
- `order_id`
- `pay_status`（success/failed/refunded/partial_refunded）
- `pay_amount`
- `pay_channel`（wechat/alipay/bank/card）
- `pay_time`

可选字段：

- `refund_amount`
- `refund_time`

### `logistics.csv`（物流表）

必填字段：

- `shipment_id`
- `order_id`
- `logistics_status`（to_ship/in_transit/signed/lost/returned/timeout）
- `ship_time`

可选字段：

- `sign_time`
- `carrier`
- `tracking_no`

## 4.2 统一内部模型 `recon_order`

- `run_id`
- `order_id`
- `order_status`
- `order_amount`
- `pay_status`
- `pay_amount`
- `refund_amount`
- `logistics_status`
- `ship_time`
- `sign_time`
- `channel`
- `store_id`
- `is_data_valid`

## 4.3 异常模型 `recon_exception`

- `exception_id`
- `run_id`
- `order_id`
- `exception_type`
- `risk_level`
- `reason`
- `next_action`
- `priority`
- `status`（open/processing/resolved/rejected）
- `ticket_no`
- `created_at`
- `updated_at`

---

## 5. 规则引擎设计（首批 14 条）

1. `amount_mismatch`：订单金额与支付金额不一致  
2. `paid_but_closed`：支付成功但订单关闭  
3. `shipped_without_pay`：已发货但支付未成功  
4. `signed_without_ship`：签收状态但无发货时间  
5. `refund_without_payment`：有退款但无成功支付记录  
6. `over_refund`：退款金额大于支付金额  
7. `timeout_not_signed`：发货后超过阈值天数未签收  
8. `duplicate_payment`：同订单异常多笔成功支付  
9. `missing_order_record`：支付/物流存在但订单主记录不存在  
10. `missing_payment_record`：订单状态为 paid 但无支付记录  
11. `missing_logistics_record`：订单状态为 shipped/signed 但无物流记录  
12. `invalid_status_transition`：状态跃迁非法  
13. `unknown_channel`：支付渠道不在白名单  
14. `data_quality_error`：关键字段为空或格式非法

规则输出字段：

- `decision`：`auto_pass | exception`
- `exception_type`
- `risk_level`：`low | medium | high`
- `reason`
- `next_action`

---

## 6. AI Agent 设计

## 6.1 输入

- 对账规则输出
- 订单/支付/物流摘要
- 历史同类异常统计（可选）

## 6.2 输出

- `agent_summary`（业务解释）
- `priority`（P1/P2/P3）
- `review_checklist`（运营处理清单）
- `ticket_title`
- `ticket_description`
- `customer_message_draft`（可选）

## 6.3 约束

- 规则引擎决定“是否异常”；Agent 不得覆盖硬规则结论；
- Agent 仅增强解释与动作建议；
- 输出必须结构化（JSON schema 校验）。

---

## 7. RPA 执行设计

## 7.1 执行策略

仅对 `exception` 单据创建工单（首版）：

1. 登录工单系统；
2. 填写工单标题、异常类型、风险级别、订单号、摘要；
3. 提交工单；
4. 抓取 `ticket_no`；
5. 回写数据库。

## 7.2 失败与重试

- 每单重试 3 次；
- 单次超时 30 秒；
- 三次失败写入 `rpa_failed_queue` 并告警；
- 自动截图与 HTML 快照留证。

## 7.3 RPA 兼容要求

- 优先稳定选择器（id/name/css）；
- 页面变更时 selector fallback 链；
- 关键节点强校验（提交成功标识、工单号出现）。

---

## 8. 系统架构

分层：

1. 交互层：上传页面 + 结果页面  
2. 编排层：任务调度、状态流转、重试控制  
3. 决策层：规则引擎 + Agent  
4. 执行层：RPA 工单执行器  
5. 数据层：SQLite/PostgreSQL + 文件存储  

关键服务：

- `upload-service`
- `recon-engine`
- `agent-service`
- `rpa-runner`
- `report-service`

---

## 9. 阶段化开发计划（A -> C）

## 9.1 阶段 A（MVP，2-3 天）

目标：完成“上传 -> 对账 -> 统计 -> 导出”。

### A-1 功能清单

1. 上传 `orders/payments/logistics` 三文件；
2. 字段校验与标准化；
3. 核心规则 8-10 条；
4. 异常明细表；
5. 汇总统计（自动通过率、异常率）；
6. 导出 JSON/CSV。

### A-2 交付物

- 可运行 API/页面；
- 样例数据与模板；
- 单元测试（规则覆盖率 >= 80%）。

### A-3 验收标准

- 1000 条样本可跑通；
- 异常统计正确；
- 导出文件可复盘。

### A-4 工时拆分（参考）

- 数据字典与模板：0.5 天
- 解析与标准化：0.5 天
- 规则引擎：1 天
- 页面与导出：0.5 天
- 测试与修复：0.5 天

---

## 9.2 阶段 B（增强，3-5 天）

目标：完成“异常解释 -> 工单自动化 -> 回写闭环”。

### B-1 功能清单

1. Agent 归因与建议输出；
2. 异常优先级分配；
3. RPA 自动建工单（Mock）；
4. ticket 回写与状态流转；
5. 告警（邮件/IM）。

### B-2 交付物

- 工单执行器；
- 异常队列页；
- ticket 关联报表；
- 失败重试日志。

### B-3 验收标准

- 自动建单成功率 >= 98%（Mock 场景）；
- 回写一致性 100%（异常记录都有 ticket_no 或失败原因）；
- 失败可追踪。

### B-4 工时拆分（参考）

- Agent 输出协议：0.5 天
- 工单执行器：1.5 天
- 队列与状态流转：1 天
- 告警与审计：0.5 天
- 测试与修复：0.5-1 天

---

## 9.3 阶段 C（企业演示版，5-7 天）

目标：完成“调度、恢复、SLA、多配置”。

### C-1 功能清单

1. 定时调度（小时/天）；
2. 断点续跑（run checkpoint）；
3. 多店铺/多平台配置；
4. SLA 统计（首次响应、解决时长）；
5. 权限分级与审计增强；
6. 演示脚本与录屏材料。

### C-2 交付物

- 调度控制台；
- SLA 面板；
- 多租户配置文件；
- 发布说明与回滚方案。

### C-3 验收标准

- 连续 24h 稳定运行；
- 失败任务可恢复；
- 多配置切换正确；
- 演示脚本 15 分钟可完整走完。

### C-4 工时拆分（参考）

- 调度与恢复：2 天
- 配置中心：1 天
- SLA 与告警：1.5 天
- 权限与审计：1 天
- 集成测试与演示封装：1-1.5 天

---

## 10. 数据库设计（最小可用）

表清单：

1. `runs`：运行批次
2. `recon_results`：对账结果
3. `exceptions`：异常队列
4. `tickets`：工单回写
5. `run_logs`：步骤日志
6. `alerts`：告警记录

索引建议：

- `recon_results(order_id, run_id)`
- `exceptions(status, priority, created_at)`
- `tickets(ticket_no)`

---

## 11. 接口设计（核心）

1. `POST /upload/recon`  
输入：3个文件 + 可选配置  
输出：`run_id` + 统计摘要

2. `GET /recon/{run_id}/summary`  
输出：分布、耗时、异常率

3. `GET /recon/{run_id}/exceptions`  
输出：异常明细列表（分页）

4. `POST /recon/{run_id}/dispatch-tickets`  
行为：触发 RPA 自动建单

5. `GET /tickets/{run_id}`  
输出：工单回写结果

6. `GET /recon/{run_id}/export?type=csv|json`  
输出：下载文件

---

## 12. 测试计划

## 12.1 测试类型

1. 单元测试：规则函数、解析函数、状态机
2. 集成测试：上传到结果链路
3. E2E 测试：上传 -> 建单 -> 回写 -> 报表
4. 稳定性测试：1000/5000 条压测

## 12.2 测试数据集

- 正常订单：70%
- 轻微异常：20%
- 高风险异常：10%

异常覆盖要求：14 条规则全部命中至少 10 条。

---

## 13. 监控与运维

1. run 成功率
2. 异常率
3. 工单创建成功率
4. 平均处理耗时
5. 重试次数分布

告警触发：

- run 失败率 > 5%
- 工单失败连续 > 10 单
- 处理时延超阈值

---

## 14. 风险与应对

1. 源数据字段频繁变更  
应对：字段映射模板 + 上传前校验 + 版本化数据契约

2. RPA 页面选择器不稳定  
应对：selector fallback + 自动截图 + 失败队列

3. Agent 解释不稳定  
应对：固定输出 schema + 关键字段兜底模板

4. 批量任务耗时过长  
应对：分片处理 + 并发控制 + 异步队列

5. 统计口径不一致  
应对：指标定义写入文档并在代码统一函数计算

---

## 15. 简历成果指标模板

- 单批 1000+ 订单三方对账自动化执行，自动通过率 `xx%`；
- 异常识别准确率 `xx%`，人工排查时间下降 `xx%`；
- 工单自动创建成功率 `xx%`，平均响应时长缩短 `xx%`；
- 构建审计日志与运营看板，实现对账流程可追溯、可复盘。

