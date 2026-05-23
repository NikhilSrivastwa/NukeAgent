"""
core/repl_commands.py — In-session slash commands (switch model without exit).
"""
from typing import Optional, Tuple

VALID_MODES = ("auto", "preview", "explain", "copilot")
VALID_ORCH = ("auto", "multi", "monolith")
VALID_ROLES = ("planner", "coder", "validator", "vision", "all")

HELP_TEXT = """
Session commands (no exit required):
  /help, /?
  /models              — show model per agent role
  /model <id>          — set coder model (main tool loop)
  /model <role> <id>   — set role: planner | coder | validator | vision | all
  /mode auto|preview|explain|copilot
  /orch auto|multi|monolith
  /skills              — list loaded skills and their trigger keywords

Examples:
  /model qwen/qwen3-coder:free
  /model planner deepseek/deepseek-v4-flash:free
  /model all qwen/qwen3-coder:free
""".strip()


def parse_slash_command(line: str) -> Tuple[bool, Optional[str], list]:
    """
    Returns (is_command, command_name, args).
    Supports leading / for all commands, or exact words: help, ?, models, skills without slash.
    """
    text = line.strip()
    if not text:
        return False, None, []

    if text.startswith("/"):
        parts = text[1:].split()
    elif text.lower() in ("help", "?", "models", "skills"):
        parts = [text.lower()]
    else:
        return False, None, []

    if not parts:
        return True, "help", []

    return True, parts[0].lower(), parts[1:]
