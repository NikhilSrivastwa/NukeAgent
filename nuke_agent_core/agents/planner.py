"""
core/agents/planner.py — Breaks complex tasks into structured plans.
"""
from typing import Optional

from ..json_parser import extract_json
from ..models.plan import Plan
from ..routing.router import AgentRole
from .base import AgentBase


PLANNER_SYSTEM = """You are the Planner Agent for NukeAgent (VFX compositing TD).

Given a user goal and session context, output ONLY valid JSON (no markdown) with this schema:
{
  "goal": "one-line restatement of the user goal",
  "risks": ["optional risks"],
  "success_criteria": ["how to verify completion"],
  "steps": [
    {
      "id": 1,
      "intent": "what this step accomplishes",
      "tools": ["nuke_run_python", "nuke_connect_nodes"],
      "preconditions": ["what must exist first"],
      "validation": "how to verify this step succeeded"
    }
  ]
}

Rules:
- Use 2-8 steps for complex tasks; 1 step for simple tasks.
- Prefer small steps: gather data → compute → apply nodes.
- List likely Nuke tools per step from: nuke_create_node, nuke_set_knob, nuke_connect_nodes,
  nuke_run_python, nuke_get_nodes, nuke_get_selected, nuke_add_backdrop.
- Do NOT output tool execution JSON here — only the plan.
"""


class PlannerAgent(AgentBase):
    role = AgentRole.PLANNER

    def create_plan(
        self,
        user_query: str,
        nuke_context: str,
        skills_text: str,
        memory_text: str,
        tool_definitions: str,
    ) -> Optional[Plan]:
        user_content = (
            f"USER GOAL:\n{user_query}\n\n"
            f"SESSION:\n{nuke_context}\n"
            f"{memory_text}\n"
            f"{skills_text}\n\n"
            f"AVAILABLE TOOLS (for planning only):\n{tool_definitions[:4000]}\n"
        )

        messages = [
            {"role": "system", "content": PLANNER_SYSTEM},
            {"role": "user", "content": user_content},
        ]

        raw = self.backend.chat(messages, force_json=True, message="Planning...")
        data, err = extract_json(raw)
        if err or not isinstance(data, dict):
            return None

        plan = Plan.from_dict(data)
        if not plan.steps:
            from ..models.plan import PlanStep
            plan.steps = [
                PlanStep(
                    id=1,
                    intent=user_query or plan.goal,
                    tools=["nuke_run_python"],
                )
            ]
        if not plan.goal:
            plan.goal = user_query
        return plan
