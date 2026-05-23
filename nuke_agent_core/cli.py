"""
core/cli.py — Argument parsing for NukeAgent.
"""
import argparse
import os
import sys
from typing import Optional

from .config import load_config
from .paths import config_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nukeagent",
        description="NukeAgent — multi-agent Nuke compositing automation",
    )
    parser.add_argument(
        "--config",
        metavar="PATH",
        help="Path to config.yaml (default: <project>/config.yaml)",
    )
    parser.add_argument(
        "--non-interactive",
        action="store_true",
        help="Use config.yaml only; skip interactive prompts",
    )
    parser.add_argument(
        "--mode",
        choices=["auto", "preview", "explain", "copilot"],
        help="Execution mode (overrides config)",
    )
    parser.add_argument(
        "--orchestration",
        choices=["auto", "multi", "monolith"],
        help="Agent orchestration strategy (overrides config)",
    )
    parser.add_argument(
        "--prompt",
        metavar="TEXT",
        help="Run a single turn and exit",
    )
    parser.add_argument(
        "--image",
        metavar="PATH",
        action="append",
        dest="images",
        help="Attach image(s) for vision analysis (repeatable)",
    )
    parser.add_argument(
        "--comfy-health",
        action="store_true",
        help="Check ComfyUI API + view URL connectivity and exit",
    )
    parser.add_argument(
        "--comfy-workflow",
        metavar="PATH",
        help="Queue a ComfyUI workflow JSON file and exit",
    )
    parser.add_argument(
        "--comfy-api-url",
        metavar="URL",
        help="Override ComfyUI API URL for this run",
    )
    parser.add_argument(
        "--comfy-view-url",
        metavar="URL",
        help="Override ComfyUI web UI URL for this run",
    )
    parser.add_argument(
        "--nuke-bridge-url",
        metavar="URL",
        help="Override Nuke bridge URL for this run",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Debug logging",
    )
    return parser


def parse_args(argv: Optional[list] = None) -> argparse.Namespace:
    return build_parser().parse_args(argv)


def apply_cli_overrides(cfg: dict, args: argparse.Namespace) -> dict:
    cfg = dict(cfg)
    if args.mode:
        cfg["mode"] = args.mode
    if args.orchestration:
        cfg["orchestration"] = args.orchestration

    if args.nuke_bridge_url:
        cfg.setdefault("nuke_bridge", {})["url"] = args.nuke_bridge_url.strip()

    comfy = cfg.setdefault("comfyui", {})
    if args.comfy_api_url:
        comfy["api_url"] = args.comfy_api_url.strip()
    if args.comfy_view_url:
        comfy["view_url"] = args.comfy_view_url.strip()
    if args.comfy_workflow:
        comfy["enabled"] = True

    return cfg


def resolve_config_path(args: argparse.Namespace) -> str:
    if args.config:
        return os.path.abspath(args.config)
    return config_path()


def load_config_from_args(args: argparse.Namespace) -> dict:
    path = resolve_config_path(args)
    if args.config and not os.path.isfile(path):
        print(f"Config not found: {path}", file=sys.stderr)
        sys.exit(1)
    cfg = load_config(path if os.path.isfile(path) else None)
    return apply_cli_overrides(cfg, args)


def augment_prompt_with_images(prompt: str, image_paths: Optional[list]) -> str:
    if not image_paths:
        return prompt
    paths_str = " ".join(image_paths)
    return f"{prompt}\n\n[Attached images: {paths_str}]"
