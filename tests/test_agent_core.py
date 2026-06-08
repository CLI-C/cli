"""Tests for the Agent core: ReAct loop, tool calling, memory."""
from __future__ import annotations

import json
import unittest
from unittest.mock import MagicMock, patch
from dataclasses import dataclass

from services.agent.tools import Tool, ToolRegistry, create_default_registry
from services.agent.memory import ShortTermMemory, AgentMemory, LongTermMemory, MemoryEntry
from services.agent.core import Agent, AgentStep, AgentResult


class ToolRegistryTests(unittest.TestCase):
    def test_register_and_get(self):
        reg = ToolRegistry()
        tool = Tool(name="test", description="A test tool", parameters={"type": "object"}, execute=lambda args: "ok")
        reg.register(tool)
        self.assertIs(reg.get("test"), tool)
        self.assertIsNone(reg.get("nonexistent"))

    def test_list_schemas(self):
        reg = ToolRegistry()
        reg.register(Tool(name="a", description="Tool A", parameters={"type": "object", "properties": {}}, execute=lambda args: ""))
        reg.register(Tool(name="b", description="Tool B", parameters={"type": "object", "properties": {}}, execute=lambda args: ""))
        schemas = reg.list_schemas()
        self.assertEqual(len(schemas), 2)
        self.assertEqual(schemas[0]["function"]["name"], "a")
        self.assertEqual(schemas[1]["function"]["name"], "b")

    def test_execute_unknown_tool(self):
        reg = ToolRegistry()
        result = reg.execute("nonexistent", {})
        self.assertIn("error", json.loads(result))

    def test_execute_tool_success(self):
        reg = ToolRegistry()
        reg.register(Tool(name="add", description="Add", parameters={}, execute=lambda args: str(args.get("a", 0) + args.get("b", 0))))
        result = reg.execute("add", {"a": 3, "b": 4})
        self.assertEqual(result, "7")

    def test_execute_tool_error(self):
        reg = ToolRegistry()
        reg.register(Tool(name="fail", description="Fail", parameters={}, execute=lambda args: (_ for _ in ()).throw(ValueError("boom"))))
        result = json.loads(reg.execute("fail", {}))
        self.assertIn("error", result)
        self.assertIn("boom", result["error"])

    def test_default_registry_has_tools(self):
        reg = create_default_registry()
        self.assertGreater(len(reg.list_tools()), 0)
        names = [t.name for t in reg.list_tools()]
        self.assertIn("query_order", names)
        self.assertIn("create_ticket", names)
        self.assertIn("browse_web", names)


class ShortTermMemoryTests(unittest.TestCase):
    def test_add_and_get(self):
        mem = ShortTermMemory(max_entries=5)
        mem.add({"step": 1, "thought": "hello"})
        mem.add({"step": 2, "thought": "world"})
        ctx = mem.get_context()
        self.assertEqual(len(ctx), 2)
        self.assertEqual(ctx[0]["thought"], "hello")

    def test_max_entries(self):
        mem = ShortTermMemory(max_entries=3)
        for i in range(10):
            mem.add({"step": i})
        ctx = mem.get_context()
        self.assertEqual(len(ctx), 3)
        self.assertEqual(ctx[0]["step"], 7)

    def test_as_text(self):
        mem = ShortTermMemory()
        mem.add({"step": 1, "thought": "analyze", "action": "query_order(ORD-001)", "result": "found"})
        text = mem.as_text()
        self.assertIn("Step 1", text)
        self.assertIn("analyze", text)

    def test_clear(self):
        mem = ShortTermMemory()
        mem.add({"step": 1})
        mem.clear()
        self.assertEqual(len(mem.get_context()), 0)


