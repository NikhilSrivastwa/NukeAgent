"""
core/backend.py — LLM Backends
================================
Adapters for Ollama (local/remote), Claude, Gemini, and OpenAI.
Each backend normalizes chat into a simple messages-in / text-out interface.
"""
import json
import httpx
import os
from abc import ABC, abstractmethod


class LLMBackend(ABC):
    @abstractmethod
    def chat(self, messages: list, force_json: bool = False) -> str:
        """Send messages and return the assistant's text response."""
        pass

    @property
    def supports_large_context(self) -> bool:
        """Whether this backend can handle large context windows (>32K tokens)."""
        return False


# ── Ollama ───────────────────────────────────────────────────────────────────

class OllamaBackend(LLMBackend):
    def __init__(self, model="codestral:22b", url="http://127.0.0.1:11434"):
        self.model = model
        self.url = url.rstrip('/')

    @property
    def supports_large_context(self) -> bool:
        # Most local models have smaller context — treat as limited
        return False

    @staticmethod
    def get_available_models(url):
        """Fetch the list of installed models from the Ollama server."""
        try:
            base_url = url.rstrip('/')
            with httpx.Client(timeout=5.0) as client:
                r = client.get(f"{base_url}/api/tags")
                r.raise_for_status()
                data = r.json()
                return [m["name"] for m in data.get("models", [])]
        except Exception as e:
            print(f"Warning: Could not fetch models from Ollama: {e}")
            return []

    def chat(self, messages, force_json=False):
        endpoint = f"{self.url}/api/chat"
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            # Increase output token limit to prevent truncation
            "options": {
                "num_predict": 4096,
            },
        }
        # Only include format key when we actually want JSON — sending ""
        # confuses some Ollama model versions
        if force_json:
            payload["format"] = "json"

        with httpx.Client(timeout=120.0) as client:
            r = client.post(endpoint, json=payload)
            r.raise_for_status()
            return r.json()["message"]["content"]


# ── Anthropic Claude ─────────────────────────────────────────────────────────

class ClaudeBackend(LLMBackend):
    def __init__(self, model="claude-3-5-sonnet-latest", api_key=None):
        self.model = model
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not self.api_key:
            raise ValueError("Anthropic API Key is required for Claude backend.")

    @property
    def supports_large_context(self) -> bool:
        return True

    def chat(self, messages, force_json=False):
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

        # Anthropic API requires system as a top-level field, NOT inside messages.
        # Extract system messages and merge them into the top-level `system` field.
        system_text = ""
        chat_messages = []
        for m in messages:
            if m["role"] == "system":
                system_text += m["content"] + "\n"
            else:
                chat_messages.append({"role": m["role"], "content": m["content"]})

        # Ensure messages alternate user/assistant — Claude requires this.
        # Merge consecutive same-role messages.
        merged = []
        for msg in chat_messages:
            if merged and merged[-1]["role"] == msg["role"]:
                merged[-1]["content"] += "\n" + msg["content"]
            else:
                merged.append(dict(msg))

        # Claude requires first message to be "user"
        if merged and merged[0]["role"] != "user":
            merged.insert(0, {"role": "user", "content": "Begin."})

        payload = {
            "model": self.model,
            "max_tokens": 4096,
            "messages": merged,
        }
        if system_text.strip():
            payload["system"] = system_text.strip()

        with httpx.Client(timeout=120.0) as client:
            r = client.post(
                "https://api.anthropic.com/v1/messages",
                headers=headers,
                json=payload,
            )
            r.raise_for_status()
            return r.json()["content"][0]["text"]


# ── Google Gemini ────────────────────────────────────────────────────────────

class GeminiBackend(LLMBackend):
    def __init__(self, model="gemini-1.5-pro", api_key=None):
        self.model = model
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY")
        if not self.api_key:
            raise ValueError("Gemini API Key is required for Gemini backend.")

    @property
    def supports_large_context(self) -> bool:
        return True

    def chat(self, messages, force_json=False):
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent?key={self.api_key}"
        )

        # Gemini uses systemInstruction for system prompts, not in contents[]
        system_text = ""
        contents = []
        for m in messages:
            if m["role"] == "system":
                system_text += m["content"] + "\n"
            else:
                role = "user" if m["role"] == "user" else "model"
                contents.append({"role": role, "parts": [{"text": m["content"]}]})

        payload = {"contents": contents}

        if system_text.strip():
            payload["systemInstruction"] = {
                "parts": [{"text": system_text.strip()}]
            }

        if force_json:
            payload["generationConfig"] = {
                "responseMimeType": "application/json"
            }

        with httpx.Client(timeout=120.0) as client:
            r = client.post(url, json=payload)
            r.raise_for_status()
            return r.json()["candidates"][0]["content"]["parts"][0]["text"]


# ── OpenAI ───────────────────────────────────────────────────────────────────

class OpenAIBackend(LLMBackend):
    def __init__(self, model="gpt-4o", api_key=None):
        self.model = model
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")
        if not self.api_key:
            raise ValueError("OpenAI API Key is required for OpenAI backend.")

    @property
    def supports_large_context(self) -> bool:
        return True

    def chat(self, messages, force_json=False):
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.0 if force_json else 0.7,
        }
        # OpenAI JSON mode — requires "json" to appear in the prompt
        if force_json:
            payload["response_format"] = {"type": "json_object"}

        with httpx.Client(timeout=120.0) as client:
            r = client.post(
                "https://api.openai.com/v1/chat/completions",
                headers=headers,
                json=payload,
            )
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"]
