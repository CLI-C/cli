"""Load reconciliation rules from YAML configuration."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

_RULES_PATH = Path(__file__).resolve().parents[2] / "data" / "recon_rules.yaml"


@dataclass(frozen=True)
class RuleConfig:
    id: str
    enabled: bool = True
    risk_level: str = "high"
    next_action: str = "create_ticket"
    tolerance: float = 0.01
    trigger_status: tuple[str, ...] = ()
    description: str = ""


def load_rules(path: Path | None = None) -> list[RuleConfig]:
    """从 YAML 加载规则配置。文件不存在则返回空列表（使用硬编码默认值）。"""
    p = path or _RULES_PATH
    if not p.exists():
        return []
    with open(p, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    rules: list[RuleConfig] = []
    for r in data.get("rules", []):
        rules.append(RuleConfig(
            id=r["id"],
            enabled=r.get("enabled", True),
            risk_level=r.get("risk_level", "high"),
            next_action=r.get("next_action", "create_ticket"),
            tolerance=r.get("tolerance", 0.01),
            trigger_status=tuple(r.get("trigger_status", [])),
            description=r.get("description", ""),
        ))
    return rules
