"""
adapters/comfyui/agent.py — ComfyUI tool execution for the agent loop.
"""
import glob
import json
import os
from typing import Any, Dict, List, Optional

from nuke_agent_core.settings import Settings

from .client import ComfyUIClient

COMFY_TOOL_DEFINITIONS = """
COMFYUI TOOLS (require comfyui.enabled in config):

1. comfy_health
   Check API + view URL connectivity.
   Params: {}

2. comfy_queue_workflow
   Queue a workflow JSON (ComfyUI API format).
   Params: {"workflow": {...}} OR {"workflow_file": "name_or_path.json"}

3. comfy_get_history
   Params: {"prompt_id": "..."}

4. comfy_list_workflows
   List JSON workflows in the configured workflows directory.
   Params: {}
""".strip()


class ComfyToolAgent:
    """Executes comfy_* tools outside the Nuke bridge."""

    def __init__(self, client: ComfyUIClient, settings: Settings):
        self.client = client
        self.settings = settings

    def execute(self, tool_name: str, params: Dict[str, Any]) -> Dict[str, Any]:
        cmd = tool_name.replace("comfy_", "", 1)

        if cmd == "health":
            return {"success": True, "result": self.client.health_report()}

        if cmd == "list_workflows":
            return {"success": True, "result": self._list_workflows()}

        if cmd == "queue_workflow":
            return self._queue_workflow(params)

        if cmd == "get_history":
            prompt_id = params.get("prompt_id", "")
            if not prompt_id:
                return self._fail(tool_name, "prompt_id is required")
            data = self.client.get_history(prompt_id)
            return {"success": True, "result": data}

        return self._fail(tool_name, f"Unknown ComfyUI tool: {tool_name}")

    def _queue_workflow(self, params: Dict[str, Any]) -> Dict[str, Any]:
        if params.get("workflow"):
            result = self.client.queue_prompt(params["workflow"])
            return {"success": True, "result": result}

        wf_file = params.get("workflow_file", "")
        if not wf_file:
            return self._fail(
                "comfy_queue_workflow",
                "Provide workflow (dict) or workflow_file (name/path).",
            )

        path = self._resolve_workflow_path(wf_file)
        if not path or not os.path.isfile(path):
            return self._fail("comfy_queue_workflow", f"Workflow not found: {wf_file}")

        result = self.client.queue_workflow_file(path)
        result["workflow_file"] = path
        return {"success": True, "result": result}

    def _resolve_workflow_path(self, name_or_path: str) -> Optional[str]:
        if os.path.isfile(name_or_path):
            return os.path.abspath(name_or_path)

        base = self.settings.comfy_workflows_dir()
        candidates = [
            os.path.join(base, name_or_path),
            os.path.join(base, f"{name_or_path}.json"),
        ]
        for c in candidates:
            if os.path.isfile(c):
                return c
        return None

    def _list_workflows(self) -> List[str]:
        base = self.settings.comfy_workflows_dir()
        if not os.path.isdir(base):
            return []
        files = glob.glob(os.path.join(base, "*.json"))
        return [os.path.basename(f) for f in sorted(files)]

    @staticmethod
    def _fail(tool: str, error: str) -> Dict[str, Any]:
        return {"success": False, "tool": tool, "error": error, "duration_ms": 0}
