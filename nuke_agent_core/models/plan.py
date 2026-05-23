"""
core/models/plan.py — Structured planner output.
"""
import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class PlanStep:
    id: int
    intent: str
    tools: List[str] = field(default_factory=list)
    preconditions: List[str] = field(default_factory=list)
    validation: str = ""

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PlanStep":
        return cls(
            id=int(data.get("id", 0)),
            intent=str(data.get("intent", "")),
            tools=list(data.get("tools", [])),
            preconditions=list(data.get("preconditions", [])),
            validation=str(data.get("validation", "")),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "intent": self.intent,
            "tools": self.tools,
            "preconditions": self.preconditions,
            "validation": self.validation,
        }


@dataclass
class Plan:
    goal: str
    steps: List[PlanStep] = field(default_factory=list)
    risks: List[str] = field(default_factory=list)
    success_criteria: List[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Plan":
        steps = [PlanStep.from_dict(s) for s in data.get("steps", [])]
        return cls(
            goal=str(data.get("goal", "")),
            steps=steps,
            risks=list(data.get("risks", [])),
            success_criteria=list(data.get("success_criteria", [])),
        )

    @classmethod
    def from_json(cls, raw: str) -> Optional["Plan"]:
        try:
            data = json.loads(raw)
            if isinstance(data, dict) and "steps" in data:
                return cls.from_dict(data)
        except (json.JSONDecodeError, TypeError, ValueError):
            pass
        return None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "goal": self.goal,
            "steps": [s.to_dict() for s in self.steps],
            "risks": self.risks,
            "success_criteria": self.success_criteria,
        }

    def summary(self) -> str:
        lines = [f"Goal: {self.goal}"]
        for s in self.steps:
            lines.append(f"  {s.id}. {s.intent}")
        return "\n".join(lines)
