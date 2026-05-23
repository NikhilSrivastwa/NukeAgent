"""
core/settings.py — Resolve URLs and paths from config + environment.

Sensible defaults match original NukeAgent behavior where noted (e.g. bridge :9876).
"""
import os
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from .paths import project_root

# Original v2.0 bridge listen target when env/config omit an explicit URL
DEFAULT_NUKE_BRIDGE_URL = "http://127.0.0.1:9876"

# Public API endpoints — used only when env + config are empty (interactive .bat flow)
_PROVIDER_URL_FALLBACKS = {
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
    "openai": "https://api.openai.com/v1/chat/completions",
    "anthropic": "https://api.anthropic.com/v1/messages",
    "gemini": (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "{model}:generateContent?key={api_key}"
    ),
}


class ConfigurationError(Exception):
    """Raised when a required URL or path is not configured."""


class Settings:
    """Typed accessors for config with env-var overrides."""

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self._comfy_urls_cache: Optional[Tuple[str, str]] = None

    # ── URL resolution ─────────────────────────────────────────────────────

    def resolve_url(
        self,
        section: str,
        url_key: str = "url",
        url_env_key: Optional[str] = None,
        host_key: str = "host",
        port_key: str = "port",
        host_env_key: Optional[str] = None,
        port_env_key: Optional[str] = None,
        scheme: str = "http",
        required: bool = True,
    ) -> str:
        """
        Resolve an endpoint URL in priority order:
          1. Environment variable (url_env_key)
          2. config[section][url_key]
          3. host + port from env or config
        """
        sec = self.config.get(section, {}) or {}
        url_env_key = url_env_key or sec.get(f"{url_key}_env") or sec.get("url_env")

        if url_env_key:
            env_val = os.environ.get(url_env_key, "").strip()
            if env_val:
                return env_val.rstrip("/")

        direct = (sec.get(url_key) or "").strip()
        if direct:
            return direct.rstrip("/")

        host = ""
        port = ""
        if host_env_key:
            host = os.environ.get(host_env_key, "").strip()
        if port_env_key:
            port = os.environ.get(port_env_key, "").strip()
        if not host:
            host = (sec.get(host_key) or "").strip()
        if not port:
            port = str(sec.get(port_key) or "").strip()

        if host and port:
            return f"{scheme}://{host}:{port}".rstrip("/")

        if required:
            hint = f"Set config.yaml → {section}.{url_key} or env {url_env_key or '?'}"
            if host_env_key or port_env_key:
                hint += f" (or {host_env_key}/{port_env_key})"
            raise ConfigurationError(f"Missing URL for [{section}]. {hint}")
        return ""

    def nuke_bridge_url(self) -> str:
        explicit = self.resolve_url(
            "nuke_bridge",
            url_env_key="NUKE_BRIDGE_URL",
            host_env_key="NUKE_BRIDGE_HOST",
            port_env_key="NUKE_BRIDGE_PORT",
            required=False,
        )
        if explicit:
            return explicit
        return DEFAULT_NUKE_BRIDGE_URL

    def nuke_bridge_token(self) -> str:
        sec = self.config.get("nuke_bridge", {}) or {}
        env_key = sec.get("token_env", "NUKE_BRIDGE_TOKEN")
        return os.environ.get(env_key, "").strip() or (sec.get("token") or "").strip()

    def ollama_url(self) -> str:
        return self.resolve_url(
            "ollama",
            url_env_key="OLLAMA_URL",
            host_env_key="OLLAMA_HOST",
            port_env_key="OLLAMA_PORT",
            required=False,
        )

    def _comfy_autodetect_enabled(self) -> bool:
        sec = self.config.get("comfyui", {}) or {}
        return bool(sec.get("autodetect", True))

    def _comfy_autodetect_candidates(self) -> List[str]:
        sec = self.config.get("comfyui", {}) or {}
        from adapters.comfyui.discovery import DEFAULT_AUTODETECT_CANDIDATES

        env_base = os.environ.get("COMFYUI_BASE_URL", "").strip()
        configured = sec.get("autodetect_candidates") or list(DEFAULT_AUTODETECT_CANDIDATES)
        candidates: List[str] = []
        if env_base:
            candidates.append(env_base.rstrip("/"))
        candidates.extend(str(c).rstrip("/") for c in configured)
        return candidates

    def comfy_resolve_urls(self) -> Tuple[str, str]:
        """
        Resolve ComfyUI API + view base URLs.
        Explicit config/env wins; else autodetect (8000 then 8188).
        Cached per Settings instance.
        """
        if self._comfy_urls_cache is not None:
            return self._comfy_urls_cache

        api = self.resolve_url(
            "comfyui",
            url_key="api_url",
            url_env_key="COMFYUI_API_URL",
            host_key="api_host",
            port_key="api_port",
            host_env_key="COMFYUI_API_HOST",
            port_env_key="COMFYUI_API_PORT",
            required=False,
        )
        if api:
            view = self._comfy_view_url_explicit() or api
            self._comfy_urls_cache = (api, view)
            return api, view

        if self._comfy_autodetect_enabled():
            from adapters.comfyui.discovery import autodetect_comfy_url

            detected = autodetect_comfy_url(
                self._comfy_autodetect_candidates(),
                timeout_sec=min(self.comfy_timeout(), 5.0),
            )
            if detected:
                view = self._comfy_view_url_explicit() or detected
                self._comfy_urls_cache = (detected, view)
                return detected, view

        self._comfy_urls_cache = ("", "")
        return "", ""

    def _comfy_view_url_explicit(self) -> str:
        sec = self.config.get("comfyui", {}) or {}
        env_key = sec.get("view_url_env", "COMFYUI_VIEW_URL")
        env_val = os.environ.get(env_key, "").strip()
        if env_val:
            return env_val.rstrip("/")
        return (sec.get("view_url") or "").strip().rstrip("/")

    def comfy_api_url(self) -> str:
        api, _ = self.comfy_resolve_urls()
        return api

    def comfy_view_url(self) -> str:
        _, view = self.comfy_resolve_urls()
        return view

    def provider_chat_url(self, provider: str) -> str:
        sec = self.config.get("providers", {}).get(provider, {}) or {}
        env_key = sec.get("chat_url_env", "")
        if env_key:
            env_val = os.environ.get(env_key, "").strip()
            if env_val:
                return env_val.rstrip("/")
        direct = (sec.get("chat_url") or "").strip()
        if not direct:
            direct = _PROVIDER_URL_FALLBACKS.get(provider, "")
        if not direct:
            raise ConfigurationError(
                f"Missing providers.{provider}.chat_url or env {env_key}"
            )
        return direct.rstrip("/")

    def openrouter_site_url(self) -> str:
        sec = self.config.get("openrouter", {}) or {}
        env_key = sec.get("site_url_env", "OPENROUTER_SITE_URL")
        return os.environ.get(env_key, "").strip() or (sec.get("site_url") or "").strip()

    def openrouter_app_name(self) -> str:
        sec = self.config.get("openrouter", {}) or {}
        env_key = sec.get("app_name_env", "OPENROUTER_APP_NAME")
        return os.environ.get(env_key, "").strip() or (sec.get("app_name") or "NukeAgent").strip()

    def openrouter_model(self, role: str) -> str:
        """
        Model id for an agent role (planner, coder, validator, vision).
        Env OPENROUTER_MODEL_<ROLE> overrides config, then openrouter.models, then free defaults.
        """
        from .config import OPENROUTER_FREE_MODELS

        env_key = f"OPENROUTER_MODEL_{role.upper()}"
        env_val = os.environ.get(env_key, "").strip()
        if env_val:
            return env_val

        models = self.config.get("openrouter", {}).get("models", {}) or {}
        return models.get(role) or models.get("coder") or OPENROUTER_FREE_MODELS.get(
            role, OPENROUTER_FREE_MODELS["coder"]
        )

    # ── Paths ──────────────────────────────────────────────────────────────

    def resolve_path(self, section: str, key: str, env_key: Optional[str] = None) -> str:
        sec = self.config.get(section, {}) or {}
        env_key = env_key or sec.get(f"{key}_env")
        if env_key:
            env_val = os.environ.get(env_key, "").strip()
            if env_val:
                return os.path.abspath(env_val)
        raw = (sec.get(key) or "").strip()
        if not raw:
            return ""
        if os.path.isabs(raw):
            return raw
        return os.path.join(project_root(), raw)

    def logs_dir(self) -> str:
        return self.resolve_path("paths", "logs_dir", "NUKE_AGENT_LOGS_DIR") or os.path.join(
            project_root(), "logs"
        )

    def memory_store_dir(self) -> str:
        return self.resolve_path("memory", "store_dir", "NUKE_AGENT_MEMORY_DIR") or os.path.join(
            project_root(), "memory", "store"
        )

    def screenshots_dir(self) -> str:
        return self.resolve_path("vision", "screenshots_dir", "NUKE_AGENT_SCREENSHOTS_DIR") or os.path.join(
            self.logs_dir(), "screenshots"
        )

    def comfy_workflows_dir(self) -> str:
        return self.resolve_path("comfyui", "workflows_dir", "COMFYUI_WORKFLOWS_DIR") or os.path.join(
            project_root(), "workflows", "comfyui"
        )

    def skills_dir(self) -> str:
        return self.resolve_path("paths", "skills_dir", "NUKE_AGENT_SKILLS_DIR") or os.path.join(
            project_root(), "skills"
        )

    def is_comfy_enabled(self) -> bool:
        return bool(self.config.get("comfyui", {}).get("enabled"))

    def comfy_timeout(self) -> float:
        return float(self.config.get("comfyui", {}).get("timeout_sec", 30))

    def user_name(self) -> str:
        sec = self.config.get("user", {}) or {}
        env_key = sec.get("name_env", "NUKE_USER_NAME")
        return os.environ.get(env_key, "").strip() or (sec.get("name") or "Artist").strip()

    def user_role(self) -> str:
        sec = self.config.get("user", {}) or {}
        env_key = sec.get("role_env", "NUKE_USER_ROLE")
        return os.environ.get(env_key, "").strip() or (sec.get("role") or "Senior VFX Compositor & Compositing TD").strip()

    @staticmethod
    def parse_host_port(url: str) -> tuple:
        parsed = urlparse(url)
        host = parsed.hostname or ""
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        return host, port
