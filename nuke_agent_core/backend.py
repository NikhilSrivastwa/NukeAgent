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
from typing import List
from .spinner import Spinner

def raise_for_llm_status(response, service_name: str):
    if response.status_code != 200:
        try:
            err_msg = response.json()["error"]["message"]
        except Exception:
            err_msg = response.text
        raise ValueError(
            f"{service_name} returned {response.status_code} {response.reason_phrase}: {err_msg}. "
            "This usually means the model ID configured in config.yaml is incorrect, offline, or deprecated."
        )


class LLMBackend(ABC):
    @abstractmethod
    def chat(self, messages: list, force_json: bool = False, message: str = "Thinking...") -> str:
        """Send messages and return the assistant's text response."""
        pass

    @abstractmethod
    def embed(self, text: str) -> List[float]:
        """Generate embedding vector for the text."""
        pass

    @property
    def supports_large_context(self) -> bool:
        """Whether this backend can handle large context windows (>32K tokens)."""
        return False

    @property
    def supports_vision(self) -> bool:
        """Whether this backend supports image inputs for vision analysis."""
        return False

    def chat_with_images(self, messages: list, image_paths: list, message: str = "Analyzing image...") -> str:
        """Send messages with images. Override in vision-capable backends."""
        raise NotImplementedError(f"{self.__class__.__name__} does not support vision.")


# ── Ollama ───────────────────────────────────────────────────────────────────

class OllamaBackend(LLMBackend):
    def __init__(self, model="codestral:22b", url="http://127.0.0.1:11434"):
        self.model = model
        self.url = url.rstrip('/')

    @property
    def supports_large_context(self) -> bool:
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

    def chat(self, messages, force_json=False, message="Thinking..."):
        endpoint = f"{self.url}/api/chat"
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {
                "num_predict": 4096,
            },
        }
        if force_json:
            payload["format"] = "json"

        with Spinner(message):
            with httpx.Client(timeout=300.0) as client:
                r = client.post(endpoint, json=payload)
                r.raise_for_status()
                return r.json()["message"]["content"]

    def embed(self, text: str) -> List[float]:
        try:
            with httpx.Client(timeout=30.0) as client:
                r = client.post(
                    f"{self.url}/api/embed",
                    json={"model": self.model, "input": text}
                )
                if r.status_code == 200:
                    return r.json()["embeddings"][0]
        except Exception:
            pass

        with httpx.Client(timeout=30.0) as client:
            r = client.post(
                f"{self.url}/api/embeddings",
                json={"model": self.model, "prompt": text}
            )
            r.raise_for_status()
            return r.json()["embedding"]


# ── Anthropic Claude ─────────────────────────────────────────────────────────

