"""
adapters/comfyui/discovery.py — Probe ComfyUI /system_stats on candidate base URLs.
"""
import logging
from typing import List, Optional, Tuple

import httpx

logger = logging.getLogger("nukeagent")

# Preferred port 8000, then classic ComfyUI default 8188
DEFAULT_AUTODETECT_CANDIDATES = (
    "http://127.0.0.1:8000",
    "http://localhost:8188",
)


def probe_comfy_server(base_url: str, timeout_sec: float = 3.0) -> bool:
    """Return True if GET {base_url}/system_stats succeeds."""
    url = base_url.rstrip("/") + "/system_stats"
    try:
        with httpx.Client(timeout=timeout_sec) as client:
            r = client.get(url)
            return r.status_code == 200
    except Exception:
        return False


def autodetect_comfy_url(
    candidates: List[str],
    timeout_sec: float = 3.0,
) -> Optional[str]:
    """
    Try each candidate in order; return the first reachable base URL.
    Mirrors: BASE_URL=127.0.0.1:8000 || fallback localhost:8188
    """
    seen = set()
    for raw in candidates:
        base = (raw or "").strip().rstrip("/")
        if not base or base in seen:
            continue
        seen.add(base)
        if probe_comfy_server(base, timeout_sec):
            logger.info("ComfyUI autodetect: using %s", base)
            return base
    return None


def autodetect_comfy_urls(
    candidates: List[str],
    timeout_sec: float = 3.0,
) -> Tuple[Optional[str], Optional[str]]:
    """
    Returns (api_base, view_base). View matches API unless configured separately.
    """
    api = autodetect_comfy_url(candidates, timeout_sec)
    return api, api
