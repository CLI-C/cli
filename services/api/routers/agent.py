"""Agent API routes: autonomous execution and chat."""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from services.core.config import deepseek as ds_cfg
from services.core.logging import get_logger

log = get_logger("api.agent")
router = APIRouter()


@router.post("/api/agent")
async def api_agent(request: Request):
    """Run the Agent to autonomously process a goal."""
    from services.agent.core import Agent
    from services.agent.tools import create_default_registry
    from services.llm.deepseek_client import DeepSeekClient

    body = await request.json()
    goal = body.get("goal", "分析对账报告中的异常订单并提供建议")

    if not ds_cfg.enabled:
        return JSONResponse({"error": "LLM is disabled. Set DEEPSEEK_ENABLE_LLM=1"}, status_code=400)

    try:
        llm = DeepSeekClient.from_env()
        registry = create_default_registry()
        agent = Agent(llm=llm, tools=registry, max_steps=10)
        result = agent.run(goal)

        return JSONResponse({
            "goal": result.goal,
            "answer": result.answer,
            "steps": [
                {
                    "step": s.step_number,
                    "thought": s.thought,
                    "tool": s.tool_name,
                    "input": s.tool_input,
                    "observation": s.observation[:500],
                    "status": s.status,
                    "duration_ms": s.duration_ms,
                }
                for s in result.steps
            ],
            "total_steps": result.total_steps,
            "duration_ms": result.total_duration_ms,
            "status": result.status,
        })
    except Exception as e:
        log.error(f"Agent failed: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


@router.post("/api/agent/chat")
async def api_agent_chat(request: Request):
    """Chat with the Agent. Returns response with step-by-step trace."""
    from services.agent.core import Agent
    from services.agent.tools import create_default_registry
    from services.llm.deepseek_client import DeepSeekClient

    body = await request.json()
    message = body.get("message", "")
    history = body.get("history", [])

    if not ds_cfg.enabled:
        return JSONResponse({"error": "LLM is disabled"}, status_code=400)

    try:
        llm = DeepSeekClient.from_env()
        registry = create_default_registry()
        agent = Agent(llm=llm, tools=registry, max_steps=8)

        goal_parts = []
        for h in history[-4:]:
            role = h.get("role", "user")
            content = h.get("content", "")
            goal_parts.append(f"{role}: {content}")
        goal_parts.append(f"user: {message}")
        goal = "\n".join(goal_parts)

        result = agent.run(goal)

        return JSONResponse({
            "answer": result.answer,
            "steps": len(result.steps),
            "status": result.status,
            "duration_ms": result.total_duration_ms,
            "trace": [
                {"step": s.step_number, "tool": s.tool_name, "thought": s.thought[:200]}
                for s in result.steps
            ],
        })
    except Exception as e:
        log.error(f"Agent chat failed: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)
