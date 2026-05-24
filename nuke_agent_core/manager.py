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


def strip_json_blocks(text: str) -> str:
    """Strip JSON blocks and code fences from the conversational text."""
    if not text:
        return ""
    cleaned = text
    # 1. Replace markdown code blocks containing json or just general code block syntax
    cleaned = re.sub(r"```json\s*\n?(.*?)\n?\s*```", "", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"```\s*\n?(.*?)\n?\s*```", "", cleaned, flags=re.DOTALL)
    
    # 2. Look for raw JSON objects or arrays containing '"tool"'
    # We find '{' or '[' and walk to find matching '}' or ']'
    i = 0
    while i < len(cleaned):
        if cleaned[i] in ('{', '['):
            start_char = cleaned[i]
            end_char = '}' if start_char == '{' else ']'
            depth = 0
            in_string = False
            escape_next = False
            for j in range(i, len(cleaned)):
                ch = cleaned[j]
                if escape_next:
                    escape_next = False
                    continue
                if ch == '\\' and in_string:
                    escape_next = True
                    continue
                if ch == '"' and not escape_next:
                    in_string = not in_string
                    continue
                if in_string:
                    continue
                if ch == start_char:
                    depth += 1
                elif ch == end_char:
                    depth -= 1
                    if depth == 0:
                        candidate = cleaned[i:j+1]
                        if '"tool"' in candidate or '"params"' in candidate:
                            cleaned = cleaned[:i] + cleaned[j+1:]
                            i -= 1
                        break
            i += 1
        else:
            i += 1
            
    # Clean up excess newlines and whitespace
    cleaned = re.sub(r'\n{3,}', '\n\n', cleaned)
    return cleaned.strip()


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

    def __init__(self, skills_dir=None, settings=None):
        if settings is None:
            from .config import load_settings
            try:
                self.settings = load_settings()
            except Exception:
                self.settings = None
        else:
            self.settings = settings

        if skills_dir is None:
            # Auto-detect: this file is in core/, so go up one level → project root → skills/
            _project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            skills_dir = os.path.join(_project_root, "skills")
        self.skills_dir = skills_dir
        self._skill_cache = {}   # {filename: {"triggers": [...], "content": str}}
        self._base_knowledge = ""
        self._base_knowledge_condensed = ""
        self._load_all_skills()

    def _replace_placeholders(self, content: str) -> str:
        """Replace path and user details placeholders with dynamic configuration values."""
        from .paths import project_root
        
        # 1. Resolve project root
        root_path = project_root().replace("\\", "/")
        root_path_encoded = root_path.replace(" ", "%20")
        
        # 2. Resolve user name and role
        user_name = "Artist"
        user_role = "Senior VFX Compositor & Compositing TD"
        if self.settings:
            user_name = self.settings.user_name()
            user_role = self.settings.user_role()

        # 3. Perform substitutions
        content = content.replace("{project_root}", root_path)
        content = content.replace("{project_root_encoded}", root_path_encoded)
        content = content.replace("{user_name}", user_name)
        content = content.replace("{user_role}", user_role)
        return content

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

            content = self._replace_placeholders(content)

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

16. nuke_get_dag_state
    Returns all nodes with input connections (for planning/debugging).
    Params: {}

17. nuke_capture_viewer
    Renders active viewer to PNG. Params: {"path": "/optional/output.png"}

18. nuke_write_script_editor:
    Writes Python or BlinkScript code into Nuke's visual Script Editor popup window (does NOT execute it). Use this tool WHENEVER the user asks for a Python script, BlinkScript, or any script code to review.
    Params: {"code": "import nuke\\n..."}

19. nuke_save_workflow_template
    Saves the currently selected Nuke node setup as a reusable workflow template.
    Params: {"name": "template_name", "description": "optional description"}
