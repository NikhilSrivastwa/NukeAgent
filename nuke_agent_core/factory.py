"""
core/factory.py — Build orchestrator from config file or CLI backend.
"""
import os
from typing import Any, Dict, Optional

from .backend import LLMBackend
from .config import load_config
from .orchestrator import NukeOrchestrator
from .paths import config_path
from .routing.router import ModelRouter
from .settings import Settings


def config_file_exists() -> bool:
    return os.path.isfile(config_path())


def build_from_config(
    mode: Optional[str] = None,
    orchestration: Optional[str] = None,
    config: Optional[Dict[str, Any]] = None,
) -> NukeOrchestrator:
    cfg = dict(config or load_config())
    if mode:
        cfg["mode"] = mode
    if orchestration:
        cfg["orchestration"] = orchestration
    settings = Settings(cfg)
    router = ModelRouter(config=cfg, settings=settings)
    return NukeOrchestrator(
        router=router,
        mode=cfg.get("mode", "auto"),
        config=cfg,
        settings=settings,
    )


def build_from_backend(
    backend: LLMBackend,
    mode: str = "auto",
    orchestration: str = "auto",
    config: Optional[Dict[str, Any]] = None,
) -> NukeOrchestrator:
    cfg = config or load_config()
    cfg = dict(cfg)
    cfg["orchestration"] = orchestration
    cfg["mode"] = mode
    settings = Settings(cfg)
    router = ModelRouter(config=cfg, shared_backend=backend, settings=settings)
    return NukeOrchestrator(
        router=router, mode=mode, config=cfg, settings=settings
    )
