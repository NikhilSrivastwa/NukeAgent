"""
main.py — Nuke Automation Agent Entry Point
==========================================
Launches the NukeAgent interactive CLI. Supports CLI parameters, configuration files,
and fallback interactive prompts for backend selection, mode, and orchestration settings.
"""

import os
import sys

# Reconfigure stdout/stderr to UTF-8 on Windows to prevent UnicodeEncodeError on box-drawing/emojis
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

# Ensure local version-specific site-packages is in sys.path
repo_dir = os.path.dirname(os.path.abspath(__file__))
major_minor = f"{sys.version_info.major}.{sys.version_info.minor}"
site_packages_dir = os.path.join(repo_dir, "site-packages", "win64", major_minor)
if not os.path.isdir(site_packages_dir):
    # Fallback to the default top-level site-packages
    site_packages_dir = os.path.join(repo_dir, "site-packages")

# Insert version-specific site-packages at the front to take precedence
if os.path.isdir(site_packages_dir):
    while site_packages_dir in sys.path:
        sys.path.remove(site_packages_dir)
    sys.path.insert(0, site_packages_dir)

# Clean up top-level site-packages from sys.path if we are not on Python 3.12,
# to prevent incompatible CP312 binaries from shadowing the CP311 ones.
top_site_packages = os.path.join(repo_dir, "site-packages")
if major_minor != "3.12" and os.path.isdir(top_site_packages):
    while top_site_packages in sys.path:
        sys.path.remove(top_site_packages)
    sys.path.append(top_site_packages)

if repo_dir not in sys.path:
    sys.path.insert(1, repo_dir)

import logging
import httpx

# Silence verbose third-party logging by default
logging.getLogger("httpx").setLevel(logging.WARNING)

from nuke_agent_core.cli import parse_args, resolve_config_path, load_config_from_args, augment_prompt_with_images
from nuke_agent_core.factory import build_from_config, build_from_backend
from nuke_agent_core.routing.router import AgentRole, ModelRouter
from nuke_agent_core.backend import OllamaBackend, ClaudeBackend, GeminiBackend, OpenAIBackend, OpenRouterBackend, LocalEmbeddedBackend


def check_comfy_health(args):
    """Checks ComfyUI server connectivity and prints stats."""
    from nuke_agent_core.settings import Settings
    from nuke_agent_core.config import load_config
    
    cfg = load_config_from_args(args)
    settings = Settings(cfg)
    
    from adapters.comfyui.client import ComfyUIClient
    client = ComfyUIClient.from_settings(settings)
    if not client:
        print("ComfyUI integration is disabled or endpoints are not configured.")
        sys.exit(1)
        
    print("Checking ComfyUI connection...")
    print(client.health_report())
    sys.exit(0)


def prompt_for_backend():
    """Prompts the user interactively to choose a backend."""
    print("\nSelect LLM Backend:")
    print("  1. Ollama (Local/Remote)")
    print("  2. Gemini (Google)")
    print("  3. Claude (Anthropic)")
    print("  4. OpenAI")
    print("  5. OpenRouter")
    print("  6. Local Embedded (Direct GGUF without Ollama)")

    choice = input("\nChoice (1-6) > ").strip()

    if choice == "1":
        url = input("Ollama URL (default: http://127.0.0.1:11434) > ").strip() or "http://127.0.0.1:11434"
        available_models = OllamaBackend.get_available_models(url)
        if available_models:
            print("\nAvailable Ollama Models:")
            for i, m in enumerate(available_models, 1):
                print(f"  {i}. {m}")
            model_choice = input(f"\nSelect model number or type name (default: codestral:22b) > ").strip()
            if model_choice.isdigit() and 1 <= int(model_choice) <= len(available_models):
                model = available_models[int(model_choice) - 1]
            else:
                model = model_choice or "codestral:22b"
        else:
            model = input("Model (default: codestral:22b) > ").strip() or "codestral:22b"
        backend = OllamaBackend(model=model, url=url)

    elif choice == "2":
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            api_key = input("Gemini API Key > ").strip()
        model = input("Gemini Model (default: gemini-1.5-flash) > ").strip() or "gemini-1.5-flash"
        generate_url_template = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        backend = GeminiBackend(model=model, api_key=api_key, generate_url_template=generate_url_template)

    elif choice == "3":
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            api_key = input("Anthropic API Key > ").strip()
        model = input("Claude Model (default: claude-3-5-sonnet-latest) > ").strip() or "claude-3-5-sonnet-latest"
        backend = ClaudeBackend(model=model, api_key=api_key)

    elif choice == "4":
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            api_key = input("OpenAI API Key > ").strip()
        model = input("OpenAI Model (default: gpt-4o) > ").strip() or "gpt-4o"
        backend = OpenAIBackend(model=model, api_key=api_key)

    elif choice == "5":
        api_key = os.environ.get("OPENROUTER_API_KEY")
        if not api_key:
            api_key = input("OpenRouter API Key > ").strip()
        model = input("OpenRouter Model (default: openai/gpt-oss-120b:free) > ").strip() or "openai/gpt-oss-120b:free"
        backend = OpenRouterBackend(model=model, api_key=api_key, chat_url="https://openrouter.ai/api/v1/chat/completions")

    elif choice == "6":
        model_path = input("Path to .gguf model file > ").strip()
        gpu_layers = input("GPU offload layers (default: -1 for all, 0 for CPU only) > ").strip()
        gpu_layers = int(gpu_layers) if gpu_layers else -1
        context_length = input("Context length (default: 4096) > ").strip()
        context_length = int(context_length) if context_length else 4096
        backend = LocalEmbeddedBackend(
            model_path=model_path,
            context_length=context_length,
            gpu_layers=gpu_layers,
        )

    else:
        print("Invalid choice. Exiting.")
        sys.exit(1)

    print("\nSelect Execution Mode:")
    print("  1. Auto Execute  — Directly modifies Nuke script")
    print("  2. Preview       — Shows commands without executing")
    print("  3. Explain       — Conversational explanation mode")
    print("  4. Copilot       — Conversational explanation with auto execution")
    mode_choice = input("\nChoice (1-4) > ").strip()
    mode_map = {"1": "auto", "2": "preview", "3": "explain", "4": "copilot"}
    mode = mode_map.get(mode_choice, "auto")

    print("\nOrchestration:")
    print("  1. Auto")
    print("  2. Multi")
    print("  3. Monolith")
    orch_choice = input("\nChoice (1-3, default 1) > ").strip()
    orch_map = {"1": "auto", "2": "multi", "3": "monolith"}
    orch = orch_map.get(orch_choice, "auto")

    return backend, mode, orch


