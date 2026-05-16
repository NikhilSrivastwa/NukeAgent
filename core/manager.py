"""
core/manager.py — Orchestration Manager
=========================================
The brain of the agent. Handles:
  - Skill loading and injection (weighted keyword scoring)
  - System prompt construction (mode-aware, context-aware)
  - Unified reasoning + execution loop (LLM → tool → result → LLM → ...)
  - Conversation memory with sliding window
  - JSON retry logic
"""
import json
import os
import re
import glob
import datetime
from typing import List, Dict, Any, Optional, Tuple
from .backend import LLMBackend
from .bridge import NukeBridge
from .executor import ToolExecutor
from .json_parser import extract_json, validate_tool_call, TRUNCATED_ERROR_PREFIX


# ═══════════════════════════════════════════════════════════════════════════════
#  Skill Manager
# ═══════════════════════════════════════════════════════════════════════════════

class SkillManager:
    """
    Loads .md skill files and matches them to user queries
    using weighted keyword scoring from explicit Triggers: blocks.
    """

    # The base knowledge file is handled separately — never keyword-matched
    BASE_KNOWLEDGE_FILE = "foundry-nuke-llm-knowledge.md"

    def __init__(self, skills_dir=None):
        if skills_dir is None:
            # Auto-detect: this file is in core/, so go up one level → project root → skills/
            _project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            skills_dir = os.path.join(_project_root, "skills")
        self.skills_dir = skills_dir
        self._skill_cache = {}   # {filename: {"triggers": [...], "content": str}}
        self._base_knowledge = ""
        self._base_knowledge_condensed = ""
        self._load_all_skills()

    def _load_all_skills(self):
        """Pre-load and parse all skill files at startup."""
        skill_files = glob.glob(os.path.join(self.skills_dir, "*.md"))

        for file_path in skill_files:
            filename = os.path.basename(file_path)
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    content = f.read()
            except Exception:
                continue

            if filename == self.BASE_KNOWLEDGE_FILE:
                self._base_knowledge = content
                self._base_knowledge_condensed = self._condense_base_knowledge(content)
                continue

            # Extract triggers from the skill file
            triggers = self._extract_triggers(content)
            self._skill_cache[filename] = {
                "triggers": triggers,
                "content": content,
                "path": file_path,
            }

    def _extract_triggers(self, content: str) -> List[str]:
        """
        Extract trigger keywords from a skill file.
        Looks for a 'Triggers:' section with bullet points.
        """
        triggers = []
        in_triggers = False

        for line in content.split("\n"):
            stripped = line.strip()

            if stripped.lower().startswith("triggers:"):
                in_triggers = True
                continue

            if in_triggers:
                if stripped.startswith("*") or stripped.startswith("-"):
                    keyword = stripped.lstrip("*- ").strip()
                    if keyword:
                        triggers.append(keyword.lower())
                elif stripped and not stripped.startswith("#"):
                    # Hit a non-bullet, non-empty line — end of triggers
                    break

        return triggers

    def _condense_base_knowledge(self, full_content: str) -> str:
        """
        Create a condensed version of the base knowledge for local models.
        Keeps the quick reference, Python API essentials, and key patterns.
        Strips verbose reference appendices.
        """
        lines = full_content.split("\n")
        condensed_lines = []
        skip_sections = False

        for line in lines:
            # Stop at the lengthy reference appendices
            if line.strip().startswith("# Reference: node-graph-templates"):
                break
            if line.strip().startswith("# Reference: python-api-cheatsheet"):
                break
            condensed_lines.append(line)

        return "\n".join(condensed_lines)

    def load_relevant_skills(self, query: str) -> str:
        """
        Find skills that match the user's query based on trigger keywords.
        Uses weighted scoring: multi-word trigger matches score higher.
        """
        query_lower = query.lower()
        scored_skills = []

        for filename, skill in self._skill_cache.items():
            score = 0
            for trigger in skill["triggers"]:
                if trigger in query_lower:
                    # Multi-word triggers are more specific → higher score
                    score += len(trigger.split())

            if score > 0:
                scored_skills.append((score, skill["content"]))

        if not scored_skills:
            return ""

        # Sort by score descending, take top 3 to avoid context overflow
        scored_skills.sort(key=lambda x: x[0], reverse=True)
        top_skills = [content for _, content in scored_skills[:3]]

        return "\n\n--- Relevant Skills ---\n" + "\n\n---\n".join(top_skills)

    def get_base_knowledge(self, use_condensed: bool = True) -> str:
        """Return base Nuke knowledge for system prompt injection."""
        if use_condensed:
            return self._base_knowledge_condensed
        return self._base_knowledge


