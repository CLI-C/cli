# GitHub Showcase Checklist

This checklist helps convert the project into a portfolio-ready repository for AI application roles.

## 1) Repository Basics

- Project title clearly states `LLM Agent + RPA + Function Calling`.
- `README.md` includes quick start, smoke commands, and expected outputs.
- `.env.example` exists and no real secret is committed.

## 2) Must-Have Demo Proof

- Run `RUN_RECON_DEMO_SMOKE.cmd` and keep output screenshot.
- Run `RUN_RECON_LLM_SMOKE.cmd` and keep output screenshot.
- Confirm `data/processed/recon_latest_tickets.json` contains:
  - `agent_mode`
  - `agent_source`
  - `fallback_reason` (only when fallback happens)

## 3) Screenshot Set (Suggested)

Store under `docs/assets/`:

- `01-reconcile-upload.png`
- `02-reconcile-results.png`
- `03-ticket-dispatch.png`
- `04-llm-agent-mode-json.png`
- `05-smoke-output.png`

## 4) Resume-Aligned Story

Use this one-liner in README intro or profile summary:

`Built an LLM-driven reconciliation assistant that uses function calling for ticket drafting and deterministic fallback for reliability.`

## 5) Pre-Publish Quick Validation

```powershell
.\scripts\python.cmd -m unittest discover -s tests -p "test_*.py"
RUN_RECON_DEMO_SMOKE.cmd
RUN_RECON_LLM_SMOKE.cmd
```

Expected:

- All tests pass.
- Demo smoke returns `total_orders=4`, `ticket_total=3`, `failed_total=0`.
- LLM smoke shows `agent_mode=llm_function_calling` and clear source/fallback info.
