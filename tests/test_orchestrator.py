"""Tests for the workflow orchestrator engine."""
from __future__ import annotations

import unittest

from services.orchestrator.engine import (
    WorkflowEngine, WorkflowNode, WorkflowRun,
    NodeType, NodeStatus, create_recon_workflow,
)


class WorkflowEngineTests(unittest.TestCase):

    def test_linear_workflow(self):
        engine = WorkflowEngine()
        engine.add_node(WorkflowNode(id="a", type=NodeType.ACTION, name="Step A", next_node="b"))
        engine.add_node(WorkflowNode(id="b", type=NodeType.ACTION, name="Step B", next_node=None))

        run = engine.start("a")
        self.assertEqual(run.status, "completed")
        self.assertEqual(run.history, ["a", "b"])
        self.assertIsNone(run.current_node)

    def test_condition_branch_true(self):
        engine = WorkflowEngine()
        engine.add_node(WorkflowNode(
            id="check", type=NodeType.CONDITION, name="Check",
            predicate=lambda ctx: ctx.get("has_data", False),
            true_next="process", false_next="skip",
        ))
        engine.add_node(WorkflowNode(id="process", type=NodeType.ACTION, name="Process", next_node=None))
        engine.add_node(WorkflowNode(id="skip", type=NodeType.ACTION, name="Skip", next_node=None))

        run = engine.start("check", {"has_data": True})
        self.assertEqual(run.status, "completed")
        self.assertIn("process", run.history)
        self.assertNotIn("skip", run.history)

    def test_condition_branch_false(self):
        engine = WorkflowEngine()
        engine.add_node(WorkflowNode(
            id="check", type=NodeType.CONDITION, name="Check",
            predicate=lambda ctx: ctx.get("has_data", False),
            true_next="process", false_next="skip",
        ))
        engine.add_node(WorkflowNode(id="process", type=NodeType.ACTION, name="Process", next_node=None))
        engine.add_node(WorkflowNode(id="skip", type=NodeType.ACTION, name="Skip", next_node=None))

        run = engine.start("check", {"has_data": False})
        self.assertEqual(run.status, "completed")
        self.assertIn("skip", run.history)

    def test_human_gate_blocks(self):
        engine = WorkflowEngine()
        engine.add_node(WorkflowNode(id="work", type=NodeType.ACTION, name="Work", next_node="approve"))
        engine.add_node(WorkflowNode(id="approve", type=NodeType.HUMAN_GATE, name="Approve", next_node="done"))
        engine.add_node(WorkflowNode(id="done", type=NodeType.ACTION, name="Done", next_node=None))

        run = engine.start("work")
        self.assertEqual(run.status, "waiting")
        self.assertEqual(run.current_node, "approve")
        self.assertIn("work", run.history)
        self.assertNotIn("done", run.history)

    def test_human_gate_approve_continues(self):
        engine = WorkflowEngine()
        engine.add_node(WorkflowNode(id="work", type=NodeType.ACTION, name="Work", next_node="approve"))
        engine.add_node(WorkflowNode(id="approve", type=NodeType.HUMAN_GATE, name="Approve", next_node="done"))
        engine.add_node(WorkflowNode(id="done", type=NodeType.ACTION, name="Done", next_node=None))

        run = engine.start("work")
        self.assertEqual(run.status, "waiting")

        run = engine.approve(run.run_id)
        self.assertIsNotNone(run)
        self.assertEqual(run.status, "completed")
        self.assertIn("done", run.history)

    def test_action_error_triggers_fallback(self):
        def failing_handler(ctx):
            raise ValueError("boom")

        engine = WorkflowEngine()
        engine.add_node(WorkflowNode(
            id="fail", type=NodeType.ACTION, name="Fail",
            handler=failing_handler, next_node="done", on_error="recover",
        ))
        engine.add_node(WorkflowNode(id="recover", type=NodeType.ACTION, name="Recover", next_node=None))
        engine.add_node(WorkflowNode(id="done", type=NodeType.ACTION, name="Done", next_node=None))

        run = engine.start("fail")
        self.assertEqual(run.status, "completed")
        self.assertIn("recover", run.history)
        self.assertNotIn("done", run.history)

    def test_context_passing(self):
        def enrich(ctx):
            ctx["result"] = "enriched"

        engine = WorkflowEngine()
        engine.add_node(WorkflowNode(id="step1", type=NodeType.ACTION, name="Step 1", handler=enrich, next_node=None))

        run = engine.start("step1", {"input": "data"})
        self.assertEqual(run.context.get("result"), "enriched")
        self.assertEqual(run.context.get("input"), "data")

    def test_recon_workflow_structure(self):
        engine = create_recon_workflow()
        self.assertIsNotNone(engine.get_node("upload"))
        self.assertIsNotNone(engine.get_node("reconcile"))
        self.assertIsNotNone(engine.get_node("agent_enrich"))
        self.assertIsNotNone(engine.get_node("check_exceptions"))
        self.assertIsNotNone(engine.get_node("human_approval"))
        self.assertIsNotNone(engine.get_node("rpa_submit"))
        self.assertIsNotNone(engine.get_node("verify"))

    def test_run_id_unique(self):
        engine = WorkflowEngine()
        engine.add_node(WorkflowNode(id="a", type=NodeType.ACTION, name="A", next_node=None))

        run1 = engine.start("a")
        run2 = engine.start("a")
        self.assertNotEqual(run1.run_id, run2.run_id)


if __name__ == "__main__":
    unittest.main()