class AgentCoreTests(unittest.TestCase):
    """Tests for the Agent ReAct loop."""

    def _make_mock_llm(self, responses):
        """Create a mock LLM client that returns predefined responses."""
        llm = MagicMock()
        llm.chat_completion = MagicMock(side_effect=responses)
        return llm

    def test_agent_completes_with_final_answer(self):
        """Agent should complete when LLM returns final_answer."""
        llm = self._make_mock_llm([
            # First call: LLM decides to call final_answer
            {"choices": [{"message": {
                "content": "Analysis complete",
                "tool_calls": [{
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": "final_answer",
                        "arguments": json.dumps({"answer": "All orders look normal"}),
                    },
                }],
            }}]},
        ])

        agent = Agent(llm=llm, tools=create_default_registry(), max_steps=5)
        result = agent.run("Check orders")

        self.assertEqual(result.status, "completed")
        self.assertEqual(result.answer, "All orders look normal")
        self.assertEqual(result.total_steps, 1)

    def test_agent_uses_tools_before_answering(self):
        """Agent should call tools before giving a final answer."""
        llm = self._make_mock_llm([
            # Step 1: call query_order
            {"choices": [{"message": {
                "content": "Let me check the order",
                "tool_calls": [{
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": "query_order",
                        "arguments": json.dumps({"order_id": "ORD-001"}),
                    },
                }],
            }}]},
            # Step 2: final answer
            {"choices": [{"message": {
                "content": "Done",
                "tool_calls": [{
                    "id": "call_2",
                    "type": "function",
                    "function": {
                        "name": "final_answer",
                        "arguments": json.dumps({"answer": "Order ORD-001 is normal"}),
                    },
                }],
            }}]},
        ])

        agent = Agent(llm=llm, tools=create_default_registry(), max_steps=5)
        result = agent.run("Check order ORD-001")

        self.assertEqual(result.status, "completed")
        self.assertEqual(result.total_steps, 2)
        self.assertEqual(result.steps[0].tool_name, "query_order")

    def test_agent_stops_at_max_steps(self):
        """Agent should stop when max_steps is reached."""
        # LLM keeps calling tools, never gives final_answer
        responses = []
        for i in range(20):
            responses.append({"choices": [{"message": {
                "content": f"Step {i}",
                "tool_calls": [{
                    "id": f"call_{i}",
                    "type": "function",
                    "function": {
                        "name": "run_reconciliation",
                        "arguments": "{}",
                    },
                }],
            }}]})

        llm = self._make_mock_llm(responses)
        agent = Agent(llm=llm, tools=create_default_registry(), max_steps=3)
        result = agent.run("Do something")

        self.assertEqual(result.status, "max_steps")
        self.assertEqual(result.total_steps, 3)

    def test_agent_handles_no_tool_call(self):
        """Agent should treat plain text response as final answer."""
        llm = self._make_mock_llm([
            {"choices": [{"message": {"content": "I think everything is fine.", "tool_calls": None}}]},
        ])

        agent = Agent(llm=llm, tools=create_default_registry(), max_steps=5)
        result = agent.run("Check")

        self.assertEqual(result.status, "completed")
        self.assertIn("fine", result.answer)

    def test_agent_records_trace(self):
        """Agent should record each step in the trace."""
        llm = self._make_mock_llm([
            {"choices": [{"message": {
                "content": "Checking",
                "tool_calls": [{
                    "id": "c1", "type": "function",
                    "function": {"name": "run_reconciliation", "arguments": "{}"},
                }],
            }}]},
            {"choices": [{"message": {
                "content": "Done",
                "tool_calls": [{
                    "id": "c2", "type": "function",
                    "function": {"name": "final_answer", "arguments": json.dumps({"answer": "OK"})},
                }],
            }}]},
        ])

        agent = Agent(llm=llm, tools=create_default_registry(), max_steps=5)
        result = agent.run("Analyze")

        self.assertEqual(len(result.steps), 2)
        self.assertEqual(result.steps[0].step_number, 1)
        self.assertEqual(result.steps[0].tool_name, "run_reconciliation")
        self.assertEqual(result.steps[1].status, "final")


if __name__ == "__main__":
    unittest.main()
