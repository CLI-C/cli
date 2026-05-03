# RPA + AI Ecommerce Reconciliation and Ticketing Platform

> End-to-end demo ready | `38` tests passing | Supports `Rule-Based` and `LLM Function Calling` modes

This project is an AI application demo for ecommerce operations automation:

- Upload and reconcile `orders/payments/logistics` triplets.
- Detect risky exceptions with deterministic rules.
- Dispatch structured tickets with retry, alerting, and failure persistence.
- Use DeepSeek function calling for ticket drafting with safe fallback.

## Demo Screenshots

> Place screenshots in `docs/assets/` with the exact filenames from `docs/assets/README.md`.

![Upload and reconcile](/F:/RPA/docs/assets/01-reconcile-upload.png)
![Reconciliation results](/F:/RPA/docs/assets/02-reconcile-results.png)
![Ticket dispatch](/F:/RPA/docs/assets/03-ticket-dispatch.png)
![LLM mode JSON proof](/F:/RPA/docs/assets/04-llm-agent-mode-json.png)
![Smoke output](/F:/RPA/docs/assets/05-smoke-output.png)

## Progress
| Stage | Status | Notes |
|------|------|------|
| A: Upload -> Reconcile -> Summary Export | Done | `ingest.py`, `reconcile.py`, exception distributions |
| B-1: Agent Advice + Ticket Dispatch | Done | `agent.py`, `ticketing.py`, `recon_server.py` |
| B-2: Retry Queue + Alert Log | Done | `retry_queue.py`, `alert_log.py`, `/alerts`, `/failed-orders` |
| C: Scheduler / SLA / Multi-tenant | Planned | Next iteration |

## Key Modules
- `services/recon/retry_queue.py`: generic retry orchestration (max 3 retries, exponential backoff, timeout guard, failed queue persistence)
- `services/recon/alert_log.py`: JSONL alert logging with thresholds (failure rate, consecutive failures, processing latency)
- `services/api/recon_server.py`: unified web entry for reconcile + dispatch + alert/failed-order inspection
- `services/llm/deepseek_client.py`: DeepSeek chat-completions + function-calling client with strict validation

## Architecture

```mermaid
flowchart LR
    U["User (Web UI / Smoke Command)"] --> S["Recon Server (services.api.recon_server)"]
    S --> I["CSV Ingestion (orders/payments/logistics)"]
    I --> R["Rule Reconciliation Engine"]
    R --> X{"Exception?"}
    X -- "No" --> A["auto_pass"]
    X -- "Yes" --> Q["Retry Queue"]
    Q --> T["Ticket Dispatch"]
    T --> M{"LLM Enabled?"}
    M -- "Yes" --> D["DeepSeek Function Calling"]
    M -- "No / Failed" --> F["Rule Fallback Advice"]
    D --> O["Ticket JSON Output"]
    F --> O
    O --> L["Alert Log + Failed Queue + Runtime Endpoints"]
```
## Project Structure

```text
F:\RPA
  docs/
  data/
  services/
    api/
    rules/
    synthetic/
  tests/
```

## 1) Install Dependencies

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## 1.1) Run with Docker (Optional)

Build and start:

```powershell
docker compose up --build
```

Open:

`http://127.0.0.1:8030/`

Stop:

```powershell
docker compose down
```

## 2) Generate Synthetic Dataset

```powershell
python -m services.synthetic.generate_dataset --count 120 --seed 42
```

Output will be created under `data/synthetic/batch_YYYYMMDD_HHMMSS/` with:

- `suppliers.csv`
- `purchase_orders.csv`
- `invoices.csv`
- `emails.csv`
- `ground_truth.csv`
- `summary.json`
- `invoice_docs/*.txt`

## 2.1) Build Inbox Batch for Yingdao

```powershell
python -m services.synthetic.build_inbox_batch --dataset-dir data/synthetic/batch_YYYYMMDD_HHMMSS
```

Output will be created under `data/inbox/batch_YYYYMMDD_HHMMSS_inbox/` with:

