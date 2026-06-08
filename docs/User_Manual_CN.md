# 电商订单对账与 Selenium RPA 工单自动化系统使用说明书

## 1. 项目定位

本项目是一个面向求职展示的 `LLM Agent + Selenium RPA + 电商对账自动化` 项目。

它模拟企业运营/财务场景中的订单对账流程：系统接收订单、支付、物流三方数据，自动识别异常订单，由 Agent 生成异常工单内容，再通过 Selenium RPA 自动登录 Mock 工单系统、填写表单、提交工单，并把外部工单号、执行耗时、截图和 RPA Trace 回写到主工作台。

更准确的项目名称可以写为：

```text
基于 LLM Agent + Selenium RPA 的电商订单对账与异常工单自动化系统
```

## 2. 当前完成度

当前项目已经不是单纯的“页面展示”或“规则对账 Demo”，而是具备完整闭环的自动化项目。

已完成能力：

- 订单、支付、物流三份 CSV 上传。
- 三方数据自动对账。
- 订单状态、支付金额、物流状态异常识别。
- 异常类型、风险等级、原因说明自动生成。
- Agent 生成异常工单内容。
- 支持 DeepSeek LLM Function Calling，失败时自动规则兜底。
- 工单生成过程包含 Agent Trace。
- Mock 工单系统包含登录页、工单录入页、工单列表页。
- Selenium RPA 自动登录 Mock 工单系统。
- Selenium RPA 自动填写订单号、异常类型、优先级、标题、处理说明等字段。
- Selenium RPA 自动提交工单并抓取外部工单号。
- RPA 结果回写主系统。
- 保存 RPA 执行截图。
- 保存 JSON 运行产物。
- 前端展示对账结果、Agent 工单结果、RPA 执行结果。
- 单元测试覆盖核心逻辑，目前测试数量为 41 个。

目前仍属于模拟企业场景，不是生产系统。它适合作为应届生/实习生求职项目展示，重点体现 AI 应用开发、RPA 自动化、Python 工程化和端到端流程设计能力。

## 3. 系统架构

```mermaid
flowchart LR
    A["CSV 上传<br/>orders/payments/logistics"] --> B["数据解析与字段校验"]
    B --> C["规则对账引擎"]
    C --> D["异常订单识别"]
    D --> E["LLM Agent / 规则兜底"]
    E --> F["异常工单生成"]
    F --> G["Selenium RPA 执行器"]
    G --> H["Mock 工单系统"]
    H --> I["外部工单号 / 截图 / Trace 回写"]
    I --> J["主工作台展示"]
```

核心链路：

```text
上传 CSV -> 自动对账 -> Agent 生成工单 -> Selenium RPA 填表提交 -> 回写外部工单号和截图
```

## 4. 主要模块说明

### 主工作台

访问地址：

```text
http://127.0.0.1:8030/
```

主工作台负责：

- 上传三份 CSV。
- 展示订单总数、自动通过数、异常订单数、自动化通过率。
- 展示对账结果。
- 生成 Agent 异常工单。
- 触发 Selenium RPA 自动录入。
- 展示 RPA 执行结果、外部工单号、截图链接和 Trace。

核心代码：

```text
services/api/recon_server.py
```

### 对账引擎

核心代码：

```text
services/recon/reconcile.py
services/recon/ingest.py
services/recon/models.py
```

当前支持的异常类型包括：

- `amount_mismatch`：订单金额与支付金额不一致。
- `paid_but_closed`：支付成功但订单关闭。
- `missing_payment_record`：缺少支付记录。
- `missing_logistics_record`：缺少物流记录。
- `over_refund`：退款金额异常。
- `signed_without_pay`：已签收但未支付成功。
- `timeout_not_signed`：物流超时未签收。

### Agent 工单生成模块

核心代码：

```text
services/recon/agent.py
services/recon/ticketing.py
```

Agent 负责：

- 根据异常类型生成工单标题。
- 生成处理说明。
- 判断优先级。
- 生成处理 checklist。
- 记录 Agent Trace。
- 在 LLM 失败时自动走规则兜底。

Agent Trace 示例：

```text
agent:成功
planner:成功
executor:成功
critic:兜底
```

如果未开启 LLM，则使用规则模式：

```text
agent_mode = rule_based
```

如果开启 DeepSeek，则使用：

```text
agent_mode = llm_function_calling
```

### Selenium RPA 执行器

核心代码：

```text
services/rpa/ticket_submitter.py
```

RPA 执行器负责：

- 打开 Mock 工单系统。
- 输入用户名和密码。
- 进入新建工单页面。
- 自动填写工单字段。
- 点击提交。
- 抓取提交成功后的外部工单号。
- 保存截图。
- 返回执行状态和 Trace。