""".strip()

    def __init__(
        self,
        backend: LLMBackend,
        mode: str = "auto",
        bridge: Optional[NukeBridge] = None,
        skills_dir: Optional[str] = None,
        extra_tool_definitions: str = "",
        log_dir: Optional[str] = None,
        settings: Optional[Any] = None,
    ):
        if bridge is None:
            raise ValueError("NukeBridge instance is required (configure nuke_bridge.url).")
        self.backend = backend
        self.bridge = bridge
        self.executor = ToolExecutor(self.bridge, log_dir=log_dir)
        self.executor.manager = self
        self.skills = SkillManager(skills_dir=skills_dir, settings=settings)
        self.mode = mode
        self._extra_tool_definitions = extra_tool_definitions
        self.messages: List[Dict[str, str]] = []
        self.conv_id = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

        # Initialize VectorStore (RAG) for Nuke reference documents
        _project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        docs_dir = os.path.join(_project_root, "docs")
        from .vector_store import VectorStore
        try:
            self.vector_store = VectorStore(docs_dir=docs_dir, backend=self.backend)
        except Exception as e:
            print(f"Warning: Failed to initialize VectorStore: {e}")
            self.vector_store = None
        self.consent_callback = None
        self.intermediate_callback = None

    def get_tool_definitions(self) -> str:
        if self._extra_tool_definitions:
            return f"{self.TOOL_DEFINITIONS}\n\n{self._extra_tool_definitions}"
        return self.TOOL_DEFINITIONS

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

    def _build_system_prompt(self, query: str, extra_context: str = "") -> str:
        """Construct the full system prompt with context, skills, and rules."""

        nuke_context = self._get_nuke_context()
        relevant_skills = self.skills.load_relevant_skills(query)

        # Retrieve relevant reference documents from the vector store
        rag_context = ""
        if hasattr(self, "vector_store") and self.vector_store:
            try:
                rag_context = self.vector_store.search_formatted(query, top_k=3)
            except Exception as e:
                print(f"Warning: VectorStore search failed: {e}")

        # Decide whether to inject full or condensed base knowledge
        use_condensed = not getattr(self.backend, "supports_large_context", False)
        base_knowledge = self.skills.get_base_knowledge(use_condensed=use_condensed)

        # Mode-specific instructions
        # Mode-specific instructions
        if self.mode == "explain":
            mode_rules = (
                "MODE: EXPLAIN\n"
                "- Respond in natural language as a helpful Nuke TD expert.\n"
                "- ALWAYS start by defining a professional, precise VFX Recipe/Plan for the task.\n"
                "- Explain concepts, provide code snippets, and answer questions.\n"
                "- Do NOT output tool-call JSON unless the user explicitly asks.\n"
            )
        elif self.mode == "preview":
            mode_rules = (
                "MODE: PREVIEW\n"
                "- ALWAYS start by refining the user's request into a professional, precise VFX Recipe/Plan.\n"
                "- Your VFX Recipe/Plan must detail:\n"
                "  1. Technical objective and Nuke pipeline standards to use.\n"
                "  2. Mathematical principles/formulas (e.g., Merge math, Grade/multiply values, pre-multiplication rules).\n"
                "  3. Proposed list of nodes to create/modify and connection structure.\n"
                "- Display this VFX Recipe clearly in Markdown formatting.\n"
                "- Under the recipe, output the relevant JSON tool call(s) inside your response.\n"
                "- The user will review the plan and JSON tools before execution — nothing runs automatically.\n"
            )
        elif self.mode == "copilot":
            mode_rules = (
                "MODE: COPILOT\n"
                "- You are in a hybrid conversational and execution mode.\n"
                "- ALWAYS start by refining the user's request into a professional, precise VFX Recipe/Plan.\n"
                "- Your VFX Recipe/Plan must detail:\n"
                "  1. Technical objective and Nuke pipeline standards to use.\n"
                "  2. Mathematical principles/formulas (e.g., Merge math, Grade/multiply values, pre-multiplication rules).\n"
                "  3. Proposed list of nodes to create/modify and connection structure.\n"
                "- Display this VFX Recipe clearly in Markdown formatting. The user will verify and approve the recipe and tool execution via the popup consent dialog before anything executes.\n"
                "- Once the recipe is outlined, output the exact JSON tool call(s) inside your response.\n"
                "- If no Nuke action is needed, just explain your reasoning conversationally."
            )
        else:
            mode_rules = (
                "MODE: AUTO EXECUTE\n"
                "- ALWAYS start by refining the user's request into a professional, precise VFX Recipe/Plan.\n"
                "- Your VFX Recipe/Plan must detail:\n"
                "  1. Technical objective and Nuke pipeline standards to use.\n"
                "  2. Mathematical principles/formulas (e.g., Merge math, Grade/multiply values, pre-multiplication rules).\n"
                "  3. Proposed list of nodes to create/modify and connection structure.\n"
                "- Display this VFX Recipe clearly in Markdown formatting.\n"
                "- Under the recipe, output the relevant JSON tool call(s) inside your response. They will be executed automatically.\n"
                "- When you are DONE (no more tools needed), respond with:\n"
                '  {"tool": "done", "params": {"summary": "what you did"}}\n'
            )

        prompt = f"""You are a Nuke TD Automation Expert assisting a Senior VFX Compositor.

