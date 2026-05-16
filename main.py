"""
main.py — Nuke Automation Agent Entry Point
"""
import os
import sys
from core.backend import OllamaBackend, ClaudeBackend, GeminiBackend, OpenAIBackend
from core.manager import NukeManager

def main():
    print("\n╔══════════════════════════════════════╗")
    print("║     Nuke Automation Agent v2.0       ║")
    print("╚══════════════════════════════════════╝")
    print("\nSelect LLM Backend:")
    print("  1. Local/Remote Ollama")
    print("  2. Google Gemini")
    print("  3. Anthropic Claude")
    print("  4. OpenAI")

    choice = input("\nChoice (1-4) > ").strip()

    if choice == "1":
        url = input("Ollama URL (default: http://127.0.0.1:11434) > ").strip() or "http://127.0.0.1:11434"

        # Fetch available models from the server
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
        api_key = os.environ.get("GEMINI_API_KEY") or input("Enter Gemini API Key > ").strip()
        model = input("Gemini Model (default: gemini-1.5-pro) > ").strip() or "gemini-1.5-pro"
        backend = GeminiBackend(model=model, api_key=api_key)
    elif choice == "3":
        api_key = os.environ.get("ANTHROPIC_API_KEY") or input("Enter Anthropic API Key > ").strip()
        model = input("Claude Model (default: claude-3-5-sonnet-latest) > ").strip() or "claude-3-5-sonnet-latest"
        backend = ClaudeBackend(model=model, api_key=api_key)
    elif choice == "4":
        api_key = os.environ.get("OPENAI_API_KEY") or input("Enter OpenAI API Key > ").strip()
        model = input("OpenAI Model (default: gpt-4o) > ").strip() or "gpt-4o"
        backend = OpenAIBackend(model=model, api_key=api_key)
    else:
        print("Invalid choice. Exiting.")
        return

    print("\nSelect Execution Mode:")
    print("  1. Auto Execute  — Directly creates nodes in Nuke")
    print("  2. Preview       — Shows JSON without executing")
    print("  3. Explain       — Conversational TD mode (no execution)")
    mode_choice = input("\nChoice (1-3) > ").strip()

    mode_map = {"1": "auto", "2": "preview", "3": "explain"}
    mode = mode_map.get(mode_choice, "auto")

    manager = NukeManager(backend=backend, mode=mode)

    # Check Nuke connection
    if manager.bridge.is_connected():
        print(f"\n✅ Connected to Nuke bridge.")
    else:
        print(f"\n⚠  Nuke bridge not detected on localhost:9876.")
        print(f"   Run nuke_bridge.py inside Nuke's Script Editor first.")
        if mode != "explain":
            print(f"   Continuing anyway — tool calls will fail until bridge is running.\n")

    print(f"\nAgent ready in [{mode.upper()}] mode.")
    print("Type 'exit' or 'quit' to stop.\n")

    while True:
        try:
            user_msg = input("You > ").strip()
            if not user_msg:
                continue
            if user_msg.lower() in ["exit", "quit"]:
                print("Goodbye!")
                break

            print("  ⏳ Thinking...")
            response = manager.run_turn(user_msg)
            print(f"  Agent > {response}\n")

        except KeyboardInterrupt:
            print("\nGoodbye!")
            break
        except Exception as e:
            print(f"  ❌ Error: {e}\n")

if __name__ == "__main__":
    main()