def main():
    print("\n╔══════════════════════════════════════╗")
    print("║     Nuke Automation Agent v2.0       ║")
    print("╚══════════════════════════════════════╝")

    args = parse_args()

    # Set logger verbosity
    log_level = logging.DEBUG if args.verbose else logging.WARNING
    logging.basicConfig(level=log_level)
    logger = logging.getLogger("nukeagent")
    logger.setLevel(log_level)

    # 1. ComfyUI Health Check
    if args.comfy_health:
        check_comfy_health(args)

    # Load initial config (merging YAML and CLI args)
    config = load_config_from_args(args)

    # Determine interactive vs config pathway
    use_config = True
    config_file = resolve_config_path(args)

    if args.non_interactive:
        use_config = True
    elif os.path.isfile(config_file):
        ans = input("Found config.yaml — use it? (Y/n) > ").strip().lower()
        if ans == "n":
            use_config = False
    else:
        use_config = False

    # 2. Build NukeOrchestrator
    if use_config:
        orchestrator = build_from_config(
            mode=args.mode,
            orchestration=args.orchestration,
            config=config
        )
        mode = orchestrator.mode
        orch = orchestrator.orchestration
    else:
        backend, mode, orch = prompt_for_backend()
        orchestrator = build_from_backend(
            backend=backend,
            mode=mode,
            orchestration=orch,
            config=config
        )

    # 3. ComfyUI Workflow Run Option
    if args.comfy_workflow:
        print(f"Queuing ComfyUI workflow: {args.comfy_workflow}...")
        response = orchestrator.run_comfy_workflow(args.comfy_workflow)
        print(response)
        sys.exit(0)

    # 4. Check Nuke connection
    if orchestrator.bridge.is_connected():
        print(f"\n✅ Connected to Nuke bridge.")
    else:
        print(f"\n⚠  Nuke bridge not detected on localhost:9876.")
        print(f"   Run nuke_bridge.py inside Nuke's Script Editor first.")
        if mode != "explain":
            print(f"   Continuing anyway — tool calls will fail until bridge is running.\n")

    # 5. Single Turn Mode
    if args.prompt:
        prompt = augment_prompt_with_images(args.prompt, args.images)
        print(f"Running prompt: {prompt}")
        response = orchestrator.run_turn(prompt)
        print(f"Agent > {response}")
        sys.exit(0)

    # 6. Interactive REPL Mode
    print(f"\nAgent ready — mode={mode.upper()}, orchestration={orch.lower()}")
    print("Type 'exit' or 'quit' to stop.  /help — switch model without exiting.\n")

    while True:
        try:
            try:
                user_msg = input("You > ").strip()
            except KeyboardInterrupt:
                print("\nGoodbye!")
                break

            if not user_msg:
                continue
            if user_msg.lower() in ["exit", "quit"]:
                print("Goodbye!")
                break

            # Handle session slash commands
            response = orchestrator.handle_session_command(user_msg)
            if response is not None:
                print(f"{response}\n")
                continue

            try:
                response = orchestrator.run_turn(user_msg)
                print(f"  Agent > {response}\n")
            except KeyboardInterrupt:
                print("\n  ⚠️ Request cancelled by user.\n")
                continue

        except Exception as e:
            print(f"  ❌ Error: {e}\n")


if __name__ == "__main__":
    main()