RPA Trace 示例：

```text
open_form: 打开 Mock 工单录入页
fill_form: 完成工单字段录入
submit_form: 提交成功并抓取外部工单号
```

### Mock 工单系统

访问地址：

```text
http://127.0.0.1:8030/mock-ticket/login
```

默认登录信息：

```text
用户名：ops_user
密码：P@ssw0rd
```

页面包括：

- 登录页：`/mock-ticket/login`
- 新建工单页：`/mock-ticket/new`
- 工单列表页：`/mock-ticket/list`

Mock 系统不是直接 API 写入，而是让 Selenium 像真人一样操作页面，所以它是 RPA 演示中的关键证据。

## 5. 环境准备

推荐环境：

```text
Windows
Python 3.12
Google Chrome
ChromeDriver
```

安装依赖：

```powershell
cd F:\RPA
.\scripts\python.cmd -m pip install -r requirements.txt
```

当前主要依赖：

```text
fastapi
uvicorn
pydantic
selenium
```

## 6. RPA 配置

本地配置文件：

```text
F:\RPA\.env
```

示例配置见：

```text
F:\RPA\.env.example
```

关键配置：

```env
RPA_BROWSER=chrome
RPA_HEADLESS=0
RPA_USE_SELENIUM_MANAGER=0
CHROMEDRIVER_PATH=C:\Users\cli\.cache\selenium\chromedriver\win64\147.0.7727.117\chromedriver.exe
MOCK_TICKET_BASE_URL=http://127.0.0.1:8030/mock-ticket
MOCK_TICKET_USERNAME=ops_user
MOCK_TICKET_PASSWORD=P@ssw0rd
```

说明：

- `RPA_HEADLESS=0` 表示执行 RPA 时打开真实 Chrome 窗口，更适合演示。
- 如果设置为 `1`，就是无头模式，但部分 Windows 环境下 Chrome headless 可能会因为 `DevToolsActivePort` 报错而崩溃。
- `CHROMEDRIVER_PATH` 必须指向本机真实存在的 `chromedriver.exe`。
- `.env` 不应该提交到 GitHub。

如果你本地有自己的 ChromeDriver，把路径改成你的实际路径即可：

```env
CHROMEDRIVER_PATH=D:\tools\chromedriver.exe
```

## 7. 启动项目

方式一：双击启动脚本

```text
START_RECON_STAGE_A.cmd
```

方式二：命令行启动

```powershell
cd F:\RPA
.\scripts\python.cmd -m services.api.recon_server
```

启动成功后访问：

```text
http://127.0.0.1:8030/
```

如果端口被占用，可以先查端口：

```powershell
netstat -ano | findstr ":8030"
```

结束指定进程：

```powershell
Stop-Process -Id <PID>
```

## 8. 标准演示流程

### 步骤 1：打开主工作台

浏览器访问：

```text
http://127.0.0.1:8030/
```

页面会看到：

- 订单总数
- 自动通过
- 异常订单
- 自动化通过率
- 业务操作区
- 对账结果
- 异常工单结果
- RPA 执行结果

### 步骤 2：上传三份 CSV

示例数据目录：

```text
F:\RPA\data\recon_samples
```

需要上传三份文件：

```text
orders.csv
payments.csv
logistics.csv
```

点击：

```text
开始对账
```

系统会生成对账结果，并在页面展示异常订单。

### 步骤 3：生成 Agent 异常工单

点击：

```text
生成异常工单
```

系统会：

- 找出异常订单。
- 生成内部工单号。
- 生成优先级。
- 生成异常说明。
- 生成 Agent Trace。

### 步骤 4：执行 Selenium RPA 录入

点击：

```text
执行 RPA 录入
```

系统会自动：

- 打开 Chrome。
- 登录 Mock 工单系统。
- 填写异常工单表单。
- 点击提交。
- 抓取外部工单号。
- 保存执行截图。
- 回写主工作台。

成功后页面会显示：

```text
RPA 状态：成功
Mock 系统工单号：RPA-YYYYMMDD-XXXXXX
截图：查看截图
RPA Trace：open_form -> fill_form -> submit_form
```

### 步骤 5：查看 Mock 工单系统

访问：

```text
http://127.0.0.1:8030/mock-ticket/login
```

登录：

```text
ops_user / P@ssw0rd
```

进入工单列表，可以看到 Selenium 自动提交的工单。

## 9. 命令行一键演示

如果不想手动上传，可以运行 smoke 流程：

```powershell
cd F:\RPA
.\RUN_RECON_DEMO_SMOKE.cmd --port 8030
```

这个脚本会自动：

- 上传示例 CSV。
- 执行对账。
- 生成异常工单。
- 输出 JSON 摘要。

