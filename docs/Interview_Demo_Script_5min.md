# Interview Demo Script (5 Minutes)

## 0:00 - 0:30 | Project positioning

This is an `LLM Agent + RPA` style ecommerce reconciliation demo.
It ingests `orders/payments/logistics`, runs deterministic checks, and dispatches structured exception tickets.

## 0:30 - 1:30 | Live flow overview

1. Open `http://127.0.0.1:8030/`.
2. Upload `orders.csv`, `payments.csv`, `logistics.csv`.
3. Click `Run Reconciliation`.
4. Show summary: total orders, auto pass, exceptions.
5. Click `Dispatch Exception Tickets`.
6. Show ticket table and JSON outputs.

## 1:30 - 2:30 | LLM and fallback behavior

1. Open `/runtime-config` endpoint and show `deepseek_enabled`, model, base URL.
2. Run LLM smoke command:
   - `RUN_RECON_LLM_SMOKE.cmd`
3. Show output fields:
   - `agent_mode`
   - `first_ticket_source`
   - `first_ticket_fallback_reason` (if network/API is blocked)

Key point:
Decision logic is deterministic; LLM is used for ticket drafting. If LLM fails, dispatch still succeeds.

## 2:30 - 3:30 | Engineering reliability points

- Retry queue with exponential backoff.
- Failed queue persistence for unresolved dispatches.
- Structured JSONL alert logs with thresholds.
- One-command smoke test for end-to-end regression checks.

## 3:30 - 4:30 | Code structure highlights

- `services/recon/reconcile.py`: exception detection rules.
- `services/recon/ticketing.py`: ticket assembly and metadata.
- `services/recon/agent.py`: DeepSeek function-calling + rule fallback.
- `services/llm/deepseek_client.py`: OpenAI-compatible chat-completions tool call client.
- `services/api/recon_server.py`: UI + endpoints + run artifact export.

## 4:30 - 5:00 | Close

What this proves:

1. I can ship a complete AI application loop, not just model calls.
2. I design for reliability and observability under real network uncertainty.
3. I can turn a demo into reproducible engineering artifacts (tests, smoke, docs, Docker).

## Fast Q&A prompts

- Why not let LLM decide exceptions?
  - Because exception decisions require stable, auditable logic; rules are deterministic.
- Why use function calling?
  - It enforces a schema contract and reduces free-form output instability.
- How do you handle model/network issues?
  - Automatic rule fallback + explicit fallback reason in output JSON.
