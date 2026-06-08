"""Tests for services.agent.memory — agent memory system."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path


class ShortTermMemoryTests(unittest.TestCase):
    """Test ShortTermMemory in-memory buffer."""

    def test_add_and_get(self):
        from services.agent.memory import ShortTermMemory
        mem = ShortTermMemory(max_entries=5)
        mem.add({"step": 1, "thought": "hello"})
        mem.add({"step": 2, "thought": "world"})
        ctx = mem.get_context()
        self.assertEqual(len(ctx), 2)
        self.assertEqual(ctx[0]["step"], 1)
        self.assertEqual(ctx[1]["step"], 2)

    def test_max_entries_eviction(self):
        from services.agent.memory import ShortTermMemory
        mem = ShortTermMemory(max_entries=3)
        for i in range(5):
            mem.add({"step": i})
        ctx = mem.get_context()
        self.assertEqual(len(ctx), 3)
        self.assertEqual(ctx[0]["step"], 2)
        self.assertEqual(ctx[2]["step"], 4)

    def test_clear(self):
        from services.agent.memory import ShortTermMemory
        mem = ShortTermMemory()
        mem.add({"step": 1})
        mem.clear()
        self.assertEqual(len(mem.get_context()), 0)

    def test_as_text(self):
        from services.agent.memory import ShortTermMemory
        mem = ShortTermMemory()
        mem.add({"step": 1, "thought": "analyzing", "action": "query_order(O1001)", "result": "found"})
        text = mem.as_text()
        self.assertIn("Step 1", text)
        self.assertIn("analyzing", text)
        self.assertIn("query_order", text)

    def test_as_text_empty(self):
        from services.agent.memory import ShortTermMemory
        mem = ShortTermMemory()
        self.assertEqual(mem.as_text(), "(no context)")


class LongTermMemoryTests(unittest.TestCase):
    """Test LongTermMemory SQLite-backed storage."""

    def setUp(self):
        self._tmpdir = tempfile.mkdtemp()
        self._db_path = Path(self._tmpdir) / "test_memory.db"

    def tearDown(self):
        if self._db_path.exists():
            self._db_path.unlink()

    def test_store_and_retrieve(self):
        from services.agent.memory import LongTermMemory, MemoryEntry
        mem = LongTermMemory(db_path=self._db_path)
        mem.store(MemoryEntry(
            timestamp=1000.0, category="experience", key="amount_mismatch",
            content={"goal": "fix mismatch", "answer": "done"},
        ))
        results = mem.retrieve("amount_mismatch")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].key, "amount_mismatch")
        self.assertEqual(results[0].content["goal"], "fix mismatch")
        mem.close()

    def test_retrieve_by_category(self):
        from services.agent.memory import LongTermMemory, MemoryEntry
        mem = LongTermMemory(db_path=self._db_path)
        mem.store(MemoryEntry(timestamp=1.0, category="experience", key="a", content={"x": 1}))
        mem.store(MemoryEntry(timestamp=2.0, category="observation", key="b", content={"y": 2}))
        results = mem.retrieve_by_category("experience")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].category, "experience")
        mem.close()

    def test_count(self):
        from services.agent.memory import LongTermMemory, MemoryEntry
        mem = LongTermMemory(db_path=self._db_path)
        self.assertEqual(mem.count(), 0)
        mem.store(MemoryEntry(timestamp=1.0, category="test", key="k", content={}))
        self.assertEqual(mem.count(), 1)
        mem.close()

    def test_close_and_reopen(self):
        from services.agent.memory import LongTermMemory, MemoryEntry
        mem = LongTermMemory(db_path=self._db_path)
        mem.store(MemoryEntry(timestamp=1.0, category="test", key="k", content={"v": 42}))
        mem.close()

        mem2 = LongTermMemory(db_path=self._db_path)
        results = mem2.retrieve("k")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].content["v"], 42)
        mem2.close()


class AgentMemoryTests(unittest.TestCase):
    """Test AgentMemory facade."""

    def setUp(self):
        self._tmpdir = tempfile.mkdtemp()
        self._db_path = Path(self._tmpdir) / "test_agent.db"

    def tearDown(self):
        if self._db_path.exists():
            self._db_path.unlink()

    def test_record_step(self):
        from services.agent.memory import AgentMemory, LongTermMemory
        lt = LongTermMemory(db_path=self._db_path)
        mem = AgentMemory(long_term=lt)
        mem.record_step({"step": 1, "thought": "test"})
        ctx = mem.get_context()
        self.assertIn("test", ctx)
        lt.close()

    def test_record_and_recall_experience(self):
        from services.agent.memory import AgentMemory, LongTermMemory
        lt = LongTermMemory(db_path=self._db_path)
        mem = AgentMemory(long_term=lt)
        mem.record_experience("test_key", {"goal": "test", "answer": "done"})
        results = mem.recall("test_key")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["goal"], "test")
        lt.close()

    def test_clear_short_term(self):
        from services.agent.memory import AgentMemory
        mem = AgentMemory()
        mem.record_step({"step": 1})
        mem.clear_short_term()
        self.assertEqual(mem.get_context(), "(no context)")


if __name__ == "__main__":
    unittest.main()
