"""
core/orchestrator.py — Multi-agent orchestration over NukeManager.
"""
import json
import logging
import re
import threading
import time
from typing import Any, Dict, List, Optional

from adapters.comfyui.agent import COMFY_TOOL_DEFINITIONS, ComfyToolAgent
from adapters.comfyui.client import ComfyUIClient

from .agents.coder import CoderAgent
from .agents.memory import MemoryAgent
from .agents.planner import PlannerAgent
from .agents.validator import ValidatorAgent
from .agents.vision import VisionAgent
from .bridge import NukeBridge
from .config import load_config
from .context import SessionContextBuilder
from .manager import NukeManager, strip_json_blocks
from .dag_tracker import DAGStateTracker
from .routing.router import AgentRole, ModelRouter
from .settings import Settings

logger = logging.getLogger("nukeagent")

COMPLEX_KEYWORDS = re.compile(
    r"\b(setup|build|network|template|workflow|comp|composite|"
    r"keying|relight|aov|multipass|gizmo|backdrop|organize|"
    r"projection|tracker|shuffle|deep|comfyui|comfy)\b",
    re.IGNORECASE,
)


class NukeOrchestrator:
    """Routes turns through monolith (v2.0) or multi-agent pipeline."""

    MAX_STEP_TOOL_ROUNDS = 5

    def __init__(
        self,
        router: ModelRouter,
        mode: str = "auto",
        config: Optional[Dict[str, Any]] = None,
        settings: Optional[Settings] = None,
    ):
        self.config = config or load_config()
        self.settings = settings or Settings(self.config)
        self.router = router
        self.mode = mode
        orch = self.config.get("orchestration", "auto")
        self.orchestration = orch if orch in ("monolith", "multi", "auto") else "auto"

        bridge_url = self.settings.nuke_bridge_url()
        bridge_token = self.settings.nuke_bridge_token()
        bridge = NukeBridge(bridge_url, token=bridge_token)

        extra_tools = ""
        comfy_agent = None
        if self.settings.is_comfy_enabled():
            client = ComfyUIClient.from_settings(self.settings)
            if client:
                comfy_agent = ComfyToolAgent(client, self.settings)
                extra_tools = COMFY_TOOL_DEFINITIONS
                logger.info(
                    "ComfyUI: api=%s view=%s",
                    client.api_url,
                    client.view_url,
                )
            else:
                logger.warning(
                    "comfyui.enabled but no server found "
                    "(set COMFYUI_API_URL or start ComfyUI on :8000 / :8188)."
                )

        coder_backend = router.get_backend(AgentRole.CODER)
        self.manager = NukeManager(
            backend=coder_backend,
            mode=mode,
            bridge=bridge,
            skills_dir=self.settings.skills_dir(),
            extra_tool_definitions=extra_tools,
            log_dir=self.settings.logs_dir(),
            settings=self.settings,
        )
        self.manager.executor.comfy_agent = comfy_agent
        self.comfy_client = comfy_agent.client if comfy_agent else None

        self.planner = PlannerAgent(router)
        self.coder = CoderAgent(router)
        self.validator = ValidatorAgent(router, self.config, self.manager.executor)
        self.memory = MemoryAgent(self.config)
        self.vision = VisionAgent(router, self.config)
        self.dag_tracker = DAGStateTracker(self.manager.bridge)
        self.context_builder = SessionContextBuilder(
            self.manager.bridge, self.config, vision_agent=self.vision, dag_tracker=self.dag_tracker
        )

        # Start the background daemon thread to listen to WebSocket events from Nuke and update DAGStateTracker
        def poll_events_loop(tracker: DAGStateTracker):
            bridge = tracker.bridge
            while True:
                try:
                    if not bridge.is_connected():
                        bridge.force_reconnect_event.clear()
                        logger.debug("Nuke bridge disconnected. Event listener waiting/re-checking in 10 minutes...")
                        bridge.force_reconnect_event.wait(timeout=600.0)
                        continue

                    # Attempt to establish websocket connection
                    ws = bridge.connect_websocket()
                    if not ws:
                        bridge.force_reconnect_event.clear()
                        logger.debug("Failed to connect WebSocket. Retrying in 10 minutes...")
                        bridge.force_reconnect_event.wait(timeout=600.0)
                        continue

                    # Perform full sync on initial connection
                    tracker.sync()

                    while bridge.ws_connected:
                        opcode, payload = bridge.ws_recv()
                        if opcode is None or opcode == 0x8:  # Closed or error
                            break
                        
                        if opcode == 0x1:  # Text frame (JSON event)
                            try:
                                event = json.loads(payload.decode('utf-8'))
                                ev_type = event.get("type")
                                data = event.get("data", {})
                                
                                # Nikhil Srivastwa: Keep event tracking running in background, but disable print statements to avoid terminal clutter.
                                # if ev_type == "node_created":
                                #     print(f"🔔 [Nuke Event] Node created: {data.get('name')} ({data.get('class')})")
                                # elif ev_type == "node_deleted":
                                #     print(f"🔔 [Nuke Event] Node deleted: {data.get('name')}")
                                
                                tracker.apply_events([event], event.get("id", tracker.last_event_id))
                            except Exception as parse_err:
                                logger.debug("Error parsing event payload: %s", parse_err)

                except Exception as e:
                    logger.debug("Error in background WebSocket listener: %s", e)

                # Cleanup on disconnect
                bridge.close_websocket()
                if not bridge.is_connected():
                    bridge.force_reconnect_event.clear()
                    bridge.force_reconnect_event.wait(timeout=600.0)
                else:
                    time.sleep(5.0)

        self.poller_thread = threading.Thread(target=poll_events_loop, args=(self.dag_tracker,), daemon=True)
        self.poller_thread.start()

    @property
    def bridge(self):
        return self.manager.bridge

    def models_status(self) -> str:
        return "Current models:\n" + "\n".join(self.router.model_status_lines())

    def switch_model(self, role: str, model_id: str) -> str:
        """Change LLM model mid-session."""
        role = role.lower().strip()
        model_id = model_id.strip()
        if not model_id:
            return "Usage: /model <openrouter-model-id>  or  /model <role> <id>"

        backend_type = self.config.get("backend", {}).get("type", "openrouter")

        if backend_type == "openrouter":
            if role in ("planner", "coder", "validator", "vision", "all"):
                self.router.set_openrouter_model(role, model_id)
            else:
                self.router.set_openrouter_model("coder", model_id)
                role = "coder"
        elif self.router.shared_backend is not None and hasattr(
            self.router.shared_backend, "model"
        ):
            self.router.shared_backend.model = model_id
            role = "shared"
        else:
            return (
                f"Cannot switch model for backend '{backend_type}' in-session. "
                "Use OpenRouter or restart with a different backend."
            )

        self.manager.backend = self.router.get_backend(AgentRole.CODER)
        if role == "all":
            return f"Switched all roles to: {model_id}\n{self.models_status()}"
        return f"Switched {role} -> {model_id}\n{self.models_status()}"

    def set_mode(self, mode: str) -> str:
        mode = mode.lower().strip()
        if mode not in ("auto", "preview", "explain", "copilot"):
            return f"Unknown mode '{mode}'. Use: auto | preview | explain | copilot"
        self.mode = mode
        self.manager.mode = mode
        return f"Mode set to: {mode}"

    def set_orchestration(self, orch: str) -> str:
        orch = orch.lower().strip()
        if orch not in ("auto", "multi", "monolith"):
            return f"Unknown orchestration '{orch}'. Use: auto | multi | monolith"
        self.orchestration = orch
        return f"Orchestration set to: {orch}"

    def handle_session_command(self, line: str) -> Optional[str]:
        """Return response if line is a session command, else None."""
        from .repl_commands import HELP_TEXT, VALID_ROLES, parse_slash_command

        is_cmd, name, args = parse_slash_command(line)
        if not is_cmd:
            return None

        if name in ("help", "?"):
            return HELP_TEXT

        if name == "models":
            return self.models_status()

        if name == "model":
            if not args:
                return "Usage: /model <model-id>  or  /model <role> <model-id>"
            if len(args) == 1:
                return self.switch_model("coder", args[0])
            if args[0].lower() in VALID_ROLES:
                return self.switch_model(args[0].lower(), " ".join(args[1:]))
            return self.switch_model("coder", args[0])

        if name == "mode":
            if not args:
                return f"Current mode: {self.mode}\nUse: /mode auto|preview|explain|copilot"
            return self.set_mode(args[0])

        if name == "skills":
            return self.list_skills_command()

        if name in ("orch", "orchestration"):
            if not args:
                return f"Current orchestration: {self.orchestration}"
            return self.set_orchestration(args[0])

        return f"Unknown command '/{name}'. Type /help for options."

    def list_skills_command(self) -> str:
        """List all loaded skills and their triggers."""
        cache = self.manager.skills._skill_cache
        if not cache:
            return "No skills loaded."
            
        lines = ["Available Skills (matched dynamically by trigger keywords):"]
        for filename, skill in sorted(cache.items()):
            triggers_str = ", ".join(skill.get("triggers", []))
            lines.append(f"  • {filename}  — Triggers: {triggers_str}")
        return "\n".join(lines)

    def run_turn(self, user_input: str) -> str:
        # Clear executed actions at start of turn
        self.manager.executor.executed_actions = []

        # Check for matching past successful workflow
        match = self.memory.find_best_match(user_input)
        if match:
            print(f"  🧠 [Memory Match] Found matching past workflow: '{match['goal']}'")
            
            consent = "no"
            if self.manager.consent_callback:
                # Prompt user in GUI via consent callback passing a replay dictionary
                consent = self.manager.consent_callback({
                    "tool": "replay_workflow",
                    "params": {"goal": match["goal"], "summary": match["summary"]}
                })
            else:
                # CLI fallback
                print(f"\n  [Memory Match] It looks like you want to execute a past workflow:")
                print(f"    Goal: {match['goal']}")
                print(f"    Summary: {match['summary']}")
                try:
                    choice = input("  Would you like to replay this past workflow? [Y/n] > ").strip().lower()
                    consent = "yes" if choice in ("", "y", "yes") else "no"
                except KeyboardInterrupt:
                    consent = "no"

            if consent == "yes":
                print(f"  Replaying {len(match['actions'])} actions from episodic memory...")
                results = self.manager.executor.execute_batch(match["actions"])
                summary_parts = []
                for r in results:
                    if r["success"]:
                        summary_parts.append(f"✅ {r['tool']}: {r.get('result', 'OK')}")
                    else:
                        summary_parts.append(f"❌ {r['tool']}: {r.get('error', 'failed')}")
                return f"Replayed past workflow '{match['goal']}':\n\n" + "\n".join(summary_parts)
            else:
                print("  Replay declined. Running normal generation.")

        extra_context = self._build_extra_context(user_input)

        if self.mode in ("explain", "copilot"):
            response = self.manager.run_turn(user_input, extra_context=extra_context)
            # Save monolith/copilot successful episodes
            actions = self.manager.executor.executed_actions
            if actions:
                self.memory.save_episode(
                    conv_id=self.manager.conv_id,
                    query=user_input,
                    goal=user_input,
                    summary=strip_json_blocks(response) or f"Executed {len(actions)} actions to fulfill request.",
                    actions=actions,
                    success=True
                )
            return response

        if self.orchestration == "monolith":
            response = self.manager.run_turn(user_input, extra_context=extra_context)
            actions = self.manager.executor.executed_actions
            if actions:
                self.memory.save_episode(
                    conv_id=self.manager.conv_id,
                    query=user_input,
                    goal=user_input,
                    summary=strip_json_blocks(response) or f"Executed {len(actions)} actions to fulfill request.",
                    actions=actions,
                    success=True
                )
            return response

        if self.orchestration == "auto" and not self._is_complex_task(user_input):
            response = self.manager.run_turn(user_input, extra_context=extra_context)
            actions = self.manager.executor.executed_actions
            if actions:
                self.memory.save_episode(
                    conv_id=self.manager.conv_id,
                    query=user_input,
                    goal=user_input,
                    summary=strip_json_blocks(response) or f"Executed {len(actions)} actions to fulfill request.",
                    actions=actions,
                    success=True
                )
            return response

        return self._run_multi_agent_turn(user_input, extra_context)

    def run_comfy_workflow(self, workflow_path: str) -> str:
        if not self.manager.executor.comfy_agent:
            return "ComfyUI is not enabled or COMFYUI_API_URL is not configured."
        result = self.manager.executor.comfy_agent.execute(
            "comfy_queue_workflow",
            {"workflow_file": workflow_path},
        )
        if result.get("success"):
            data = result.get("result", {})
            view = data.get("view_url", "")
            pid = data.get("prompt_id", "")
            return f"Queued ComfyUI workflow.\n  prompt_id: {pid}\n  view: {view}"
        return f"ComfyUI error: {result.get('error', 'unknown')}"

    def _build_extra_context(self, user_input: str) -> str:
        memory_text = self.memory.search(user_input)
        base_nuke = self.manager._get_nuke_context()
        session = self.context_builder.build(user_input, base_nuke_context=base_nuke)
        blocks = [memory_text, session.to_prompt_block()]
        return "\n".join(b for b in blocks if b.strip())

    def _is_complex_task(self, query: str) -> bool:
        if len(query) > 100:
            return True
        if COMPLEX_KEYWORDS.search(query):
            return True
        skills = self.manager.skills.load_relevant_skills(query)
        return bool(skills.strip())

    def _run_multi_agent_turn(self, user_input: str, extra_context: str = "") -> str:
        self.manager._log_conversation("User", user_input)
        self.manager._add_to_memory("user", user_input)
        nuke_context = extra_context or self.manager._get_nuke_context()
        skills_text = self.manager.skills.load_relevant_skills(user_input)

        print("  📋 Planner Agent...")
        plan = self.planner.create_plan(
            user_query=user_input,
            nuke_context=nuke_context,
            skills_text=skills_text,
            memory_text="",
            tool_definitions=self.manager.get_tool_definitions(),
        )
        if not plan:
            print("  ⚠ Planner failed — falling back to monolith.")
            return self.manager.run_turn(user_input, skip_user_log=True)

        print(f"  📋 Plan ({len(plan.steps)} steps):\n{plan.summary()}")

        if self.mode == "preview":
            preview = {
                "plan": plan.to_dict(),
                "note": "Preview mode — plan only; run in auto to execute.",
            }
            return f"[MULTI-AGENT PREVIEW]\n{json.dumps(preview, indent=2)}"

        all_results: List[Dict[str, Any]] = []
        step_conversation: List[Dict[str, str]] = []

        for idx, step in enumerate(plan.steps, start=1):
            print(f"  🔧 Step {idx}/{len(plan.steps)}: {step.intent[:60]}...")
            prior = self._format_prior_results(all_results)
            system = self.coder.build_step_system_prompt(
                mode=self.mode,
                tool_definitions=self.manager.get_tool_definitions(),
                nuke_context=nuke_context,
                step_intent=step.intent,
                plan_goal=plan.goal,
                step_index=idx,
                total_steps=len(plan.steps),
                prior_results=prior,
            )

            step_done = False
            for _ in range(self.MAX_STEP_TOOL_ROUNDS):
                messages = self.coder.build_messages(system, step_conversation)
                response, tool_data, error = self.manager._get_and_parse_llm_response(
                    messages, force_json=True
                )
                self.manager._log_conversation("Coder", response)

                if error:
                    return f"⚠ Step {idx} JSON failed: {error}"

                if isinstance(tool_data, dict) and tool_data.get("tool") == "done":
                    step_done = True
                    step_conversation.append({"role": "assistant", "content": response})
                    break

                approved, reason = self.validator.validate(
                    tool_data, step.intent, self.mode
                )
                if not approved:
                    step_conversation.append({"role": "assistant", "content": response})
                    step_conversation.append({
                        "role": "user",
                        "content": f"Validator rejected: {reason}. Fix and retry.",
                    })
                    continue

                if isinstance(tool_data, list):
                    results = self.manager.executor.execute_batch(tool_data, response)
                else:
                    results = [self.manager.executor.execute(tool_data, response)]

                all_results.extend(results)
                result_summary = self.manager._format_results_for_llm(results)
                step_conversation.append({"role": "assistant", "content": response})
                step_conversation.append({"role": "user", "content": result_summary})

                failures = [r for r in results if not r.get("success")]
                if failures:
                    print(f"  ⚠ Step {idx} had {len(failures)} failed tool(s)")

            if not step_done and idx < len(plan.steps):
                print(f"  ⚠ Step {idx} did not signal done — continuing plan.")

        summary = self._build_final_summary(plan, all_results)
        self.manager._add_to_memory("assistant", summary)
        self.memory.save_episode(
            conv_id=self.manager.conv_id,
            query=user_input,
            goal=plan.goal,
            summary=summary,
            plan=plan.to_dict(),
            actions=self.manager.executor.executed_actions,
            success=any(r.get("success") for r in all_results) if all_results else False,
        )
        return summary

    def _format_prior_results(self, results: List[Dict[str, Any]]) -> str:
        if not results:
            return "PRIOR STEP RESULTS: none yet.\n"
        lines = ["PRIOR STEP RESULTS:"]
        for r in results[-8:]:
            status = "ok" if r.get("success") else "FAIL"
            lines.append(f"  - {r.get('tool')}: {status}")
        return "\n".join(lines) + "\n"

    def _build_final_summary(self, plan, results: List[Dict[str, Any]]) -> str:
        ok = sum(1 for r in results if r.get("success"))
        fail = len(results) - ok
        lines = [
            f"✅ Multi-agent run complete: {plan.goal}",
            f"   Plan steps: {len(plan.steps)} | Tools run: {len(results)} "
            f"({ok} ok, {fail} failed)",
        ]
        for r in results[-5:]:
            if r.get("success"):
                lines.append(f"   ✓ {r.get('tool')}")
            else:
                lines.append(f"   ✗ {r.get('tool')}: {r.get('error', '?')[:80]}")
        return "\n".join(lines)