# ═══════════════════════════════════════════════════════════════════════════════
#  Nuke Manager — Main Agent Orchestrator
# ═══════════════════════════════════════════════════════════════════════════════

class NukeManager:
    """
    The main agent loop. Combines:
      - Context gathering (Nuke session state)
      - Skill injection (relevant skills + base knowledge)
      - LLM interaction (with JSON enforcement)
      - Tool execution (via bridge)
      - Multi-step reasoning loop (execute → feed result → continue)
    """

    # Maximum tool-call steps in a single turn to prevent infinite loops
    MAX_TOOL_STEPS = 8

    # Sliding window for conversation memory
    MAX_MEMORY_TURNS = 10

    # Maximum retries for invalid JSON
    MAX_JSON_RETRIES = 3

    TOOL_DEFINITIONS = """
AVAILABLE TOOLS:

1. nuke_create_node
   Creates a new node in the DAG.
   Params: {"class": "NodeClass", "knobs": {"knob": value}, "xpos": int, "ypos": int}

2. nuke_set_knob
   Sets a knob value on an existing node.
   Params: {"node": "NodeName", "knob": "knobName", "value": any, "frame": int (optional)}

3. nuke_get_knob
   Reads a knob value.
   Params: {"node": "NodeName", "knob": "knobName"}

4. nuke_connect_nodes
   Connects two nodes (src output → dst input).
   Params: {"src": "SourceNode", "dst": "DestNode", "input": 0}

5. nuke_disconnect_node
   Disconnects an input on a node.
   Params: {"node": "NodeName", "input": 0}

6. nuke_delete_node
   Deletes a node by name.
   Params: {"name": "NodeName"}

7. nuke_get_nodes
   Lists all nodes or nodes of a specific type.
   Params: {"type": "NodeClass"} or {}

8. nuke_get_node_info
   Gets detailed info about a node (all knobs).
   Params: {"name": "NodeName"}

9. nuke_get_selected
   Returns currently selected nodes.
   Params: {}

10. nuke_select_node
    Selects a node (and optionally deselects all others).
    Params: {"name": "NodeName", "deselect_all": true}

11. nuke_run_python
    Executes arbitrary Python code inside Nuke.
    Use for complex multi-step operations. Set __result__ to return data.
    Params: {"code": "import nuke\\n..."}

12. nuke_add_backdrop
    Wraps nodes in a labeled backdrop.
    Params: {"nodes": ["Name1", "Name2"], "label": "Section", "r": 0.3, "g": 0.2, "b": 0.1}

13. nuke_autoplace
    Auto-arranges all nodes.
    Params: {}

14. nuke_script_save
    Saves the current script.
    Params: {"path": "/optional/path.nk"}

15. nuke_get_frame_range
    Gets the frame range of the current script.
    Params: {}
""".strip()

    def __init__(self, backend: LLMBackend, mode="auto"):
        self.backend = backend
        self.bridge = NukeBridge()
        self.executor = ToolExecutor(self.bridge)
        self.skills = SkillManager()
        self.mode = mode  # "auto", "preview", "explain"
        self.messages: List[Dict[str, str]] = []  # conversation memory
        self.conv_id = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

    # ── Context Gathering ────────────────────────────────────────────────────

    def _get_nuke_context(self) -> str:
        """Fetch current Nuke session state. Returns empty string if offline."""
        if not self.bridge.is_connected():
            return "Nuke Status: NOT CONNECTED (bridge offline)\n"

        context_parts = ["Nuke Status: CONNECTED\n"]

        info = self.bridge.call_safe("nuke_get_info")
        if info["success"]:
            d = info["result"]
            context_parts.append(
                f"  Script: {d.get('script_name', 'Untitled')}\n"
                f"  Nuke Version: {d.get('nuke_version', '?')}\n"
                f"  FPS: {d.get('fps', '?')} | "
                f"Frames: {d.get('first_frame', '?')}-{d.get('last_frame', '?')}\n"
                f"  Format: {d.get('format', '?')} | "
                f"Total Nodes: {d.get('node_count', 0)}\n"
            )

        selected = self.bridge.call_safe("nuke_get_selected")
        if selected["success"] and selected["result"]:
            sel_list = selected["result"]
            names = [f"{n['name']} ({n['class']})" for n in sel_list[:10]]
            context_parts.append(f"  Selected: {', '.join(names)}\n")
        else:
            context_parts.append("  Selected: none\n")

        return "".join(context_parts)

    # ── System Prompt ────────────────────────────────────────────────────────

    def _build_system_prompt(self, query: str) -> str:
        """Construct the full system prompt with context, skills, and rules."""

        nuke_context = self._get_nuke_context()
        relevant_skills = self.skills.load_relevant_skills(query)

        # Decide whether to inject full or condensed base knowledge
        use_condensed = not getattr(self.backend, "supports_large_context", False)
        base_knowledge = self.skills.get_base_knowledge(use_condensed=use_condensed)

        # Mode-specific instructions
        if self.mode == "explain":
            mode_rules = (
                "MODE: EXPLAIN\n"
                "- Respond in natural language as a helpful Nuke TD expert.\n"
                "- Explain concepts, provide code snippets, and answer questions.\n"
                "- Do NOT output tool-call JSON unless the user explicitly asks.\n"
            )
        elif self.mode == "preview":
            mode_rules = (
                "MODE: PREVIEW\n"
                "- Output ONLY valid JSON tool calls.\n"
                "- The user will review before execution — nothing runs automatically.\n"
                "- Never explain or use markdown code fences.\n"
            )
        else:
            mode_rules = (
                "MODE: AUTO EXECUTE\n"
                "- Output ONLY valid JSON tool calls. They will be executed immediately.\n"
                "- After execution, you will receive the result. You may issue more tools.\n"
                "- When you are DONE (no more tools needed), respond with:\n"
                '  {"tool": "done", "params": {"summary": "what you did"}}\n'
                "- Never explain or use markdown code fences.\n"
            )

        prompt = f"""You are a Nuke TD Automation Expert assisting a Senior VFX Compositor.

{mode_rules}

STRICT JSON RULES (auto/preview modes):
1. Output ONLY valid JSON — no markdown, no explanation, no code fences.
2. Single tool call: {{"tool": "tool_name", "params": {{...}}}}
3. Multiple tool calls: [{{"tool": "...", "params": {{...}}}}, ...]
4. When finished: {{"tool": "done", "params": {{"summary": "..."}}}}

CRITICAL — MULTI-STEP STRATEGY:
For ANY complex task, you MUST break it into small steps using the tool loop.
DO NOT write long Python code in a single nuke_run_python call.
Keep each nuke_run_python code block under 20 lines.

Pattern for complex tasks:
  Step 1: GATHER — Use a short nuke_run_python to collect data, store in __result__.
          Example: read knob values from selected nodes, list channels, etc.
  Step 2: You receive the gathered data. Process it in your reasoning.
  Step 3: APPLY  — Use another short nuke_run_python to create/modify nodes
          using the computed values (hardcoded from your reasoning).
  Step 4: Signal done.

Example — "merge values from 3 Grade nodes into 1":
  Step 1: {{"tool": "nuke_run_python", "params": {{"code": "import nuke\nsel = nuke.selectedNodes()\ndata = {{}}\nfor n in sel:\n    if n.Class()=='Grade':\n        data[n.name()] = {{'white': n['white'].value(), 'black': n['black'].value(), 'multiply': n['multiply'].value(), 'gamma': n['gamma'].value()}}\n__result__ = str(data)"}}}}
  → You receive the data. You compute the merged values.
  Step 3: {{"tool": "nuke_run_python", "params": {{"code": "import nuke\nwith nuke.Undo('Merged Grade'):\n    g = nuke.createNode('Grade', inpanel=False)\n    g['white'].setValue(1.3)\n    g['gamma'].setValue(0.95)\n    __result__ = 'Created merged Grade'"}}}}
  Step 4: {{"tool": "done", "params": {{"summary": "Created merged Grade with combined values"}}}}

PYTHON CODING RULES (for nuke_run_python):
- KEEP CODE SHORT — max 20 lines per call. Use the multi-step loop instead.
- Create nodes: n = nuke.createNode('NodeClass', inpanel=False)
- NEVER pass xpos/ypos as arguments to nuke.createNode().
- Position nodes: n.setXpos(x); n.setYpos(y)
- Reference nodes: n = nuke.toNode('NodeName')
- Set knob: n['knobName'].setValue(value)
- Colors as lists: n['tile_color'].setValue(0xFF0000FF)
- Set __result__ = "..." to return data to the agent.
- Use nuke.Undo("label") context manager for undoable operations.
- Always return gathered data via __result__ so you can use it in the next step.

{self.TOOL_DEFINITIONS}

SESSION CONTEXT:
{nuke_context}
{relevant_skills}

NUKE KNOWLEDGE BASE:
{base_knowledge}
"""
        return prompt

    # ── Conversation Memory ──────────────────────────────────────────────────

    def _trim_memory(self):
        """Keep only the last MAX_MEMORY_TURNS pairs of messages."""
        max_messages = self.MAX_MEMORY_TURNS * 2
        if len(self.messages) > max_messages:
            self.messages = self.messages[-max_messages:]

    def _add_to_memory(self, role: str, content: str):
        self.messages.append({"role": role, "content": content})
        self._trim_memory()

    # ── Logging ──────────────────────────────────────────────────────────────

    def _log_conversation(self, role: str, content: str):
        _project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        log_path = os.path.join(
            _project_root, "logs", "conversations",
            f"{self.conv_id}.txt",
        )
        try:
            with open(log_path, "a", encoding="utf-8") as f:
                ts = datetime.datetime.now().isoformat()
                # Truncate very long content in logs
                log_content = content[:2000] + "..." if len(content) > 2000 else content
                f.write(f"[{ts}] {role}: {log_content}\n")
        except Exception:
            pass

    # ── Main Turn Logic ──────────────────────────────────────────────────────

    def run_turn(self, user_input: str) -> str:
        """
        Run one full agent turn:
          1. Build prompt with context + skills
          2. Send to LLM
          3. Parse response
          4. If tool call → execute → feed result back → repeat from step 2
          5. If done / explain → return final text
        """
        self._log_conversation("User", user_input)
        self._add_to_memory("user", user_input)

        # Build initial message list
        system_prompt = self._build_system_prompt(user_input)
        llm_messages = [{"role": "system", "content": system_prompt}]
        llm_messages.extend(self.messages)

        # ── Explain Mode: just chat ─────────────────────────────────────────
        if self.mode == "explain":
            response = self.backend.chat(llm_messages, force_json=False)
            self._log_conversation("Assistant", response)
            self._add_to_memory("assistant", response)
            return response

        # ── Auto / Preview Mode: tool-call loop ─────────────────────────────
        force_json = True
        all_results = []

        for step in range(self.MAX_TOOL_STEPS):
            # Get LLM response (with retry for bad JSON)
            response, tool_data, error = self._get_and_parse_llm_response(
                llm_messages, force_json
            )
            self._log_conversation("Assistant", response)

            # Failed to get valid JSON after retries
            if error:
                self._add_to_memory("assistant", response)
                return f"⚠ JSON parse failed: {error}\nRaw response: {response[:500]}"

            # ── Preview mode: show but don't execute ────────────────────────
            if self.mode == "preview":
                self._add_to_memory("assistant", response)
                return f"[PREVIEW] Proposed action:\n{json.dumps(tool_data, indent=2)}"

            # ── Check for "done" signal ─────────────────────────────────────
            if isinstance(tool_data, dict) and tool_data.get("tool") == "done":
                summary = tool_data.get("params", {}).get("summary", "Done.")
                self._add_to_memory("assistant", response)
                if all_results:
                    return f"✅ {summary}"
                return summary

            # ── Execute tool(s) ─────────────────────────────────────────────
            if isinstance(tool_data, list):
                results = self.executor.execute_batch(tool_data, response)
            else:
                results = [self.executor.execute(tool_data, response)]

            all_results.extend(results)

            # Build result summary for the LLM
            result_summary = self._format_results_for_llm(results)

            # Feed result back into conversation for next step
            llm_messages.append({"role": "assistant", "content": response})
            llm_messages.append({"role": "user", "content": result_summary})

        # Exhausted max steps
        self._add_to_memory("assistant", response)
        summary_parts = []
        for r in all_results:
            if r["success"]:
                summary_parts.append(f"✅ {r['tool']}: {r.get('result', 'OK')}")
            else:
                summary_parts.append(f"❌ {r['tool']}: {r.get('error', 'failed')}")

        return (
            f"Completed {len(all_results)} operations "
            f"(max steps reached):\n" + "\n".join(summary_parts)
        )

    # ── LLM Response Parsing with Retry ──────────────────────────────────────

    def _get_and_parse_llm_response(
        self, messages: list, force_json: bool
    ) -> Tuple[str, Any, str]:
        """
        Get LLM response and parse JSON, with automatic retry on failure.
        Detects truncation specifically and issues a targeted retry prompt
        that tells the LLM to use the multi-step gather→apply pattern.

        Returns:
            (raw_response, parsed_tool_data, error_string)
            - On success: (raw, data, "")
            - On failure: (raw, None, "error description")
        """
        response = self.backend.chat(messages, force_json=force_json)

        for attempt in range(self.MAX_JSON_RETRIES):
            tool_data, parse_error = extract_json(response)

            if tool_data is not None:
                # Validate tool call structure
                valid, val_error = validate_tool_call(
                    tool_data if isinstance(tool_data, list) else tool_data
                )
                # Allow "done" signal without strict validation
                if valid or (isinstance(tool_data, dict) and tool_data.get("tool") == "done"):
                    return response, tool_data, ""

                parse_error = val_error

            # ── Build retry prompt ──────────────────────────────────────────
            is_truncated = parse_error.startswith(TRUNCATED_ERROR_PREFIX)

            print(f"  [!] JSON attempt {attempt + 1}/{self.MAX_JSON_RETRIES} "
                  f"failed: {'TRUNCATED' if is_truncated else parse_error[:100]}")

            if is_truncated:
                # Truncation-specific retry: force multi-step approach
                retry_prompt = (
                    "ERROR: Your response was TRUNCATED — the code was too long "
                    "and the output was cut off before the JSON could close.\n\n"
                    "You MUST use the MULTI-STEP approach instead:\n"
                    "Step 1: Write a SHORT (under 15 lines) nuke_run_python to "
                    "GATHER data from existing nodes. Store results in __result__.\n"
                    "Step 2: I will give you the gathered data. Then you compute values.\n"
                    "Step 3: Write another SHORT nuke_run_python to CREATE/MODIFY "
                    "nodes with hardcoded computed values.\n\n"
                    "START WITH STEP 1 NOW — just gather data, nothing else.\n"
                    "Output a short JSON tool call — max 15 lines of Python code."
                )
            else:
                retry_prompt = (
                    f"Your previous response was not valid JSON. Error: {parse_error}\n"
                    f"You MUST output ONLY a valid JSON object like: "
                    f'{{"tool": "tool_name", "params": {{...}}}}\n'
                    f"Keep nuke_run_python code SHORT (under 15 lines).\n"
                    f"Original user query: {messages[-1]['content']}"
                )

            messages = messages + [
                {"role": "assistant", "content": response[:500] + "...(truncated)"
                 if is_truncated else response},
                {"role": "user", "content": retry_prompt},
            ]
            response = self.backend.chat(messages, force_json=True)

        return response, None, f"Failed after {self.MAX_JSON_RETRIES} retries"

    def _format_results_for_llm(self, results: list) -> str:
        """Format execution results as a message for the LLM to process."""
        parts = ["Tool execution results:"]
        for r in results:
            if r["success"]:
                parts.append(
                    f"  ✓ {r['tool']}: {json.dumps(r.get('result', 'OK'), default=str)}"
                )
            else:
                parts.append(f"  ✗ {r['tool']} FAILED: {r.get('error', 'unknown')}")

        parts.append(
            "\nIf you need to do more, output another tool call. "
            'If you are done, output: {"tool": "done", "params": {"summary": "..."}}'
        )
        return "\n".join(parts)