class ClaudeBackend(LLMBackend):
    def __init__(self, model="claude-3-5-sonnet-latest", api_key=None, messages_url="https://api.anthropic.com/v1/messages"):
        self.model = model
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        self.messages_url = messages_url or "https://api.anthropic.com/v1/messages"
        if not self.api_key:
            raise ValueError("Anthropic API Key is required for Claude backend.")

    @property
    def supports_large_context(self) -> bool:
        return True

    def chat(self, messages, force_json=False, message="Thinking..."):
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

        system_text = ""
        chat_messages = []
        for m in messages:
            if m["role"] == "system":
                system_text += m["content"] + "\n"
            else:
                chat_messages.append({"role": m["role"], "content": m["content"]})

        merged = []
        for msg in chat_messages:
            if merged and merged[-1]["role"] == msg["role"]:
                merged[-1]["content"] += "\n" + msg["content"]
            else:
                merged.append(dict(msg))

        if merged and merged[0]["role"] != "user":
            merged.insert(0, {"role": "user", "content": "Begin."})

        payload = {
            "model": self.model,
            "max_tokens": 4096,
            "messages": merged,
        }
        if system_text.strip():
            payload["system"] = system_text.strip()

        with Spinner(message):
            with httpx.Client(timeout=120.0) as client:
                r = client.post(
                    self.messages_url,
                    headers=headers,
                    json=payload,
                )
                raise_for_llm_status(r, "Claude")
                return r.json()["content"][0]["text"]

    def embed(self, text: str) -> List[float]:
        raise NotImplementedError("Claude does not support native embeddings.")

    @property
    def supports_vision(self) -> bool:
        return True

    def chat_with_images(self, messages: list, image_paths: list, message: str = "Analyzing image...") -> str:
        """Claude vision via content blocks with base64 images."""
        from .vision_util import encode_image_as_data_url

        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

        system_text = ""
        chat_messages = []
        for m in messages:
            if m["role"] == "system":
                system_text += m["content"] + "\n"
            else:
                chat_messages.append({"role": m["role"], "content": m["content"]})

        # Build multimodal content for the last user message
        if chat_messages:
            last_msg = chat_messages[-1]
            if last_msg["role"] == "user":
                content_blocks = []
                for img_path in image_paths:
                    data_url = encode_image_as_data_url(img_path)
                    # Parse data URL: data:image/png;base64,XXXXX
                    media_type = data_url.split(";")[0].split(":")[1]
                    b64_data = data_url.split(",", 1)[1]
                    content_blocks.append({
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": media_type,
                            "data": b64_data,
                        }
                    })
                content_blocks.append({"type": "text", "text": last_msg["content"]})
                chat_messages[-1] = {"role": "user", "content": content_blocks}

        # Merge consecutive same-role messages
        merged = []
        for msg in chat_messages:
            if merged and merged[-1]["role"] == msg["role"]:
                # For text content, merge strings
                if isinstance(merged[-1]["content"], str) and isinstance(msg["content"], str):
                    merged[-1]["content"] += "\n" + msg["content"]
                else:
                    merged.append(dict(msg))
            else:
                merged.append(dict(msg))

        if merged and merged[0]["role"] != "user":
            merged.insert(0, {"role": "user", "content": "Begin."})

        payload = {
            "model": self.model,
            "max_tokens": 4096,
            "messages": merged,
        }
        if system_text.strip():
            payload["system"] = system_text.strip()

        with Spinner(message):
            with httpx.Client(timeout=120.0) as client:
                r = client.post(self.messages_url, headers=headers, json=payload)
                raise_for_llm_status(r, "Claude Vision")
                return r.json()["content"][0]["text"]


# ── Google Gemini ────────────────────────────────────────────────────────────

class GeminiBackend(LLMBackend):
    def __init__(self, model="gemini-1.5-flash", api_key=None, generate_url_template="https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"):
        self.model = model
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY")
        self.generate_url_template = generate_url_template
        if not self.api_key:
            raise ValueError("Gemini API Key is required for Gemini backend.")

    @property
    def supports_large_context(self) -> bool:
        return True

    def chat(self, messages, force_json=False, message="Thinking..."):
        url = self.generate_url_template.format(
            model=self.model,
            api_key=self.api_key,
        )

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

        with Spinner(message):
            with httpx.Client(timeout=120.0) as client:
                r = client.post(url, json=payload)
                raise_for_llm_status(r, "Gemini")
                return r.json()["candidates"][0]["content"]["parts"][0]["text"]

    def embed(self, text: str) -> List[float]:
        url = self.generate_url_template.replace(":generateContent", ":embedContent").format(
            model="text-embedding-004",
            api_key=self.api_key,
        )
        payload = {
            "content": {
                "parts": [
                    {"text": text}
                ]
            }
        }
        with httpx.Client(timeout=30.0) as client:
            r = client.post(url, json=payload)
            raise_for_llm_status(r, "Gemini Embeddings")
            return r.json()["embedding"]["values"]

    @property
    def supports_vision(self) -> bool:
        return True

    def chat_with_images(self, messages: list, image_paths: list, message: str = "Analyzing image...") -> str:
        """Gemini vision via inline_data parts."""
        from .vision_util import encode_image_as_data_url

        url = self.generate_url_template.format(
            model=self.model,
            api_key=self.api_key,
        )

        system_text = ""
        contents = []
        for m in messages:
            if m["role"] == "system":
                system_text += m["content"] + "\n"
            else:
                role = "user" if m["role"] == "user" else "model"
                contents.append({"role": role, "parts": [{"text": m["content"]}]})

        # Add images to the last user message
        if contents:
            last = contents[-1]
            if last["role"] == "user":
                image_parts = []
                for img_path in image_paths:
                    data_url = encode_image_as_data_url(img_path)
                    mime_type = data_url.split(";")[0].split(":")[1]
                    b64_data = data_url.split(",", 1)[1]
                    image_parts.append({
                        "inline_data": {
                            "mime_type": mime_type,
                            "data": b64_data,
                        }
                    })
                last["parts"] = image_parts + last["parts"]

        payload = {"contents": contents}
        if system_text.strip():
            payload["systemInstruction"] = {
                "parts": [{"text": system_text.strip()}]
            }

        with Spinner(message):
            with httpx.Client(timeout=120.0) as client:
                r = client.post(url, json=payload)
                raise_for_llm_status(r, "Gemini Vision")
                return r.json()["candidates"][0]["content"]["parts"][0]["text"]


