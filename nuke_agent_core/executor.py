"""
core/executor.py — Tool Execution Engine
==========================================
Parses validated tool-call dicts, runs safety checks,
executes via the Nuke bridge, and logs everything.
"""
import ast
import json
import re
import datetime
import os
import time
from typing import Any, Dict, Tuple


class ToolExecutor:
    def __init__(self, bridge, comfy_agent=None, log_dir=None):
        self.bridge = bridge
        self.comfy_agent = comfy_agent
        self.executed_actions = []
        if log_dir is None:
            _project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            log_dir = os.path.join(_project_root, "logs")
        self.log_dir = log_dir

        # Modules allowed in nuke_run_python code
        self.allowed_imports = {
            "nuke", "nukescripts", "json", "math", "random",
            "time", "datetime", "re", "collections", "functools",
            "itertools", "copy",
            "os", "glob", "pathlib",  # filesystem access for scanning shots/plates
        }

        # Dangerous module/function patterns to block (word-boundary safe)
        self._blocked_patterns = [
            # Module-level blocks
            r"\bsubprocess\b",
            r"\bshutil\.rmtree\b",
            r"\bsocket\b",
            # Import/eval/exec bypass prevention
            r"\b__import__\b",
            r"\beval\s*\(",
            r"\bexec\s*\(",         # exec() inside user code is a sandbox bypass
            r"\bcompile\s*\(",
            r"\bgetattr\s*\(\s*__builtins__",
            r"\b__builtins__\b",    # block direct access to __builtins__
            # os — filesystem destructive operations
            r"\bos\.remove\b",
            r"\bos\.unlink\b",
            r"\bos\.rmdir\b",
            r"\bos\.removedirs\b",
            r"\bos\.rename\b",
            # os — shell/process execution
            r"\bos\.system\s*\(",
            r"\bos\.popen\b",
            r"\bos\.exec[a-z]*\b",  # os.execl, os.execv, os.execvp, etc.
            r"\bos\.spawn[a-z]*\b", # os.spawnl, os.spawnle, etc.
            r"\bos\.startfile\b",
            # pathlib — destructive operations
            r"\.unlink\s*\(",
            r"\.rmdir\s*\(",
            r"\.write_text\s*\(",
            r"\.write_bytes\s*\(",
            # File write via open()
            r"\bopen\s*\([^)]*[\"'][waxWAX][^)]*\)",
        ]

        # Ensure log directories exist
        for sub in ("executions", "tool_calls", "conversations"):
            os.makedirs(os.path.join(self.log_dir, sub), exist_ok=True)

    # ── Logging ──────────────────────────────────────────────────────────────

    def _log_execution(self, tool_name: str, params: Any, result: Any,
                       success: bool, duration_ms: float = 0):
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        log_file = os.path.join(
            self.log_dir, "executions", f"{tool_name}_{timestamp}.json"
        )
        log_data = {
            "timestamp": timestamp,
            "tool": tool_name,
            "params": params,
            "result": str(result) if not isinstance(result, (dict, list, str)) else result,
            "success": success,
            "duration_ms": round(duration_ms, 2),
        }
        try:
            with open(log_file, "w", encoding="utf-8") as f:
                json.dump(log_data, f, indent=2, default=str)
        except Exception:
            pass  # logging should never crash the agent

    def _log_tool_call(self, raw_response: str, parsed_json: Any):
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        log_file = os.path.join(
            self.log_dir, "tool_calls", f"call_{timestamp}.json"
        )
        log_data = {
            "timestamp": timestamp,
            "raw": raw_response,
            "parsed": parsed_json,
        }
        try:
            with open(log_file, "w", encoding="utf-8") as f:
                json.dump(log_data, f, indent=2, default=str)
        except Exception:
            pass

    # ── Safety ───────────────────────────────────────────────────────────────

    def validate_code_safety(self, code: str) -> Tuple[bool, str]:
        """
        Validate Python code for safety before executing in Nuke.

        Checks:
        1. Regex-based blocked pattern detection (word-boundary safe)
        2. AST-based import whitelist enforcement
        """
        # 1. Blocked patterns
        for pattern in self._blocked_patterns:
            if re.search(pattern, code):
                return False, f"Blocked dangerous pattern: {pattern}"

        # 2. AST-based import check
        try:
            tree = ast.parse(code)
        except SyntaxError as e:
            return False, f"Python syntax error: {e}"

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    module_root = alias.name.split(".")[0]
                    if module_root not in self.allowed_imports:
                        return False, f"Import not allowed: {alias.name}"
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    module_root = node.module.split(".")[0]
                    if module_root not in self.allowed_imports:
                        return False, f"Import not allowed: {node.module}"

        return True, ""

    # ── Execution ────────────────────────────────────────────────────────────

    def execute(self, tool_call: Dict, raw_response: str = None) -> Dict[str, Any]:
        """
        Execute a single tool call and return a structured result.

        Returns:
            {
                "success": bool,
                "tool": str,
                "result": Any,        # on success
                "error": str,         # on failure
                "duration_ms": float,
            }
        """
        if not tool_call:
            return self._error_result("unknown", "No tool call provided")

        if raw_response:
            self._log_tool_call(raw_response, tool_call)

        tool_name = tool_call.get("tool", "")
        params = tool_call.get("params", {})

        if not tool_name:
            return self._error_result("unknown", "No 'tool' field in JSON")

        if tool_name.startswith("comfy_"):
            return self._execute_comfy(tool_name, params, raw_response)

        # Safety check for raw Python execution
        if tool_name == "nuke_run_python":
            code = params.get("code", "")
            if not code:
                return self._error_result(tool_name, "Empty code in nuke_run_python")
            safe, error = self.validate_code_safety(code)
            if not safe:
                self._log_execution(tool_name, params, error, False)
                return self._error_result(tool_name, f"Safety check failed: {error}")

        # Execute via bridge
        t0 = time.time()
        response = self.bridge.call(tool_name, params)
        duration_ms = (time.time() - t0) * 1000

        if response["success"]:
            result = response["result"]
            if tool_name == "nuke_run_python" and isinstance(result, dict) and "error" in result:
                self._log_execution(tool_name, params, result["error"], False, duration_ms)
                return {
                    "success": False,
                    "tool": tool_name,
                    "error": result["error"],
                    "result": result,
                    "duration_ms": round(duration_ms, 2),
                }
            if tool_name == "nuke_save_workflow_template":
                try:
                    if hasattr(self, "manager") and self.manager:
                        self.manager.skills._load_all_skills()
                except Exception as e:
                    print(f"Warning: Failed to reload skill templates dynamically: {e}")
            
            # Store successfully executed modifying tools for episodic memory replay
            modifying_tools = {
                "nuke_create_node", "nuke_set_knob", "nuke_connect_nodes", 
                "nuke_disconnect_node", "nuke_delete_node", "nuke_add_backdrop", 
                "nuke_autoplace", "nuke_run_python", "nuke_write_script_editor"
            }
            if tool_name in modifying_tools:
                self.executed_actions.append(tool_call)

            self._log_execution(tool_name, params, result, True, duration_ms)
            return {
                "success": True,
                "tool": tool_name,
                "result": result,
                "duration_ms": round(duration_ms, 2),
            }
        else:
            error = response["error"]
            self._log_execution(tool_name, params, error, False, duration_ms)
            return {
                "success": False,
                "tool": tool_name,
                "error": error,
                "duration_ms": round(duration_ms, 2),
            }

    def _execute_comfy(
        self, tool_name: str, params: dict, raw_response: str = None
    ) -> Dict[str, Any]:
        if raw_response:
            self._log_tool_call(raw_response, {"tool": tool_name, "params": params})

        if not self.comfy_agent:
            return self._error_result(
                tool_name,
                "ComfyUI is not enabled. Set comfyui.enabled and COMFYUI_API_URL.",
            )

        t0 = time.time()
        result = self.comfy_agent.execute(tool_name, params)
        duration_ms = (time.time() - t0) * 1000
        result["duration_ms"] = round(duration_ms, 2)

        if result.get("success"):
            self._log_execution(tool_name, params, result.get("result"), True, duration_ms)
        else:
            self._log_execution(
                tool_name, params, result.get("error"), False, duration_ms
            )
        return result

    def execute_batch(self, tool_calls: list, raw_response: str = None) -> list:
        """Execute a list of tool calls sequentially, returning all results."""
        results = []
        for call in tool_calls:
            # Only log raw_response on the first call
            res = self.execute(call, raw_response if not results else None)
            results.append(res)
        return results

    def _error_result(self, tool: str, error: str) -> Dict[str, Any]:
        return {
            "success": False,
            "tool": tool,
            "error": error,
            "duration_ms": 0,
        }
