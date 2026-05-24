"""
core/agents/validator.py — Safety gate before tool execution.
"""
import json
from typing import Any, Dict, List, Tuple, Union

from ..executor import ToolExecutor
from ..json_parser import validate_tool_call, extract_json
from ..routing.router import AgentRole
from .base import AgentBase


VALIDATOR_SYSTEM = """You are the Validator Agent for NukeAgent.

Review the proposed Nuke tool call(s) for safety and correctness.
Output ONLY JSON:
{"approve": true, "reason": "short explanation"}
or
{"approve": false, "reason": "what to fix"}

Reject if: destructive without justification, overly long Python, blocked imports,
or tool does not match the stated step intent.
"""


class ValidatorAgent(AgentBase):
    role = AgentRole.VALIDATOR

    def __init__(self, router, config: Dict[str, Any], executor: ToolExecutor):
        super().__init__(router)
        self.config = config
        val_cfg = config.get("validator", {})
        self.llm_review = val_cfg.get("llm_review", True)
        self.destructive_tools = set(val_cfg.get("destructive_tools", []))
        self.require_preview_destructive = val_cfg.get(
            "require_preview_for_destructive", True
        )
        self.executor = executor

    def validate(
        self,
        tool_data: Union[dict, list],
        step_intent: str,
        mode: str,
    ) -> Tuple[bool, str]:
        if not tool_data:
            return False, "No tool calls provided"

        calls = tool_data if isinstance(tool_data, list) else [tool_data]

        if isinstance(tool_data, dict) and tool_data.get("tool") == "done":
            return True, "done signal"

        valid, err = validate_tool_call(tool_data)
        if not valid:
            return False, err

        for call in calls:
            tool = call.get("tool", "")
            if tool in self.destructive_tools:
                if self.require_preview_destructive and mode == "auto":
                    return (
                        False,
                        f"Destructive tool '{tool}' blocked in auto mode. "
                        "Use preview mode or remove the node manually.",
                    )

            if tool == "nuke_run_python":
                code = call.get("params", {}).get("code", "")
                safe, msg = self.executor.validate_code_safety(code)
                if not safe:
                    return False, msg

        if not self.llm_review:
            return True, "rules passed"

        if len(calls) == 1 and calls[0].get("tool") in ("done", "nuke_get_nodes", "nuke_get_selected"):
            return True, "low-risk tool"

        payload = json.dumps(tool_data, indent=2, default=str)[:3000]
        messages = [
            {"role": "system", "content": VALIDATOR_SYSTEM},
            {
                "role": "user",
                "content": (
                    f"STEP INTENT: {step_intent}\n\n"
                    f"PROPOSED TOOLS:\n{payload}"
                ),
            },
        ]
        try:
            raw = self.backend.chat(messages, force_json=True, message="Validating...")
            data, err = extract_json(raw)
            if data is None:
                return False, f"Validator LLM output parsing failed: {err}. Raw response: {raw}"
            if not isinstance(data, dict):
                return False, f"Validator LLM output is not a JSON object. Raw response: {raw}"
            if data.get("approve") is True:
                return True, data.get("reason", "approved")
            return False, data.get("reason", "validator rejected")
        except Exception as e:
            return False, f"Validator execution failed: {e}. Raw response: {raw if 'raw' in locals() else 'None'}"