# ── OpenAI ───────────────────────────────────────────────────────────────────

class OpenAIBackend(LLMBackend):
    def __init__(self, model="gpt-4o", api_key=None, chat_url="https://api.openai.com/v1/chat/completions"):
        self.model = model
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")
        self.chat_url = chat_url
        if not self.api_key:
            raise ValueError("OpenAI API Key is required for OpenAI backend.")

    @property
    def supports_large_context(self) -> bool:
        return True

    def chat(self, messages, force_json=False, message="Thinking..."):
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.0 if force_json else 0.7,
        }
        if force_json:
            payload["response_format"] = {"type": "json_object"}

        with Spinner(message):
            with httpx.Client(timeout=120.0) as client:
                r = client.post(
                    self.chat_url,
                    headers=headers,
                    json=payload,
                )
                raise_for_llm_status(r, "OpenAI")
                return r.json()["choices"][0]["message"]["content"]

    def embed(self, text: str) -> List[float]:
        url = self.chat_url.replace("/chat/completions", "/embeddings")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": "text-embedding-3-small",
            "input": text
        }
        with httpx.Client(timeout=30.0) as client:
            r = client.post(url, headers=headers, json=payload)
            raise_for_llm_status(r, "OpenAI Embeddings")
            return r.json()["data"][0]["embedding"]

    @property
    def supports_vision(self) -> bool:
        return True

    def chat_with_images(self, messages: list, image_paths: list, message: str = "Analyzing image...") -> str:
        """OpenAI vision via image_url content parts."""
        from .vision_util import encode_image_as_data_url

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        # Build messages with image content blocks on last user message
        processed = []
        for m in messages:
            processed.append({"role": m["role"], "content": m["content"]})

        if processed:
            last = processed[-1]
            if last["role"] == "user":
                content_parts = []
                for img_path in image_paths:
                    data_url = encode_image_as_data_url(img_path)
                    content_parts.append({
                        "type": "image_url",
                        "image_url": {"url": data_url, "detail": "high"}
                    })
                content_parts.append({"type": "text", "text": last["content"]})
                last["content"] = content_parts

        payload = {
            "model": self.model,
            "messages": processed,
        }

        with Spinner(message):
            with httpx.Client(timeout=120.0) as client:
                r = client.post(self.chat_url, headers=headers, json=payload)
                raise_for_llm_status(r, "OpenAI Vision")
                return r.json()["choices"][0]["message"]["content"]


# ── OpenRouter ───────────────────────────────────────────────────────────────

