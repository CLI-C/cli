# 影刀执行手册（Phase 3）

## 1. 目标

将影刀流程做成可复跑、可审计的企业级批处理：  
读取 `inbox` 批次 -> 调用 `evaluate_with_agent` -> 自动入账或异常分流 -> 日志与异常队列落库 -> 输出 dashboard。

## 2. 前置数据准备

1. 生成测试集：
   `python -m services.synthetic.generate_dataset --count 120 --seed 42`
2. 构建 inbox：
   `python -m services.synthetic.build_inbox_batch --dataset-dir data/synthetic/batch_xxx`
3. 处理批次：
   `python -m services.pipeline.process_inbox_batch --dataset-dir data/synthetic/batch_xxx --inbox-dir data/inbox/batch_xxx_inbox`

## 3. 影刀流程节点建议

1. `读取批次目录节点`
   读取 `data/inbox/batch_xxx_inbox/mail_*`。

2. `读取邮件元数据节点`
   打开 `metadata.json`，获取 `sample_id`。

3. `查找单据数据节点`
   从 `data/synthetic/batch_xxx/invoices.csv` 根据 `sample_id` 获取字段。

4. `组装请求体节点`
   构造 `invoice + suppliers + purchase_orders + historical_invoice_keys + agent_options`。

5. `调用决策接口节点`
   调 `POST /evaluate_with_agent`。

6. `结果分流节点`
   - `decision=auto_post` -> 进入 ERP 录入。
   - `decision=manual_review/reject` -> 写异常并发送通知。

7. `ERP录入节点`
   根据 [Mock_ERP_Field_Mapping.md](F:/RPA/docs/Mock_ERP_Field_Mapping.md) 填字段并提交。

8. `写运行日志节点`
   写 `sample_id / decision / exception_type / posting_doc_no / timestamp`。

9. `批次结束节点`
   拉取 `GET /metrics`，保存指标快照。

## 4. 稳定性建议

1. 所有 UI 选择器优先使用 `id`。
2. HTTP 调用设置重试（建议 3 次）和超时（建议 15s）。
3. 关键节点失败写入 `data/exception`，不要中断整批。
4. 每处理 1 条就落地日志，避免批量失败后无审计记录。

## 5. 运维命令

1. 导出异常队列：  
   `python -m services.runtime.export_exception_queue --status open`
2. 生成 dashboard：  
   `python -m dashboards.build_dashboard`

