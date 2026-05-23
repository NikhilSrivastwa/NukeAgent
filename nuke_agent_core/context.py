"""
core/context.py — Unified Nuke session context (DAG, vision, selection).
"""
import logging
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .bridge import NukeBridge
from .paths import project_root
from .settings import Settings

logger = logging.getLogger("nukeagent")


@dataclass
class SessionContext:
    nuke_status: str = ""
    dag_summary: str = ""
    vision_notes: str = ""
    image_paths: List[str] = field(default_factory=list)

    def to_prompt_block(self) -> str:
        parts = []
        if self.nuke_status:
            parts.append(self.nuke_status)
        if self.dag_summary:
            parts.append(self.dag_summary)
        if self.vision_notes:
            parts.append(self.vision_notes)
        return "\n".join(parts)


class SessionContextBuilder:
    """Gathers bridge state, DAG topology, and optional vision analysis."""

    def __init__(self, bridge: NukeBridge, config: Dict[str, Any], vision_agent=None, dag_tracker=None):
        self.bridge = bridge
        self.config = config
        self.settings = Settings(config)
        self.vision_agent = vision_agent
        self.dag_tracker = dag_tracker
        ctx_cfg = config.get("context", {})
        self.include_dag = ctx_cfg.get("include_dag", True)
        self.max_dag_nodes = int(ctx_cfg.get("max_dag_nodes", 80))
        vis_cfg = config.get("vision", {})
        self.vision_enabled = vis_cfg.get("enabled", True)
        self.auto_capture_viewer = vis_cfg.get("auto_capture_viewer", True)
        self.screenshots_dir = self.settings.screenshots_dir()

    def build(self, user_query: str, base_nuke_context: str = "") -> SessionContext:
        ctx = SessionContext(nuke_status=base_nuke_context)

        if self.include_dag and self.bridge.is_connected():
            ctx.dag_summary = self._fetch_dag_summary()

        if self.vision_enabled and self.vision_agent:
            image_paths = self._resolve_images(user_query)
            ctx.image_paths = image_paths
            if image_paths:
                ctx.vision_notes = self.vision_agent.analyze(
                    user_query=user_query,
                    image_paths=image_paths,
                    dag_summary=ctx.dag_summary,
                    nuke_context=base_nuke_context,
                )

        return ctx

    def _fetch_dag_summary(self) -> str:
        if self.dag_tracker:
            dag_summary = self.dag_tracker.get_dag_summary(self.max_dag_nodes)
            selection_summary = self.dag_tracker.get_selected_nodes_summary()
            return dag_summary + "\n" + selection_summary

        resp = self.bridge.call_safe("nuke_get_dag_state")
        if not resp.get("success"):
            return ""

        data = resp.get("result") or {}
        nodes = data.get("nodes", [])
        total = data.get("node_count", len(nodes))

        if not nodes:
            return "DAG: empty script.\n"

        if len(nodes) > self.max_dag_nodes:
            nodes = nodes[: self.max_dag_nodes]
            truncated = True
        else:
            truncated = False

        lines = [f"DAG SUMMARY ({total} nodes):"]
        for n in nodes:
            inp = n.get("inputs", {})
            conn = ""
            if inp:
                pairs = [f"{k}←{v}" for k, v in sorted(inp.items(), key=lambda x: int(x[0]))]
                conn = f" | inputs: {', '.join(pairs)}"
            lines.append(f"  - {n.get('name')} ({n.get('class')}){conn}")

        if truncated:
            lines.append(f"  ... ({total - self.max_dag_nodes} more nodes omitted)")

        return "\n".join(lines) + "\n"

    def _resolve_images(self, user_query: str) -> List[str]:
        from .vision_util import extract_image_paths, wants_viewer_capture

        paths = extract_image_paths(user_query)

        if paths:
            return paths

        if not self.auto_capture_viewer or not wants_viewer_capture(user_query):
            return []

        if not self.bridge.is_connected():
            return []

        os.makedirs(self.screenshots_dir, exist_ok=True)
        from datetime import datetime

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = os.path.join(self.screenshots_dir, f"viewer_{stamp}.png")
        resp = self.bridge.call_safe("nuke_capture_viewer", {"path": out_path})
        if resp.get("success") and resp.get("result", {}).get("path"):
            path = resp["result"]["path"]
            if os.path.isfile(path):
                logger.info("Captured viewer to %s", path)
                return [os.path.abspath(path)]

        return []