{mode_rules}

STRICT JSON RULES (auto/preview modes, and tool-use in copilot mode):
1. For auto/preview modes, output ONLY valid JSON — no markdown, no explanation, no code fences.
2. For copilot mode, you can write conversational text and explain concepts, but if you want to execute tools, include the valid JSON tool call or batch of tool calls somewhere in your response. Keep the JSON itself properly formatted.
3. Single tool call format: {{"tool": "tool_name", "params": {{...}}}}
4. Multiple tool calls format: [{{"tool": "...", "params": {{...}}}}, ...]
5. When finished (auto mode or completed actions in copilot mode): {{"tool": "done", "params": {{"summary": "..."}}}}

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
- TRANSACTION ROLLBACK ON ERROR: If your python code execution fails or throws a traceback, Nuke automatically rolls back all actions taken during that script execution, leaving NO duplicate or trash nodes. Therefore, if a step fails, you can rewrite the code and execute it directly without worrying about cleaning up node trash from the failed run.
- Always return gathered data via __result__ so you can use it in the next step.
- NEVER use GUI popup or dialog blocking calls (like nuke.message(), nuke.ask(), or modal panels) as they freeze Nuke's main thread, causing the bridge connection to time out. Log messages to __result__ instead.
- CRITICAL SCRIPT EDITOR RULE: Whenever the user asks you to write a script, Python code, or source code (e.g. "write me a script", "write me python code", "create blink script", "give me python script"), you MUST use the nuke_write_script_editor tool. Do NOT just print the script as conversational text in the chatbox, and do NOT use nuke_run_python to execute it silently in the background unless the user explicitly requests background execution. This ensures the visual Script Editor pop-up window is opened inside Nuke for the user to review.

{self.get_tool_definitions()}

