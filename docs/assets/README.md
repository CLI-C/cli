# Screenshot Capture Guide

This folder stores showcase screenshots for GitHub and resume linking.

## Target Files

Use these exact names:

1. `01-reconcile-upload.png`
2. `02-reconcile-results.png`
3. `03-ticket-dispatch.png`
4. `04-llm-agent-mode-json.png`
5. `05-smoke-output.png`

## Capture Steps

### 1) Start the app

```powershell
START_RECON_STAGE_A.cmd
```

Open `http://127.0.0.1:8030/`.

### 2) Upload and reconcile

Upload:

- `data/recon_samples/orders.csv`
- `data/recon_samples/payments.csv`
- `data/recon_samples/logistics.csv`

Click `Run Reconciliation` and capture:

- `01-reconcile-upload.png` (before click)
- `02-reconcile-results.png` (after result table appears)

### 3) Dispatch tickets

Click `Dispatch Exception Tickets` and capture:

- `03-ticket-dispatch.png`

### 4) Capture JSON proof

Open `http://127.0.0.1:8030/last-tickets` and capture:

- `04-llm-agent-mode-json.png`

Make sure this image includes:

- `agent_mode`
- `agent_source`
- `fallback_reason` (if present)

### 5) Capture smoke command

Run:

```powershell
RUN_RECON_DEMO_SMOKE.cmd
```

Capture terminal output as:

- `05-smoke-output.png`

## Optional LLM Proof

If you want LLM mode proof in screenshots:

```powershell
RUN_RECON_LLM_SMOKE.cmd
```

Then capture output with `agent_mode=llm_function_calling`.

## Suggested Caption Snippets

- `Upload + reconcile flow with live exception detection`
- `Automated exception ticket dispatch with structured output`
- `Runtime mode visibility (rule-based vs llm-function-calling)`
