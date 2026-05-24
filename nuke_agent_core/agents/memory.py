"""
core/agents/memory.py — Episodic workflow memory (file-backed).
"""
import json
import os
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from ..config import resolve_memory_dir


STOP_WORDS = {
    "write", "me", "a", "to", "the", "in", "and", "or", "for", "with", 
    "create", "make", "please", "can", "you", "code", "node", "script", 
    "is", "it", "this", "that", "on", "from", "by", "an", "do", "how",
    "some", "any", "setup", "build", "nuke", "tool", "my", "our", "their",
    "give", "show", "open", "run", "execute", "call", "blur", "grade"
}


class MemoryAgent:
    """Stores and retrieves past successful workflows."""

    def __init__(self, config: Dict[str, Any]):
        mem_cfg = config.get("memory", {})
        self.enabled = mem_cfg.get("enabled", True)
        self.store_dir = resolve_memory_dir(config)
        self.episodes_dir = os.path.join(self.store_dir, "episodes")
        self.workflows_dir = os.path.join(self.store_dir, "workflows")
        if self.enabled:
            os.makedirs(self.episodes_dir, exist_ok=True)
            os.makedirs(self.workflows_dir, exist_ok=True)

    def search(self, query: str, limit: int = 3) -> str:
        """Return formatted memory snippets relevant to the query."""
        if not self.enabled:
            return ""

        query_lower = query.lower()
        query_tokens = {t for t in re.findall(r"[a-z0-9_]+", query_lower) if t not in STOP_WORDS}
        if not query_tokens:
            return ""
        scored: List[tuple] = []

        for directory in (self.workflows_dir, self.episodes_dir):
            if not os.path.isdir(directory):
                continue
            for name in os.listdir(directory):
                if not name.endswith(".json"):
                    continue
                path = os.path.join(directory, name)
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                except (OSError, json.JSONDecodeError):
                    continue

                text = " ".join(
                    str(data.get(k, ""))
                    for k in ("query", "goal", "summary", "tags")
                ).lower()
                text_tokens = {t for t in re.findall(r"[a-z0-9_]+", text) if t not in STOP_WORDS}
                overlap = len(query_tokens & text_tokens)
                if overlap > 0:
                    scored.append((overlap, data))

        if not scored:
            return ""

        scored.sort(key=lambda x: x[0], reverse=True)
        parts = ["--- Relevant Past Workflows ---"]
        for _, data in scored[:limit]:
            parts.append(
                f"- Goal: {data.get('goal', data.get('query', '?'))}\n"
                f"  Summary: {data.get('summary', 'n/a')}"
            )
        return "\n".join(parts) + "\n"

    def save_episode(
        self,
        conv_id: str,
        query: str,
        goal: str,
        summary: str,
        plan: Optional[Dict[str, Any]] = None,
        actions: Optional[List[Dict[str, Any]]] = None,
        success: bool = True,
    ):
        if not self.enabled:
            return

        record = {
            "timestamp": datetime.now().isoformat(),
            "conv_id": conv_id,
            "query": query,
            "goal": goal,
            "summary": summary,
            "success": success,
            "plan": plan,
            "actions": actions,
            "tags": re.findall(r"[a-z0-9_]+", query.lower())[:20],
        }
        path = os.path.join(self.episodes_dir, f"{conv_id}.json")
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(record, f, indent=2)
        except OSError:
            pass

        if success and summary:
            self._maybe_promote_workflow(query, goal, summary)

    def find_best_match(self, query: str) -> Optional[Dict[str, Any]]:
        """Find a highly matching past successful episode with executable actions."""
        if not self.enabled or not os.path.isdir(self.episodes_dir):
            return None

        query_lower = query.lower()
        query_tokens = {t for t in re.findall(r"[a-z0-9_]+", query_lower) if t not in STOP_WORDS}
        if not query_tokens:
            return None

        best_score = 0
        best_episode = None

        for name in os.listdir(self.episodes_dir):
            if not name.endswith(".json"):
                continue
            path = os.path.join(self.episodes_dir, name)
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception:
                continue

            if not data.get("success") or not data.get("actions"):
                continue

            # Compute overlap on tags/query/goal
            tags = set(data.get("tags", []))
            goal_tokens = set(re.findall(r"[a-z0-9_]+", data.get("goal", "").lower()))
            episode_tokens = {t for t in (tags | goal_tokens) if t not in STOP_WORDS}

            overlap = len(query_tokens & episode_tokens)
            # Threshold: require at least 2 meaningful non-stopword tokens overlap, or match all query tokens if short query
            if overlap >= 2 or (len(query_tokens) >= 1 and overlap == len(query_tokens)):
                if overlap > best_score:
                    best_score = overlap
                    best_episode = data

        return best_episode

    def _maybe_promote_workflow(self, query: str, goal: str, summary: str):
        """Save reusable workflow hint when summary looks substantive."""
        if len(summary) < 20:
            return
        slug = re.sub(r"[^a-z0-9]+", "_", query.lower())[:40].strip("_")
        if not slug:
            slug = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = os.path.join(self.workflows_dir, f"{slug}.json")
        if os.path.exists(path):
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(
                    {"query": query, "goal": goal, "summary": summary},
                    f,
                    indent=2,
                )
        except OSError:
            pass
