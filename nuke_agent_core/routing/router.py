"""
core/routing/router.py — Map agent roles to LLM backends/models.
"""
import os
from enum import Enum
from typing import Any, Dict, Optional

from ..backend import (
    ClaudeBackend,
    GeminiBackend,
    LLMBackend,
    OllamaBackend,
    OpenAIBackend,
    OpenRouterBackend,
    LocalEmbeddedBackend,
)
from ..config import env_api_key, env_model, load_config
from ..settings import Settings


class AgentRole(str, Enum):
    PLANNER = "planner"
    CODER = "coder"
    VALIDATOR = "validator"
    VISION = "vision"
    DEFAULT = "default"


def get_default_local_model_path() -> str:
    """
    Dynamically locate the model/ folder under the project root and return the path
    of the first GGUF file found (preferring Mistral if available).
    """
    import os
    import glob
    this_dir = os.path.dirname(os.path.abspath(__file__))  # core/routing
    # Go up two directories to reach the project root
    project_root = os.path.dirname(os.path.dirname(this_dir))
    model_dir = os.path.join(project_root, "model")
    if os.path.isdir(model_dir):
        gguf_files = glob.glob(os.path.join(model_dir, "*.gguf"))
        if gguf_files:
            # Prefer Mistral model if present
            for f in gguf_files:
                if "mistral" in os.path.basename(f).lower():
                    return f
            # Otherwise return the first one
            return gguf_files[0]
    return ""


class FallbackBackendWrapper(LLMBackend):
    """
    Wraps cloud-based LLMBackends. If an API call fails due to connection issues,
    rate limits (HTTP 429), or authentication failures, it dynamically falls back
    to the local LLM backend.
    """
    def __init__(self, primary_backend: LLMBackend, router: "ModelRouter"):
        self.primary = primary_backend
        self.router = router
        self._local_backend = None

    @property
    def supports_large_context(self) -> bool:
        return self.primary.supports_large_context

    @property
    def supports_vision(self) -> bool:
        return self.primary.supports_vision

    @property
    def model(self) -> str:
        return getattr(self.primary, "model", "")

    @model.setter
    def model(self, value: str):
        if hasattr(self.primary, "model"):
            self.primary.model = value

    def _get_local_backend(self) -> LLMBackend:
        if self._local_backend is not None:
            return self._local_backend

        cfg = self.router.config
        le_cfg = cfg.get("local_embedded", {})
        o_cfg = cfg.get("ollama", {})

        import os
        model_path = le_cfg.get("model_path", "")
        if not (model_path and os.path.exists(model_path)):
            model_path = get_default_local_model_path()

        if model_path and os.path.exists(model_path):
            self._local_backend = LocalEmbeddedBackend(
                model_path=model_path,
                context_length=le_cfg.get("context_length", 4096),
                gpu_layers=le_cfg.get("gpu_layers", -1),
            )
        else:
            url = self.router.settings.ollama_url() or "http://127.0.0.1:11434"
            self._local_backend = OllamaBackend(
                model=o_cfg.get("model", "codestral:22b"),
                url=url,
            )
        return self._local_backend

    def chat(self, messages: list, force_json: bool = False, message: str = "Thinking...") -> str:
        try:
            return self.primary.chat(messages, force_json, message)
        except Exception as e:
            print(f"\n  [API Fallback] Cloud backend failed: {e}")
            print("  [API Fallback] Attempting to connect directly to local LLM backend...")
            try:
                local_b = self._get_local_backend()
                return local_b.chat(messages, force_json, f"[Fallback] {message}")
            except Exception as local_err:
                print(f"  [API Fallback Error] Local backend fallback failed: {local_err}")
                raise e

    def embed(self, text: str) -> list:
        try:
            return self.primary.embed(text)
        except Exception as e:
            try:
                local_b = self._get_local_backend()
                return local_b.embed(text)
            except Exception:
                raise e

    def chat_with_images(self, messages: list, image_paths: list, message: str = "Analyzing image...") -> str:
        try:
            return self.primary.chat_with_images(messages, image_paths, message)
        except Exception as e:
            print(f"\n  [API Fallback] Cloud vision failed: {e}")
            try:
                local_b = self._get_local_backend()
                if local_b.supports_vision:
                    return local_b.chat_with_images(messages, image_paths, message)
                else:
                    print("  [API Fallback] Local backend does not support vision. Retrying chat without images...")
                    return local_b.chat(messages, False, message)
            except Exception:
                raise e


