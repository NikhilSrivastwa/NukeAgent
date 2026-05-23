"""
core/json_parser.py — Robust JSON Extraction from LLM Output
=============================================================
Handles all the messy ways LLMs return JSON:
  - Clean JSON
  - Wrapped in ```json ... ``` fences
  - With preamble text before the JSON
  - With trailing explanation after the JSON
  - Multiple JSON objects (array or separate)
  - Truncated JSON (LLM ran out of output tokens)
  - Invalid JSON (returns helpful error)
"""

import json
import re
from typing import Tuple, Union, List, Optional


# Sentinel error prefix used by the manager for special retry handling
TRUNCATED_ERROR_PREFIX = "TRUNCATED: "


def extract_json(raw: str) -> Tuple[Optional[Union[dict, list]], str]:
    """
    Attempt to extract valid JSON from an LLM response string.

    Returns:
        (parsed_data, error_message)
        - On success: (dict_or_list, "")
        - On failure: (None, "description of what went wrong")
        - On truncation: (None, "TRUNCATED: ...")
    """
    if not raw or not raw.strip():
        return None, "Empty response from LLM"

    text = raw.strip()

    # ── Strategy 1: Try direct parse (ideal case) ──────────────────────────
    result = _try_parse(text)
    if result is not None:
        return result, ""

    # ── Strategy 2: Extract from markdown code fences ──────────────────────
    fence_patterns = [
        r"```json\s*\n?(.*?)\n?\s*```",   # ```json ... ```
        r"```\s*\n?(.*?)\n?\s*```",         # ``` ... ```
    ]
    for pattern in fence_patterns:
        match = re.search(pattern, text, re.DOTALL)
        if match:
            result = _try_parse(match.group(1).strip())
            if result is not None:
                return result, ""

    # ── Strategy 3: Find first { or [ and try to match ─────────────────────
    for start_char, end_char in [('{', '}'), ('[', ']')]:
        start_idx = text.find(start_char)
        if start_idx == -1:
            continue

        # Walk from the end backwards to find the matching close
        end_idx = text.rfind(end_char)
        if end_idx > start_idx:
            candidate = text[start_idx:end_idx + 1]
            result = _try_parse(candidate)
            if result is not None:
                return result, ""

    # ── Strategy 4: Try to find multiple JSON objects ──────────────────────
    objects = _find_json_objects(text)
    if objects:
        if len(objects) == 1:
            return objects[0], ""
        return objects, ""

    # ── Strategy 5: Detect truncation ──────────────────────────────────────
    # JSON starts with { but never closes — LLM ran out of output tokens
    truncation = _detect_truncation(text)
    if truncation:
        return None, f"{TRUNCATED_ERROR_PREFIX}{truncation}"

    # ── All strategies failed ──────────────────────────────────────────────
    preview = text[:200] + ("..." if len(text) > 200 else "")
    return None, f"Could not extract valid JSON from LLM response. Preview: {preview}"


def validate_tool_call(data: Union[dict, list]) -> Tuple[bool, str]:
    """
    Validate that parsed JSON conforms to the tool-call schema:
      {"tool": "...", "params": {...}}
    or a list of such objects.
    """
    if isinstance(data, list):
        for i, item in enumerate(data):
            valid, err = _validate_single_tool(item, index=i)
            if not valid:
                return False, err
        return True, ""

    return _validate_single_tool(data)


def _validate_single_tool(data: dict, index: int = None) -> Tuple[bool, str]:
    prefix = f"Tool call [{index}]: " if index is not None else ""

    if not isinstance(data, dict):
        return False, f"{prefix}Expected a JSON object, got {type(data).__name__}"

    if "tool" not in data:
        return False, f"{prefix}Missing 'tool' field"

    if not isinstance(data["tool"], str):
        return False, f"{prefix}'tool' must be a string"

    if "params" in data and not isinstance(data["params"], dict):
        return False, f"{prefix}'params' must be an object"

    return True, ""


def _try_parse(text: str) -> Optional[Union[dict, list]]:
    """Try to parse text as JSON, return None on failure."""
    try:
        return json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return None


def _detect_truncation(text: str) -> Optional[str]:
    """
    Detect if the LLM output appears to be truncated JSON.
    Returns a description string if truncated, None otherwise.

    Signs of truncation:
    - Text contains '{' but unmatched braces (more opens than closes)
    - Text starts looking like a tool call but cuts off
    - Text contains 'nuke_run_python' or '"tool"' but no valid JSON
    """
    # Strip markdown fences if present (even unclosed ones)
    cleaned = text
    if cleaned.startswith("```"):
        # Remove opening fence
        first_newline = cleaned.find("\n")
        if first_newline > 0:
            cleaned = cleaned[first_newline + 1:]
        # Remove closing fence if present
        if cleaned.rstrip().endswith("```"):
            cleaned = cleaned.rstrip()[:-3]

    cleaned = cleaned.strip()

    # Count braces (not inside strings — simplified)
    open_braces = cleaned.count('{')
    close_braces = cleaned.count('}')

    if open_braces == 0:
        return None

    # If we have opening braces but significantly fewer closing braces,
    # and the text looks like a tool call, it's truncated
    if open_braces > close_braces:
        # Verify it looks like it was trying to be a tool call
        looks_like_tool = (
            '"tool"' in cleaned
            or '"nuke_' in cleaned
            or '"code"' in cleaned
        )
        if looks_like_tool:
            missing = open_braces - close_braces
            return (
                f"Response was cut off (output token limit reached). "
                f"The JSON has {open_braces} opening braces but only "
                f"{close_braces} closing braces ({missing} unclosed). "
                f"The code inside nuke_run_python is too long."
            )

    return None


def _find_json_objects(text: str) -> List[dict]:
    """
    Attempt to find individual JSON objects in text by brace-matching.
    Returns list of successfully parsed objects.
    """
    objects = []
    i = 0
    while i < len(text):
        if text[i] == '{':
            # Try to find matching closing brace
            depth = 0
            in_string = False
            escape_next = False
            for j in range(i, len(text)):
                ch = text[j]
                if escape_next:
                    escape_next = False
                    continue
                if ch == '\\' and in_string:
                    escape_next = True
                    continue
                if ch == '"' and not escape_next:
                    in_string = not in_string
                    continue
                if in_string:
                    continue
                if ch == '{':
                    depth += 1
                elif ch == '}':
                    depth -= 1
                    if depth == 0:
                        candidate = text[i:j + 1]
                        result = _try_parse(candidate)
                        if result is not None:
                            objects.append(result)
                        i = j + 1
                        break
            else:
                i += 1
        else:
            i += 1
    return objects
