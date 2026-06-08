"""Agent memory system: short-term (conversation) + long-term (SQLite).

Short-term memory holds the current task context (recent N steps).
Long-term memory stores historical processing experience for retrieval.
"""
from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from services.core.config import agent as agent_cfg
from services.core.logging import get_logger

log = get_logger("agent.memory")


@dataclass
class MemoryEntry:
    """A single memory entry."""
    timestamp: float
    category: str  # "experience", "observation", "decision"
    key: str  # e.g. exception type, order_id
    content: dict[str, Any]
    relevance_score: float = 0.0


@dataclass
class ShortTermMemory:
    """In-memory buffer for the current task. Keeps last N steps."""
    max_entries: int = 20
    _entries: list[dict[str, Any]] = field(default_factory=list)

    def add(self, entry: dict[str, Any]) -> None:
        self._entries.append({**entry, "ts": time.time()})
        if len(self._entries) > self.max_entries:
            self._entries = self._entries[-self.max_entries:]

    def get_context(self, n: int | None = None) -> list[dict[str, Any]]:
        """Return the last N entries as context for the LLM."""
        n = n or self.max_entries
        return self._entries[-n:]

    def clear(self) -> None:
        self._entries.clear()

    def as_text(self, n: int = 10) -> str:
        """Format recent entries as text for LLM context."""
        lines = []
        for entry in self._entries[-n:]:
            ts = entry.get("ts", 0)
            step = entry.get("step", "?")
            thought = entry.get("thought", "")
            action = entry.get("action", "")
            result = entry.get("result", "")
            lines.append(f"[Step {step}] {thought}")
            if action:
                lines.append(f"  Action: {action}")
            if result:
                lines.append(f"  Result: {str(result)[:200]}")
        return "\n".join(lines) if lines else "(no context)"


@dataclass
class LongTermMemory:
    """SQLite-backed persistent memory for historical experience."""
    db_path: Path = agent_cfg.memory_db_path
    _conn: sqlite3.Connection | None = None

    def _ensure_db(self) -> sqlite3.Connection:
        if self._conn is None:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(self.db_path))
            self._conn.execute("""
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL NOT NULL,
                    category TEXT NOT NULL,
                    key TEXT NOT NULL,
                    content TEXT NOT NULL,
                    relevance_score REAL DEFAULT 0.0
                )
            """)
            self._conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_memories_key ON memories(key)
            """)
            self._conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_memories_category ON memories(category)
            """)
            self._conn.commit()
        return self._conn

    def store(self, entry: MemoryEntry) -> None:
        conn = self._ensure_db()
        conn.execute(
            "INSERT INTO memories (timestamp, category, key, content, relevance_score) VALUES (?, ?, ?, ?, ?)",
            (entry.timestamp, entry.category, entry.key, json.dumps(entry.content, ensure_ascii=False), entry.relevance_score),
        )
        conn.commit()
        log.info(f"Stored memory: {entry.category}/{entry.key}")

    def retrieve(self, key: str, limit: int = 5) -> list[MemoryEntry]:
        """Retrieve memories by key (exact match or LIKE)."""
        conn = self._ensure_db()
        rows = conn.execute(
            "SELECT timestamp, category, key, content, relevance_score FROM memories WHERE key LIKE ? ORDER BY timestamp DESC LIMIT ?",
            (f"%{key}%", limit),
        ).fetchall()
        return [
            MemoryEntry(timestamp=r[0], category=r[1], key=r[2], content=json.loads(r[3]), relevance_score=r[4])
            for r in rows
        ]

    def retrieve_by_category(self, category: str, limit: int = 10) -> list[MemoryEntry]:
        conn = self._ensure_db()
        rows = conn.execute(
            "SELECT timestamp, category, key, content, relevance_score FROM memories WHERE category = ? ORDER BY timestamp DESC LIMIT ?",
            (category, limit),
        ).fetchall()
        return [
            MemoryEntry(timestamp=r[0], category=r[1], key=r[2], content=json.loads(r[3]), relevance_score=r[4])
            for r in rows
        ]

    def count(self) -> int:
        conn = self._ensure_db()
        return conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None


@dataclass
class AgentMemory:
    """Combined memory system: short-term + long-term."""
    short_term: ShortTermMemory = field(default_factory=ShortTermMemory)
    long_term: LongTermMemory = field(default_factory=LongTermMemory)

    def record_step(self, step: dict[str, Any]) -> None:
        """Record an agent step to short-term memory."""
        self.short_term.add(step)

    def record_experience(self, key: str, content: dict[str, Any]) -> None:
        """Store a processing experience to long-term memory."""
        self.long_term.store(MemoryEntry(
            timestamp=time.time(),
            category="experience",
            key=key,
            content=content,
        ))

    def recall(self, key: str) -> list[dict[str, Any]]:
        """Recall relevant experiences for a given key."""
        entries = self.long_term.retrieve(key)
        return [e.content for e in entries]

    def get_context(self, n: int = 10) -> str:
        """Get recent context as text for LLM."""
        return self.short_term.as_text(n)

    def clear_short_term(self) -> None:
        self.short_term.clear()

    def close(self) -> None:
        self.long_term.close()