注意：该脚本不执行 Selenium RPA。RPA 需要在页面点击 `执行 RPA 录入`，或者直接请求接口：

```powershell
Invoke-WebRequest -UseBasicParsing -Method Post http://127.0.0.1:8030/rpa-submit
```

## 10. 运行产物

对账报告：

```text
data/processed/recon_latest.json
```

Agent 工单结果：

```text
data/processed/recon_latest_tickets.json
```

RPA 执行结果：

```text
data/processed/recon_latest_rpa.json
```

Mock 工单系统数据：

```text
data/processed/mock_ticket_store.json
```

RPA 截图：

```text
data/processed/rpa_screenshots/
```

日志：

```text
data/logs/
logs/
```

## 11. 主要接口

主页面：

```text
GET /
```

执行对账：

```text
POST /reconcile
```

生成 Agent 工单：

```text
POST /dispatch
```

执行 Selenium RPA：

```text
POST /rpa-submit
```

查看最新对账 JSON：

```text
GET /last-report
```

查看最新工单 JSON：

```text
GET /last-tickets
```

查看最新 RPA JSON：

```text
GET /last-rpa
```

Mock 工单系统登录页：

```text
GET /mock-ticket/login
```

Mock 工单录入页：

```text
GET /mock-ticket/new
```

Mock 工单列表页：

```text
GET /mock-ticket/list
```

## 12. 常见问题

### 页面打不开

检查服务是否启动：

```powershell
netstat -ano | findstr ":8030"
```

如果没有 `LISTENING`，重新启动：

```powershell
cd F:\RPA
.\scripts\python.cmd -m services.api.recon_server
```

### Selenium 未安装

执行：

```powershell
cd F:\RPA
.\scripts\python.cmd -m pip install -r requirements.txt
```

### ChromeDriver 未配置

检查 `.env`：

```env
CHROMEDRIVER_PATH=你的 chromedriver.exe 路径
```

确认文件存在：

```powershell
Test-Path "C:\path\to\chromedriver.exe"
```

### Chrome headless 崩溃

如果出现类似：

```text
DevToolsActivePort file doesn't exist
Chrome failed to start: crashed
```

把 `.env` 设置为：

```env
RPA_HEADLESS=0
```

这样会打开真实浏览器窗口执行 RPA，更适合演示。

### DeepSeek API 报错

如果 API Key 无效、网络不可用或 LLM 调用失败，系统会自动走规则兜底，不影响工单生成和 RPA 执行。

面试时可以这样解释：

```text
LLM 是增强模块，不是强依赖。为了保证自动化流程稳定性，我设计了规则兜底和 Trace 记录。
```

## 13. 面试讲解口径

可以这样介绍项目：

```text
这个项目模拟电商运营中的订单、支付、物流三方对账场景。
系统通过规则引擎识别异常订单，再由 Agent 生成异常工单内容。
之后 Selenium RPA 会自动登录 Mock 工单系统，填写表单并提交工单，
最后把外部工单号、执行耗时、截图和 Trace 回写到主工作台。
```

重点关键词：

```text
LLM Agent
Function Calling
Selenium RPA
规则引擎
异常工单
三方对账
Agent Trace
RPA Trace
失败兜底
执行截图
端到端自动化
```

如果面试官问“这是真 RPA 吗”，可以回答：

```text
是的。项目里不是只生成 JSON，而是通过 Selenium 控制浏览器，
真实打开 Mock 工单系统，完成登录、填表、提交、抓取工单号和截图保存。
Mock 系统是我为了模拟企业业务系统搭建的，方便展示完整 RPA 闭环。
```

如果面试官问“为什么不用真实企业系统”，可以回答：

```text
真实系统涉及权限和数据安全，所以我用 Mock 工单系统还原业务系统的关键交互。
这样可以展示 RPA 的页面操作、选择器设计、异常处理、结果回写和截图审计能力。
```

## 14. 简历项目描述建议

简历中可以写：

```text
基于 LLM Agent + Selenium RPA 的电商订单对账与异常工单自动化系统
技术栈：Python / Selenium / LLM Agent / Function Calling / CSV 数据处理 / HTML / HTTP Server

设计并实现电商订单、支付、物流三方对账自动化系统，支持上传多源 CSV 数据并自动识别金额不一致、支付成功但订单关闭等异常场景。基于 Agent 生成异常工单标题、优先级、处理说明及 Trace，并接入 Selenium RPA 自动登录 Mock 工单系统、填写表单、提交工单、抓取外部工单号和保存执行截图，形成“数据对账 -> Agent 工单生成 -> RPA 自动录入 -> 结果回写”的端到端自动化闭环。
```

