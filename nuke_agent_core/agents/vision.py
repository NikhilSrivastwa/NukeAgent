"""
core/agents/vision.py — Analyzes comp screenshots and viewer captures.
"""
import logging
from typing import List, Optional

from ..routing.router import AgentRole
from ..vision_util import encode_image_as_data_url
from .base import AgentBase

logger = logging.getLogger("nukeagent")

VISION_SYSTEM = """You are the Vision Agent for NukeAgent — a senior VFX compositing TD.

Analyze the provided image(s) from a Nuke comp or viewer. Output concise technical observations:

1. Visible issues (color, edges, key, integration, noise, banding)
2. Likely node-level causes in Nuke terms
3. Suggested fixes (specific nodes/knobs, not vague advice)

If DAG context is provided, relate observations to named nodes when possible.
Output plain text (not JSON). Keep under 400 words unless the user asked for detail.
"""


class VisionAgent(AgentBase):
    role = AgentRole.VISION

    def __init__(self, router, config: dict):
        super().__init__(router)
        self.config = config
        vis_cfg = config.get("vision", {})
        self.enabled = vis_cfg.get("enabled", True)

    @property
    def supports_images(self) -> bool:
        return getattr(self.backend, "supports_vision", False)

    def analyze(
        self,
        user_query: str,
        image_paths: List[str],
        dag_summary: str = "",
        nuke_context: str = "",
    ) -> str:
        if not self.enabled or not image_paths:
            return ""

        user_text = (
            f"USER REQUEST:\n{user_query}\n\n"
            f"{nuke_context}\n"
            f"{dag_summary}\n"
            "Describe what you see and actionable compositing fixes."
        )

        if not self.supports_images:
            paths_list = "\n".join(f"  - {p}" for p in image_paths)
            return (
                "--- Vision (paths only — model does not support images) ---\n"
                f"Images attached but not analyzed:\n{paths_list}\n"
            )

        print(f"  👁 Vision Agent ({len(image_paths)} image(s))...")

        messages = [
            {"role": "system", "content": VISION_SYSTEM},
            {"role": "user", "content": user_text},
        ]

        try:
            text = self.backend.chat_with_images(messages, image_paths)
            return "--- Vision Analysis ---\n" + text.strip() + "\n"
        except Exception as e:
            logger.warning("Vision analysis failed: %s", e)
            return f"--- Vision Analysis failed: {e} ---\n"
