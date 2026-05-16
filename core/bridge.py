"""
core/bridge.py — Nuke Bridge HTTP Client
==========================================
Connects to the HTTP server running inside Nuke (nuke_bridge.py).
Sends JSON commands and returns structured results.
"""
import httpx
import time
from typing import Any, Dict, Optional


class NukeBridge:
    def __init__(self, url="http://127.0.0.1:9876"):
        self.url = url
        self._connected: Optional[bool] = None  # None = unknown

    def is_connected(self) -> bool:
        """
        Check if the Nuke bridge server is alive.
        Caches a successful result for the session, but always
        re-checks on failure to detect if Nuke was started later.
        """
        try:
            with httpx.Client(timeout=3.0) as client:
                r = client.get(f"{self.url}/ping")
                r.raise_for_status()
                self._connected = True
                return True
        except Exception:
            self._connected = False
            return False

    def call(self, tool_name: str, params: dict = None) -> Dict[str, Any]:
        """
        Send a command to the Nuke bridge.
        Strips 'nuke_' prefix to match bridge handler names.

        Returns:
            {"success": True, "result": ...}
            or
            {"success": False, "error": "..."}
        """
        cmd = tool_name.replace("nuke_", "", 1)
        payload = {"command": cmd, "params": params or {}}

        try:
            with httpx.Client(timeout=30.0) as client:
                r = client.post(f"{self.url}/execute", json=payload)
                r.raise_for_status()
                data = r.json()

                if "error" in data:
                    return {"success": False, "error": data["error"]}
                return {"success": True, "result": data.get("result")}

        except httpx.ConnectError:
            self._connected = False
            return {
                "success": False,
                "error": (
                    "Cannot connect to Nuke bridge. "
                    "Make sure nuke_bridge.py is running inside Nuke's Script Editor."
                ),
            }
        except httpx.TimeoutException:
            return {
                "success": False,
                "error": "Nuke bridge timed out (30s). The operation may be too heavy.",
            }
        except Exception as e:
            return {"success": False, "error": f"Bridge error: {str(e)}"}

    def call_safe(self, tool_name: str, params: dict = None) -> Dict[str, Any]:
        """
        Like call(), but returns a neutral result instead of an error
        when the bridge is not connected. Useful for context-gathering
        calls that shouldn't block the agent.
        """
        if not self.is_connected():
            return {
                "success": False,
                "error": "Nuke bridge not connected (non-blocking).",
            }
        return self.call(tool_name, params)

    def ping(self) -> Dict[str, Any]:
        return self.call("nuke_ping")