- `mail_00001_SAMPLE-xxxxx/metadata.json`
- `mail_00001_SAMPLE-xxxxx/body.txt`
- `mail_00001_SAMPLE-xxxxx/attachments/*`
- `mail_index.csv`
- `summary.json`

## 3) Start API for RPA Integration

Option A (no extra dependency, recommended first):

```powershell
python -m services.api.local_server
```

Option B (FastAPI, when dependencies are available):

```powershell
uvicorn services.api.main:app --reload --port 8000
```

Useful endpoints:

- `GET /health`
- `GET /metrics`
- `GET /exceptions?status=open&limit=100`
- `POST /evaluate`
- `POST /evaluate_with_agent`

## 4) Run Rule Engine Tests

```powershell
python -m unittest discover -s tests -p "test_*.py"
```

## 5) Replay and Score a Synthetic Batch

```powershell
python -m services.rules.evaluate_batch --dataset-dir data/synthetic/batch_YYYYMMDD_HHMMSS
```

This prints decision accuracy and exception-type accuracy against `ground_truth.csv`.

## 6) Open Mock ERP Page

Static file path:

`F:\RPA\mock_erp\index.html`

Recommended local URL:

```powershell
python -m http.server 8877
```

Then open:

`http://127.0.0.1:8877/mock_erp/index.html`

## 7) Run Phase-3 Inbox Processing (with SQLite logs)

```powershell
python -m services.pipeline.process_inbox_batch `
  --dataset-dir data/synthetic/batch_YYYYMMDD_HHMMSS `
  --inbox-dir data/inbox/batch_YYYYMMDD_HHMMSS_inbox
```

Outputs:

- `data/processed/run_xxx/run_summary.json`
- `data/processed/run_logs.db`
- `data/exception/run_xxx/*.json`

## 7.1) Quick Smoke Run (top N)

```powershell
python -m services.pipeline.smoke_run `
  --dataset-dir data/synthetic/batch_YYYYMMDD_HHMMSS `
  --inbox-dir data/inbox/batch_YYYYMMDD_HHMMSS_inbox `
  --top-n 5
```

## 8) Export Exception Queue

```powershell
python -m services.runtime.export_exception_queue --status open
```

## 9) Build Dashboard

```powershell
python -m dashboards.build_dashboard
```

Output:

- `dashboards/ap_dashboard.html`

## 10) Yingdao Node-by-Node Setup

- [Yingdao_Node_Config_v1.md](F:/RPA/docs/Yingdao_Node_Config_v1.md)
- [evaluate_with_agent_template.json](F:/RPA/ydrpa_flows/payload_templates/evaluate_with_agent_template.json)

## 11) Upload Invoice Files and Analyze (New)

Start upload analyzer:

```powershell
START_UPLOAD_ANALYZER.cmd
```

Open:

`http://127.0.0.1:8020/`

Supported upload formats:

- `.txt` single invoice file (key-value style, e.g. `InvoiceNo: ...`)
- `.csv` batch invoice file (columns compatible with `invoices.csv`)

Output:

- analysis JSON saved to `data/processed/upload_analysis_YYYYMMDD_HHMMSS.json`

## 12) Ecommerce Recon Stage A/B (New)

Start:

```powershell
START_RECON_STAGE_A.cmd
```

Open:

`http://127.0.0.1:8030/`

Step 1 upload exactly 3 files:

- `orders.csv`
- `payments.csv`
- `logistics.csv`

Sample files:

- `data/recon_samples/orders.csv`
- `data/recon_samples/payments.csv`
- `data/recon_samples/logistics.csv`

Output:

- `data/processed/recon_YYYYMMDD_HHMMSS.json`
- `data/processed/recon_latest.json`

Step 2 click `Dispatch Exception Tickets` on the same page to generate mock tickets:

- `data/processed/recon_tickets_YYYYMMDD_HHMMSS.json`
- `data/processed/recon_latest_tickets.json`

## 12.1) Automated Demo Smoke Test