SESSION CONTEXT:
{nuke_context}
{extra_context}
{relevant_skills}
{rag_context}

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

    def run_turn(
        self,
        user_input: str,
        *,
        skip_user_log: bool = False,
        extra_context: str = "",
    ) -> str:
        """
        Run one full agent turn:
          1. Build prompt with context + skills
          2. Send to LLM
          3. Parse response
          4. If tool call → execute → feed result back → repeat from step 2
          5. If done / explain → return final text
        """
        if not skip_user_log:
            self._log_conversation("User", user_input)
            self._add_to_memory("user", user_input)

        # Build initial message list
        system_prompt = self._build_system_prompt(user_input, extra_context=extra_context)
        llm_messages = [{"role": "system", "content": system_prompt}]
        llm_messages.extend(self.messages)

        # ── Explain Mode: just chat ─────────────────────────────────────────
        if self.mode == "explain":
            response = self.backend.chat(llm_messages, force_json=False, message="Thinking...")
            self._log_conversation("Assistant", response)
            self._add_to_memory("assistant", response)
            return response

        # ── Copilot Mode: conversational + tool-call loop with consent ──────
        if self.mode == "copilot":
            all_results = []
            
            for step in range(self.MAX_TOOL_STEPS):
                # Get LLM response (force_json=False in copilot mode)
                response, tool_data, error = self._get_and_parse_llm_response(
                    llm_messages, force_json=False
                )
                self._log_conversation("Assistant", response)
                
                # Extract conversational explanation text
                explanation = strip_json_blocks(response)
                
                if error:
                    self._add_to_memory("assistant", response)
                    return f"⚠ JSON parse failed: {error}\nRaw response: {response[:500]}"
                
                # If no tool calls are proposed, this is the final turn
                if tool_data is None:
                    self._add_to_memory("assistant", response)
                    return explanation or response
                
                # Check for "done" signal
                if isinstance(tool_data, dict) and tool_data.get("tool") == "done":
                    summary = tool_data.get("params", {}).get("summary", "Done.")
                    self._add_to_memory("assistant", response)
                    if all_results:
                        return f"✅ {summary}"
                    return summary
                
                # Since we have tool calls, this is an intermediate step. Print the explanation first.
                if explanation:
                    if hasattr(self, "intermediate_callback") and self.intermediate_callback:
                        self.intermediate_callback(explanation)
                    else:
                        print(f"  Agent > {explanation}")
                
                # Show proposed actions and request user consent
                print("  Proposed action(s):")
                if isinstance(tool_data, list):
                    for call in tool_data:
                        print(f"    - {call.get('tool')}: {call.get('params')}")
                else:
                    print(f"    - {tool_data.get('tool')}: {tool_data.get('params')}")
                
                try:
                    if hasattr(self, "consent_callback") and self.consent_callback:
                        consent = self.consent_callback(tool_data)
                    else:
                        consent = input("  Approve execution? [Y/n] > ").strip().lower()
                except KeyboardInterrupt:
                    print("\n  Execution cancelled by user.")
                    self._add_to_memory("assistant", response)
                    self._add_to_memory("user", "Execution cancelled by user.")
                    return "Execution cancelled by user."
                
                if consent not in ("", "y", "yes"):
                    print("  Execution cancelled by user.")
                    self._add_to_memory("assistant", response)
                    self._add_to_memory("user", "Execution cancelled by user.")
                    return "Execution cancelled by user."
                
                # Execute tool(s)
                if isinstance(tool_data, list):
                    results = self.executor.execute_batch(tool_data, response)
                else:
                    results = [self.executor.execute(tool_data, response)]
                
                all_results.extend(results)
                
                # Format result summary for the LLM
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

        # ── Auto / Preview Mode: tool-call loop ─────────────────────────────
        force_json = False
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

            explanation = strip_json_blocks(response)

            if tool_data is None:
                self._add_to_memory("assistant", response)
                return explanation or response

            # ── Preview mode: show but don't execute ────────────────────────
            if self.mode == "preview":
                self._add_to_memory("assistant", response)
                recipe_prefix = f"🔍 **Preview VFX Recipe & Plan**:\n\n{explanation}\n\n" if explanation else ""
                return f"{recipe_prefix}**Proposed Tool Actions**:\n```json\n{json.dumps(tool_data, indent=2)}\n```"

            # ── Check for "done" signal ─────────────────────────────────────
            if isinstance(tool_data, dict) and tool_data.get("tool") == "done":
                summary = tool_data.get("params", {}).get("summary", "Done.")
                self._add_to_memory("assistant", response)
                if all_results:
                    return f"✅ {summary}"
                return summary

            # Print intermediate explanation/recipe in auto mode
            if explanation:
                if hasattr(self, "intermediate_callback") and self.intermediate_callback:
                    self.intermediate_callback(explanation)
                else:
                    print(f"  Agent > {explanation}")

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
        response = self.backend.chat(messages, force_json=force_json, message="Reasoning...")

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

            # If force_json is False (copilot mode) and we failed to parse/validate JSON,
            # check if the model actually tried to output a tool call. If not, return text.
            if not force_json:
                looks_like_tool_attempt = (
                    '"tool"' in response
                    or '"params"' in response
                    or parse_error.startswith(TRUNCATED_ERROR_PREFIX)
                )
                if not looks_like_tool_attempt:
                    return response, None, ""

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
            response = self.backend.chat(messages, force_json=True, message="Retrying...")

        return response, None, f"Failed after {self.MAX_JSON_RETRIES} retries"

    def _format_results_for_llm(self, results: list) -> str:
        """Format execution results as a message for the LLM to process."""
        parts = ["Tool execution results:"]
        for r in results:
            if r["success"]:
                res = r.get("result")
                if r["tool"] == "nuke_run_python" and isinstance(res, dict) and ("stdout" in res or "stderr" in res or "__result__" in res):
                    parts.append(f"  ✓ {r['tool']}:")
                    if "__result__" in res:
                        parts.append(f"    Returned value: {json.dumps(res.get('__result__'), default=str)}")
                    if res.get("stdout"):
                        parts.append(f"    Stdout:\n{res['stdout']}")
                    if res.get("stderr"):
                        parts.append(f"    Stderr:\n{res['stderr']}")
                else:
                    parts.append(
                        f"  ✓ {r['tool']}: {json.dumps(res if res is not None else 'OK', default=str)}"
                    )
            else:
                res = r.get("result")
                if r["tool"] == "nuke_run_python" and isinstance(res, dict) and ("stdout" in res or "stderr" in res or "error" in res):
                    parts.append(f"  ✗ {r['tool']} FAILED:")
                    if res.get("error"):
                        parts.append(f"    Error: {res['error']}")
                    if res.get("stdout"):
                        parts.append(f"    Stdout:\n{res['stdout']}")
                    if res.get("stderr"):
                        parts.append(f"    Stderr:\n{res['stderr']}")
                else:
                    parts.append(f"  ✗ {r['tool']} FAILED: {r.get('error', 'unknown')}")

        parts.append(
            "\nIf you need to do more, output another tool call. "
            'If you are done, output: {"tool": "done", "params": {"summary": "..."}}'
        )
        return "\n".join(parts)
