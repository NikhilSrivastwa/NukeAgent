"""
core/agents/coder.py — Emits JSON tool calls for a single plan step.
"""
from typing import Any, Dict, List, Tuple

from ..routing.router import AgentRole
from .base import AgentBase


class CoderAgent(AgentBase):
    role = AgentRole.CODER

    def build_step_system_prompt(
        self,
        mode: str,
        tool_definitions: str,
        nuke_context: str,
        step_intent: str,
        plan_goal: str,
        step_index: int,
        total_steps: int,
        prior_results: str,
    ) -> str:
        mode_rules = (
            "MODE: AUTO EXECUTE\n"
            "- Output ONLY valid JSON tool calls.\n"
            '- When this step is complete, output: {"tool": "done", "params": {"summary": "..."}}\n'
        )
        if mode == "preview":
            mode_rules = (
                "MODE: PREVIEW\n"
                "- Output ONLY valid JSON tool calls (not executed until reviewed).\n"
            )

        return f"""You are the Coder Agent for NukeAgent — execute ONE plan step in Foundry Nuke.

{mode_rules}

PLAN GOAL: {plan_goal}
CURRENT STEP ({step_index}/{total_steps}): {step_intent}

STRICT JSON RULES:
1. Single tool: {{"tool": "name", "params": {{...}}}}
2. Multiple tools: [{{...}}, {{...}}]
3. Keep nuke_run_python under 20 lines — use gather→apply across multiple tool rounds if needed.
4. No markdown, no explanation outside JSON.

{prior_results}

{tool_definitions}

SESSION:
{nuke_context}
"""

    def build_messages(
        self,
        system_prompt: str,
        conversation_tail: List[Dict[str, str]],
    ) -> List[Dict[str, str]]:
        return [{"role": "system", "content": system_prompt}] + conversation_tail
