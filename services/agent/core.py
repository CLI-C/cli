"""Agent core: ReAct (Reasoning + Acting) loop.

The Agent receives a goal, then iterates:
  think → choose_tool → execute → observe → think → ... → finish

Each step is recorded as an AgentStep for full traceability.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

from services.agent.memory import AgentMemory
from services.agent.tools import ToolRegistry
from services.core.logging import get_logger
from services.llm.deepseek_client import DeepSeekClient

log = get_logger("agent.core")


@dataclass(frozen=True)
class AgentStep:
    """One step in the Agent's reasoning-action loop."""
    step_number: int
    thought: str
    tool_name: str | None
    tool_input: dict[str, Any] | None
    observation: str
    status: str  # "success", "error", "final"
    duration_ms: float


@dataclass
class AgentResult:
    """Final result from an Agent run."""
    goal: str
    answer: str
    steps: list[AgentStep]
    total_steps: int
    total_duration_ms: float
    status: str  # "completed", "max_steps", "error"


@dataclass
class Agent:
    """ReAct agent that autonomously reasons and acts to achieve a goal.

    Usage:
        agent = Agent(llm_client, tool_registry)
        result = agent.run("Process all exceptions in the reconciliation report")
    """
    llm: DeepSeekClient
    tools: ToolRegistry
    memory: AgentMemory = field(default_factory=AgentMemory)
    max_steps: int = 10
    system_prompt: str = """你是一个电商对账运维 Agent。你可以通过调用工具来分析和处理异常订单。

工作流程：
1. 分析目标，制定计划
2. 选择合适的工具执行操作
3. 观察结果，决定下一步
4. 重复直到任务完成

规则：
- 每次只调用一个工具
- 仔细观察工具返回的结果
- 如果遇到错误，尝试其他方法
- 任务完成时，用 final_answer 工具返回结论
- 用中文回复"""

    def run(self, goal: str) -> AgentResult:
        """Execute the ReAct loop to achieve the given goal."""
        log.info(f"Agent starting: {goal}")
        start_time = time.time()
        steps: list[AgentStep] = []

        # Reset short-term memory for new task
        self.memory.clear_short_term()

        # Build initial messages
        messages = [
            {"role": "system", "content": self._build_system_prompt()},
            {"role": "user", "content": goal},
        ]

        for step_num in range(1, self.max_steps + 1):
            step_start = time.time()

            try:
                step = self._execute_step(step_num, messages)
                steps.append(step)
                self.memory.record_step({
                    "step": step_num,
                    "thought": step.thought,
                    "action": f"{step.tool_name}({json.dumps(step.tool_input, ensure_ascii=False) if step.tool_input else ''})",
                    "result": step.observation[:500],
                })

                # Add assistant message with tool call
                if step.tool_name:
                    messages.append({
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": f"call_{step_num}",
                            "type": "function",
                            "function": {
                                "name": step.tool_name,
                                "arguments": json.dumps(step.tool_input or {}, ensure_ascii=False),
                            },
                        }],
                    })
                    messages.append({
                        "role": "tool",
                        "tool_call_id": f"call_{step_num}",
                        "content": step.observation,
                    })
                else:
                    messages.append({"role": "assistant", "content": step.observation})

                # Check if agent has reached a final answer
                if step.status == "final":
                    total_ms = (time.time() - start_time) * 1000
                    result = AgentResult(
                        goal=goal,
                        answer=step.observation,
                        steps=steps,
                        total_steps=step_num,
                        total_duration_ms=total_ms,
                        status="completed",
                    )
                    self._store_experience(goal, result)
                    log.info(f"Agent completed in {step_num} steps ({total_ms:.0f}ms)")
                    return result

            except Exception as e:
                log.error(f"Step {step_num} failed: {e}")
                steps.append(AgentStep(
                    step_number=step_num,
                    thought=f"Error: {e}",
                    tool_name=None,
                    tool_input=None,
                    observation=str(e),
                    status="error",
                    duration_ms=(time.time() - step_start) * 1000,
                ))
                break

        # Max steps reached
        total_ms = (time.time() - start_time) * 1000
        return AgentResult(
            goal=goal,
            answer=f"达到最大步数限制 ({self.max_steps})，任务未完成。最后观察：{steps[-1].observation if steps else '无'}",
            steps=steps,
            total_steps=len(steps),
            total_duration_ms=total_ms,
            status="max_steps",
        )

    def _execute_step(self, step_num: int, messages: list[dict]) -> AgentStep:
        """Execute a single ReAct step: think → act → observe."""
        start = time.time()

        # Get available tools + final_answer (copy to avoid mutating registry)
        tool_schemas = [*self.tools.list_schemas(), {
            "type": "function",
            "function": {
                "name": "final_answer",
                "description": "任务完成，返回最终结论",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "answer": {"type": "string", "description": "最终结论"},
                    },
                    "required": ["answer"],
                },
            },
        }]

        # Call LLM
        response = self.llm.chat_completion(
            messages=messages,
            tools=tool_schemas,
            tool_choice="auto",
            max_tokens=1000,
        )

        # Parse response
        message = response.get("choices", [{}])[0].get("message", {})
        content = message.get("content", "")
        tool_calls = message.get("tool_calls", [])

        if tool_calls:
            tc = tool_calls[0]
            func = tc.get("function", {})
            tool_name = func.get("name", "")
            try:
                tool_input = json.loads(func.get("arguments", "{}"))
            except json.JSONDecodeError:
                tool_input = {}

            # Handle final_answer
            if tool_name == "final_answer":
                return AgentStep(
                    step_number=step_num,
                    thought=content or "Task complete",
                    tool_name=None,
                    tool_input=None,
                    observation=tool_input.get("answer", ""),
                    status="final",
                    duration_ms=(time.time() - start) * 1000,
                )

            # Execute the tool
            observation = self.tools.execute(tool_name, tool_input)

            return AgentStep(
                step_number=step_num,
                thought=content or f"Calling {tool_name}",
                tool_name=tool_name,
                tool_input=tool_input,
                observation=observation,
                status="success",
                duration_ms=(time.time() - start) * 1000,
            )
        else:
            # No tool call — treat as final answer or reasoning
            return AgentStep(
                step_number=step_num,
                thought=content,
                tool_name=None,
                tool_input=None,
                observation=content,
                status="final",
                duration_ms=(time.time() - start) * 1000,
            )

    def _build_system_prompt(self) -> str:
        """Build system prompt with tool descriptions and memory context."""
        tool_desc = []
        for t in self.tools.list_tools():
            tool_desc.append(f"- {t.name}: {t.description}")
        tools_text = "\n".join(tool_desc) if tool_desc else "(no tools available)"

        memory_context = self.memory.get_context(5)

        return f"""{self.system_prompt}

可用工具：
{tools_text}

历史上下文：
{memory_context}"""

    def _store_experience(self, goal: str, result: AgentResult) -> None:
        """Store the agent run as a long-term memory experience."""
        try:
            self.memory.record_experience(
                key=goal[:100],
                content={
                    "goal": goal,
                    "answer": result.answer[:500],
                    "steps": result.total_steps,
                    "status": result.status,
                    "duration_ms": result.total_duration_ms,
                },
            )
        except Exception as e:
            log.warning(f"Failed to store experience: {e}")