class ModelRouter:
    """
    Resolves an AgentRole to an LLMBackend instance.
    When a single shared backend is provided (CLI path), all roles use it.
    """

    def __init__(
        self,
        config: Optional[Dict[str, Any]] = None,
        shared_backend: Optional[LLMBackend] = None,
        settings: Optional[Settings] = None,
    ):
        self.config = config or load_config()
        self.settings = settings or Settings(self.config)
        self.shared_backend = shared_backend
        self._cache: Dict[str, LLMBackend] = {}

    def clear_cache(self, role: Optional[str] = None) -> None:
        if role:
            self._cache.pop(role, None)
        else:
            self._cache.clear()

    def set_openrouter_model(self, role: str, model_id: str) -> None:
        """Update config and drop cached backend for role(s)."""
        models = self.config.setdefault("openrouter", {}).setdefault("models", {})
        if role == "all":
            for key in ("planner", "coder", "validator", "vision"):
                models[key] = model_id
            self.clear_cache()
        else:
            models[role] = model_id
            self.clear_cache(role)

        if self.shared_backend is not None and hasattr(self.shared_backend, "model"):
            if role == "all" or role == "coder":
                self.shared_backend.model = model_id

    def model_status_lines(self) -> list:
        """Human-readable lines for /models."""
        backend_type = self.config.get("backend", {}).get("type", "openrouter")
        lines = [f"backend: {backend_type}"]

        if self.shared_backend is not None:
            model = getattr(self.shared_backend, "model", "?")
            lines.append(f"  shared (all roles): {model}")
            return lines

        if backend_type == "openrouter":
            for role in ("planner", "coder", "validator", "vision"):
                lines.append(f"  {role}: {self.settings.openrouter_model(role)}")
        else:
            for role in ("coder",):
                try:
                    b = self.get_backend(AgentRole.CODER)
                    lines.append(f"  {role}: {getattr(b, 'model', type(b).__name__)}")
                except Exception as e:
                    lines.append(f"  {role}: (error: {e})")
        return lines

    def get_backend(self, role: AgentRole = AgentRole.DEFAULT) -> LLMBackend:
        if self.shared_backend is not None:
            return self.shared_backend

        role_key = role.value if role != AgentRole.DEFAULT else "coder"
        if role_key in self._cache:
            return self._cache[role_key]

        backend_type = self.config.get("backend", {}).get("type", "openrouter")
        s = self.settings

        if backend_type == "openrouter":
            or_cfg = self.config.get("openrouter", {})
            model = s.openrouter_model(role_key)
            api_key = env_api_key(or_cfg.get("api_key_env", "OPENROUTER_API_KEY")) or or_cfg.get("api_key", "").strip()
            backend = OpenRouterBackend(
                model=model,
                api_key=api_key,
                chat_url=s.provider_chat_url("openrouter"),
                site_url=s.openrouter_site_url(),
                app_name=s.openrouter_app_name(),
            )
        elif backend_type == "ollama":
            o_cfg = self.config.get("ollama", {})
            url = s.ollama_url()
            if not url:
                raise ValueError("Ollama URL required: OLLAMA_URL or ollama.url in config.")
            backend = OllamaBackend(
                model=env_model("ollama", self.config) or o_cfg.get("model", ""),
                url=url,
            )
        elif backend_type == "claude":
            c_cfg = self.config.get("claude", {})
            api_key = env_api_key(c_cfg.get("api_key_env", "ANTHROPIC_API_KEY")) or c_cfg.get("api_key", "").strip()
            backend = ClaudeBackend(
                model=env_model("claude", self.config) or c_cfg.get("model", ""),
                api_key=api_key,
                messages_url=s.provider_chat_url("anthropic"),
            )
        elif backend_type == "gemini":
            g_cfg = self.config.get("gemini", {})
            api_key = env_api_key(g_cfg.get("api_key_env", "GEMINI_API_KEY")) or g_cfg.get("api_key", "").strip()
            backend = GeminiBackend(
                model=env_model("gemini", self.config) or g_cfg.get("model", ""),
                api_key=api_key,
                generate_url_template=s.provider_chat_url("gemini"),
            )
        elif backend_type == "openai":
            o_cfg = self.config.get("openai", {})
            api_key = env_api_key(o_cfg.get("api_key_env", "OPENAI_API_KEY")) or o_cfg.get("api_key", "").strip()
            backend = OpenAIBackend(
                model=env_model("openai", self.config) or o_cfg.get("model", ""),
                api_key=api_key,
                chat_url=s.provider_chat_url("openai"),
            )
        elif backend_type == "local_embedded":
            le_cfg = self.config.get("local_embedded", {})
            model_path = le_cfg.get("model_path", "")
            if not (model_path and os.path.exists(model_path)):
                model_path = get_default_local_model_path()
            backend = LocalEmbeddedBackend(
                model_path=model_path,
                context_length=le_cfg.get("context_length", 4096),
                gpu_layers=le_cfg.get("gpu_layers", -1),
            )
        else:
            raise ValueError(f"Unknown backend type: {backend_type}")

        # Wrap cloud backends in a FallbackBackendWrapper for resilience
        cloud_types = ("openrouter", "claude", "gemini", "openai")
        if backend_type in cloud_types:
            backend = FallbackBackendWrapper(backend, self)

        self._cache[role_key] = backend
        return backend

    @staticmethod
    def backend_from_cli_choice(choice: str, **kwargs) -> LLMBackend:
        """Build a single backend from interactive CLI selection (URLs passed in kwargs)."""
        if choice == "ollama":
            return OllamaBackend(model=kwargs["model"], url=kwargs["url"])
        if choice == "gemini":
            return GeminiBackend(
                model=kwargs["model"],
                api_key=kwargs["api_key"],
                generate_url_template=kwargs["generate_url_template"],
            )
        if choice == "claude":
            return ClaudeBackend(
                model=kwargs["model"],
                api_key=kwargs["api_key"],
                messages_url=kwargs["messages_url"],
            )
        if choice == "openai":
            return OpenAIBackend(
                model=kwargs["model"],
                api_key=kwargs["api_key"],
                chat_url=kwargs["chat_url"],
            )
        if choice == "openrouter":
            return OpenRouterBackend(
                model=kwargs["model"],
                api_key=kwargs["api_key"],
                chat_url=kwargs["chat_url"],
                site_url=kwargs.get("site_url", ""),
                app_name=kwargs.get("app_name", "NukeAgent"),
            )
        if choice == "local_embedded":
            return LocalEmbeddedBackend(
                model_path=kwargs.get("model_path", ""),
                context_length=kwargs.get("context_length", 4096),
                gpu_layers=kwargs.get("gpu_layers", -1),
            )
        raise ValueError(f"Unknown CLI backend: {choice}")
