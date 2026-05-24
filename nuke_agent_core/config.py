"""
core/config.py — Load config.yaml with environment overrides.
"""
import os
from typing import Any, Dict, Optional

from .paths import config_path, project_root
from .settings import Settings

try:
    import yaml
except ImportError:
    yaml = None

# OpenRouter free tier stack (https://openrouter.ai/models?q=free)
OPENROUTER_FREE_MODELS = {
    "planner": "deepseek/deepseek-v4-flash:free",      # reasoning
    "coder": "qwen/qwen3-coder:free",                  # primary coder
    "validator": "deepseek/deepseek-v4-flash:free",    # fast validation
    "vision": "google/gemma-4-26b-a4b-it:free",        # vision
}

# Structural defaults only — no hosts, ports, or external URLs.
DEFAULT_CONFIG: Dict[str, Any] = {
    "orchestration": "auto",
    "mode": "auto",
    "paths": {
        "logs_dir": "logs",
        "skills_dir": "skills",
    },
    "nuke_bridge": {
        "url": "http://127.0.0.1:9876",
        "url_env": "NUKE_BRIDGE_URL",
        "host_env": "NUKE_BRIDGE_HOST",
        "port_env": "NUKE_BRIDGE_PORT",
        "token_env": "NUKE_BRIDGE_TOKEN",
        "token": "",
    },
    "openrouter": {
        "api_key_env": "OPENROUTER_API_KEY",
        "site_url_env": "OPENROUTER_SITE_URL",
        "app_name_env": "OPENROUTER_APP_NAME",
        "app_name": "NukeAgent",
        "models": dict(OPENROUTER_FREE_MODELS),
    },
    "providers": {
        "anthropic": {"chat_url_env": "ANTHROPIC_API_URL"},
        "gemini": {"chat_url_env": "GEMINI_API_URL"},
        "openai": {"chat_url_env": "OPENAI_API_URL"},
        "openrouter": {"chat_url_env": "OPENROUTER_API_URL"},
    },
    "backend": {"type": "openrouter"},
    "ollama": {
        "url_env": "OLLAMA_URL",
        "host_env": "OLLAMA_HOST",
        "port_env": "OLLAMA_PORT",
        "model_env": "OLLAMA_MODEL",
        "model": "codestral:22b",
    },
    "claude": {
        "model_env": "ANTHROPIC_MODEL",
        "model": "claude-3-5-sonnet-latest",
        "api_key_env": "ANTHROPIC_API_KEY",
    },
    "gemini": {
        "model_env": "GEMINI_MODEL",
        "model": "gemini-1.5-pro",
        "api_key_env": "GEMINI_API_KEY",
    },
    "openai": {
        "model_env": "OPENAI_MODEL",
        "model": "gpt-4o",
        "api_key_env": "OPENAI_API_KEY",
    },
    "local_embedded": {
        "model_path": "",
        "context_length": 4096,
        "gpu_layers": -1,
    },
    "comfyui": {
        "enabled": False,
        "autodetect": True,
        "autodetect_candidates": [
            "http://127.0.0.1:8000",
            "http://localhost:8188",
        ],
        "api_url_env": "COMFYUI_API_URL",
        "view_url_env": "COMFYUI_VIEW_URL",
        "api_host_env": "COMFYUI_API_HOST",
        "api_port_env": "COMFYUI_API_PORT",
        "workflows_dir_env": "COMFYUI_WORKFLOWS_DIR",
        "workflows_dir": "workflows/comfyui",
        "timeout_sec": 30,
    },
    "memory": {
        "enabled": True,
        "store_dir_env": "NUKE_AGENT_MEMORY_DIR",
        "store_dir": "memory/store",
    },
    "validator": {
        "llm_review": True,
        "require_preview_for_destructive": True,
        "destructive_tools": ["nuke_delete_node", "nuke_script_clear"],
    },
    "context": {"include_dag": True, "max_dag_nodes": 80},
    "vision": {
        "enabled": True,
        "auto_capture_viewer": True,
        "screenshots_dir_env": "NUKE_AGENT_SCREENSHOTS_DIR",
        "screenshots_dir": "logs/screenshots",
    },
    "user": {
        "name_env": "NUKE_USER_NAME",
        "name": "Nikhil Srivastwa",
        "role_env": "NUKE_USER_ROLE",
        "role": "Senior VFX Compositor & Compositing TD",
    },
}


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for key, value in override.items():
        if key in out and isinstance(out[key], dict) and isinstance(value, dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config(path: Optional[str] = None) -> Dict[str, Any]:
    """Load config from YAML file merged onto structural defaults."""
    cfg = dict(DEFAULT_CONFIG)
    path = path or config_path()

    if not os.path.isfile(path):
        return cfg

    if yaml is None:
        raise ImportError("PyYAML is required to load config.yaml. Run: pip install PyYAML")

    with open(path, "r", encoding="utf-8") as f:
        file_cfg = yaml.safe_load(f) or {}

    if not isinstance(file_cfg, dict):
        return cfg

    return _deep_merge(cfg, file_cfg)


def load_settings(path: Optional[str] = None) -> Settings:
    return Settings(load_config(path))


def env_api_key(key_env_name: str) -> str:
    return os.environ.get(key_env_name, "").strip()


def env_model(section: str, cfg: Dict[str, Any]) -> str:
    sec = cfg.get(section, {}) or {}
    env_key = sec.get("model_env", "")
    if env_key:
        val = os.environ.get(env_key, "").strip()
        if val:
            return val
    return (sec.get("model") or "").strip()


def resolve_memory_dir(cfg: Dict[str, Any]) -> str:
    return Settings(cfg).memory_store_dir()
