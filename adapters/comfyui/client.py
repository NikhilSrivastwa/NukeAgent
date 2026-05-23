"""
adapters/comfyui/client.py — ComfyUI HTTP API (separate API + view URLs).
"""
import json
import logging
import uuid
from typing import Any, Dict, List, Optional

import httpx

logger = logging.getLogger("nukeagent")


class ComfyUIClient:
    """
    ComfyUI integration with two configurable endpoints:
      - api_url: REST API (/prompt, /system_stats, /history)
      - view_url: Web UI base (for user-facing links; may differ from API)
    """

    def __init__(
        self,
        api_url: str,
        view_url: str = "",
        timeout_sec: float = 30.0,
    ):
        if not api_url:
            raise ValueError("ComfyUI api_url is required (config, COMFYUI_API_URL, or autodetect).")
        self.api_url = api_url.rstrip("/")
        self.view_url = (view_url or api_url).rstrip("/")
        self.timeout_sec = timeout_sec

    @classmethod
    def from_settings(cls, settings) -> Optional["ComfyUIClient"]:
        """Build client from Settings (explicit URL or autodetect)."""
        api, view = settings.comfy_resolve_urls()
        if not api:
            return None
        return cls(api_url=api, view_url=view, timeout_sec=settings.comfy_timeout())

    def _api(self, path: str) -> str:
        return f"{self.api_url}{path}"

    def view_link(self, subpath: str = "") -> str:
        sub = subpath if subpath.startswith("/") else f"/{subpath}" if subpath else ""
        return f"{self.view_url}{sub}"

    def is_connected(self) -> bool:
        try:
            with httpx.Client(timeout=self.timeout_sec) as client:
                r = client.get(self._api("/system_stats"))
                return r.status_code == 200
        except Exception:
            return False

    def get_system_stats(self) -> Dict[str, Any]:
        with httpx.Client(timeout=self.timeout_sec) as client:
            r = client.get(self._api("/system_stats"))
            r.raise_for_status()
            return r.json()

    def queue_prompt(
        self,
        workflow: Dict[str, Any],
        client_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        client_id = client_id or str(uuid.uuid4())
        payload = {"prompt": workflow, "client_id": client_id}
        with httpx.Client(timeout=self.timeout_sec) as client:
            r = client.post(self._api("/prompt"), json=payload)
            r.raise_for_status()
            data = r.json()
            prompt_id = data.get("prompt_id")
            if not prompt_id:
                raise RuntimeError(f"ComfyUI did not return prompt_id: {data}")
            logger.info("ComfyUI queued prompt_id=%s", prompt_id)
            return {
                "prompt_id": prompt_id,
                "client_id": client_id,
                "view_url": self.view_link(),
                "api_url": self.api_url,
            }

    def queue_workflow_file(self, workflow_path: str) -> Dict[str, Any]:
        with open(workflow_path, "r", encoding="utf-8") as f:
            workflow = json.load(f)
        if "prompt" in workflow and isinstance(workflow["prompt"], dict):
            workflow = workflow["prompt"]
        return self.queue_prompt(workflow)

    def get_history(self, prompt_id: str) -> Dict[str, Any]:
        with httpx.Client(timeout=self.timeout_sec) as client:
            r = client.get(self._api(f"/history/{prompt_id}"))
            r.raise_for_status()
            return r.json()

    def list_queue(self) -> Dict[str, Any]:
        with httpx.Client(timeout=self.timeout_sec) as client:
            r = client.get(self._api("/queue"))
            r.raise_for_status()
            return r.json()

    def health_report(self) -> str:
        lines = [
            f"ComfyUI API: {self.api_url}",
            f"ComfyUI View: {self.view_url}",
        ]
        if self.api_url != self.view_url:
            lines.append("(API and view URLs differ)")
        if not self.is_connected():
            lines.append("Status: offline")
            return "\n".join(lines)
        try:
            stats = self.get_system_stats()
            lines.append("Status: online")
            lines.append(json.dumps(stats, indent=2)[:500])
        except Exception as e:
            lines.append(f"Status: reachable, stats error: {e}")
        return "\n".join(lines)