class OpenRouterBackend(OpenAIBackend):
    def __init__(self, model: str, api_key: str, chat_url: str, site_url: str = "", app_name: str = "NukeAgent"):
        super().__init__(model=model, api_key=api_key, chat_url=chat_url)
        self.site_url = site_url
        self.app_name = app_name

    def chat(self, messages, force_json=False, message="Thinking..."):
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": self.site_url or "http://localhost",
            "X-Title": self.app_name or "NukeAgent"
        }
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.0 if force_json else 0.7,
        }
        if force_json:
            payload["response_format"] = {"type": "json_object"}

        with Spinner(message):
            with httpx.Client(timeout=120.0) as client:
                r = client.post(self.chat_url, headers=headers, json=payload)
                raise_for_llm_status(r, "OpenRouter")
                return r.json()["choices"][0]["message"]["content"]

    def embed(self, text: str) -> List[float]:
        url = self.chat_url.replace("/chat/completions", "/embeddings")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": self.site_url or "http://localhost",
            "X-Title": self.app_name or "NukeAgent"
        }
        payload = {
            "model": "openai/text-embedding-3-small",
            "input": text
        }
        with httpx.Client(timeout=30.0) as client:
            r = client.post(url, headers=headers, json=payload)
            raise_for_llm_status(r, "OpenRouter Embeddings")
            return r.json()["data"][0]["embedding"]

    @property
    def supports_vision(self) -> bool:
        return True

    def chat_with_images(self, messages: list, image_paths: list, message: str = "Analyzing image...") -> str:
        """OpenRouter vision via OpenAI-compatible image_url parts."""
        from .vision_util import encode_image_as_data_url

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": self.site_url or "http://localhost",
            "X-Title": self.app_name or "NukeAgent",
        }

        processed = []
        for m in messages:
            processed.append({"role": m["role"], "content": m["content"]})

        if processed:
            last = processed[-1]
            if last["role"] == "user":
                content_parts = []
                for img_path in image_paths:
                    data_url = encode_image_as_data_url(img_path)
                    content_parts.append({
                        "type": "image_url",
                        "image_url": {"url": data_url, "detail": "high"}
                    })
                content_parts.append({"type": "text", "text": last["content"]})
                last["content"] = content_parts

        payload = {
            "model": self.model,
            "messages": processed,
        }

        with Spinner(message):
            with httpx.Client(timeout=120.0) as client:
                r = client.post(self.chat_url, headers=headers, json=payload)
                raise_for_llm_status(r, "OpenRouter Vision")
                return r.json()["choices"][0]["message"]["content"]


# ── Local Embedded ────────────────────────────────────────────────────────────

class LocalEmbeddedBackend(LLMBackend):
    def __init__(self, model_path: str, context_length: int = 4096, gpu_layers: int = -1):
        self.model_path = model_path
        try:
            self.context_length = int(context_length)
        except (ValueError, TypeError):
            self.context_length = 4096
        try:
            self.gpu_layers = int(gpu_layers)
        except (ValueError, TypeError):
            self.gpu_layers = -1
        self._llm = None
        self.model = os.path.basename(model_path) if model_path else "local-embedded"

    def _load_model(self):
        if self._llm is not None:
            return
        try:
            from llama_cpp import Llama
        except (ImportError, RuntimeError, FileNotFoundError) as e:
            raise ImportError(
                f"Failed to load 'llama-cpp-python' library: {e}\n"
                "Please verify that the library and its dependencies (e.g., CUDA DLLs if using a CUDA build) are correctly installed."
            )
        if not self.model_path or not os.path.exists(self.model_path):
            raise FileNotFoundError(
                f"Local model file not found at: '{self.model_path}'\n"
                "Please verify the model_path in your config.yaml or setup settings."
            )
        
        # Initialize Llama.cpp engine
        self._llm = Llama(
            model_path=self.model_path,
            n_ctx=self.context_length,
            n_gpu_layers=self.gpu_layers,
            verbose=False
        )

    @property
    def supports_large_context(self) -> bool:
        return self.context_length > 16384

    def chat(self, messages, force_json=False, message="Thinking..."):
        self._load_model()
        
        response_format = None
        if force_json:
            response_format = {"type": "json_object"}
            
        with Spinner(message):
            response = self._llm.create_chat_completion(
                messages=messages,
                response_format=response_format,
                max_tokens=2048,
                temperature=0.0 if force_json else 0.7,
            )
            return response["choices"][0]["message"]["content"]

    def embed(self, text: str) -> List[float]:
        self._load_model()
        emb = self._llm.create_embedding(text)
        return emb["data"][0]["embedding"]