Run the complete upload -> reconcile -> dispatch flow without opening the browser:

```powershell
RUN_RECON_DEMO_SMOKE.cmd
```

Expected summary:

- `total_orders`: 4
- `decision_distribution`: 1 auto pass, 3 exceptions
- `ticket_total`: 3
- `failed_total`: 0

## 12.2) DeepSeek LLM Function Calling Integration

This project supports two ticketing modes:

- `rule_based`: deterministic fallback mode
- `llm_function_calling`: DeepSeek tool-calling mode with safe fallback

### 1) Configure `.env`

Create a local `.env` (ignored by git) based on `.env.example`:

```env
DEEPSEEK_ENABLE_LLM=1
DEEPSEEK_API_KEY=sk-your-deepseek-api-key
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-v4-flash
DEEPSEEK_TIMEOUT_SECONDS=15
DEEPSEEK_ENABLE_CRITIC=0
```

### 2) Run LLM smoke test

```powershell
RUN_RECON_LLM_SMOKE.cmd
```

### 3) Verify runtime behavior

The smoke output and `data/processed/recon_latest_tickets.json` expose:

- `agent_mode`
- `first_ticket_source` / `agent_source`
- `first_ticket_fallback_reason` / `fallback_reason`
- `agent_trace` (planner -> executor -> critic stage trace)

Set `DEEPSEEK_ENABLE_CRITIC=1` to enable LLM critic stage; otherwise critic uses deterministic local review.

If network/API is blocked, the system automatically falls back to rules and records the exact reason.

### 4) Runtime config endpoint

You can inspect current LLM runtime settings:

```text
GET /runtime-config
```

Returns:

- `deepseek_enabled`
- `deepseek_model`
- `deepseek_base_url`
- `server_time`

## 12.3) Interview Talking Points (Practical Version)

- We separate **decisioning** and **language generation**:
  - Reconciliation decision is deterministic and auditable.
  - LLM is used for structured ticket drafting via function calling.
- We built a **safe fallback**:
  - If model call fails, dispatch still succeeds in `rule_fallback` mode.
  - Failure reason is written into output JSON for observability.
- We keep the project **demo-friendly and production-minded**:
  - One-command smoke test for full flow validation.
  - Retry queue + alert log + failure persistence for ops visibility.

## 12.4) GitHub Demo Screenshot Slots

Recommended screenshots for repository showcase:

1. Upload + reconcile page
2. Exception table
3. Ticket dispatch results
4. `recon_latest_tickets.json` showing `agent_mode/agent_source/fallback_reason`
5. Smoke command output in terminal

Place screenshots under `docs/assets/`:

```text
docs/assets/
  01-reconcile-upload.png
  02-reconcile-results.png
  03-ticket-dispatch.png
  04-llm-agent-mode-json.png
  05-smoke-output.png
```

## 12.5) 5-Minute Demo Script

Use this script when introducing the project in interviews:

- [Interview_Demo_Script_5min.md](F:/RPA/docs/Interview_Demo_Script_5min.md)

## 12.6) Screenshot Capture Pack

For GitHub showcase screenshots:

- Start capture mode: `START_SHOWCASE_CAPTURE.cmd`
- Follow guide: [docs/assets/README.md](F:/RPA/docs/assets/README.md)

## Example API Request Body

```json
{
  "invoice": {
    "invoice_no": "INV2026000001",
    "supplier_id": "SUP0001",
    "supplier_name": "SAMPLE Supplier 001",
    "supplier_tax_id": "123456789012345",
    "po_no": "PO2026000001",
    "total_amount": 1000,
    "tax_amount": 130,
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
      "total_amount": 1000,
      "currency": "CNY",
      "status": "open"
    }
  ],
  "historical_invoice_keys": []
}
```

## Example `evaluate_with_agent` Response Fields

- `decision`
- `risk_level`
- `exception_type`
- `next_action`
- `agent_summary`
- `supplier_email_subject`
- `supplier_email_body`
- `review_checklist`

