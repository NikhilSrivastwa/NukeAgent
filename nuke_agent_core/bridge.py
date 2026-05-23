"""
core/bridge.py — Nuke Bridge HTTP and WebSocket Client
======================================================
Connects to the HTTP and WebSocket server running inside Nuke (nuke_bridge.py).
Sends JSON commands and returns structured results, and listens for real-time events.
"""
import httpx
import time
from typing import Any, Dict, Optional
import threading


class NukeBridge:
    def __init__(self, url: str, token: str = ""):
        if not url:
            raise ValueError(
                "Nuke bridge URL is required. Set nuke_bridge.url or NUKE_BRIDGE_URL."
            )
        self.url = url.rstrip("/")
        self.token = token.strip()
        self._connected: Optional[bool] = None  # None = unknown

        self.ws_socket = None
        self.ws_connected = False
        self.force_reconnect_event = threading.Event()

    def is_connected(self) -> bool:
        """
        Check if the Nuke bridge server is alive.
        Caches a successful result for the session, but always
        re-checks on failure to detect if Nuke was started later.
        """
        try:
            headers = {}
            if self.token:
                headers["Authorization"] = f"Bearer {self.token}"
            with httpx.Client(timeout=3.0) as client:
                r = client.get(f"{self.url}/ping", headers=headers)
                r.raise_for_status()
                if not self._connected:
                    self._connected = True
                    self.force_reconnect_event.set()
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
        headers = {}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        try:
            with httpx.Client(timeout=30.0) as client:
                r = client.post(f"{self.url}/execute", json=payload, headers=headers)
                r.raise_for_status()
                data = r.json()

                if not self._connected:
                    self._connected = True
                    self.force_reconnect_event.set()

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

    def get_events(self, since_id: int) -> Dict[str, Any]:
        """
        Poll the Nuke bridge server for events that occurred since since_id.
        """
        headers = {}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        try:
            with httpx.Client(timeout=5.0) as client:
                r = client.get(f"{self.url}/events?since={since_id}", headers=headers)
                r.raise_for_status()
                return {"success": True, "result": r.json()}
        except Exception as e:
            return {"success": False, "error": f"Failed to poll events: {str(e)}"}

    def connect_websocket(self) -> Optional[Any]:
        """
        Attempts to open a WebSocket connection to the Nuke bridge.
        Returns the socket if successful, else None.
        """
        from urllib.parse import urlparse
        import socket
        import base64
        import os

        try:
            parsed = urlparse(self.url)
            host = parsed.hostname or "127.0.0.1"
            port = parsed.port or 9876
            
            # 1. Connect TCP socket
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(5.0)
            sock.connect((host, port))
            
            # 2. Perform WebSocket handshake
            key = base64.b64encode(os.urandom(16)).decode('utf-8')
            
            path_query = "/events"
            
            headers = [
                f"GET {path_query} HTTP/1.1",
                f"Host: {host}:{port}",
                "Upgrade: websocket",
                "Connection: Upgrade",
                f"Sec-WebSocket-Key: {key}",
                "Sec-WebSocket-Version: 13"
            ]
            if self.token:
                headers.append(f"Authorization: Bearer {self.token}")
                
            req = "\r\n".join(headers) + "\r\n\r\n"
            sock.sendall(req.encode('utf-8'))
            
            # Read handshake response
            resp = bytearray()
            while b"\r\n\r\n" not in resp:
                chunk = sock.recv(1024)
                if not chunk:
                    break
                resp.extend(chunk)
                if len(resp) > 8192:
                    break
                    
            if b"\r\n\r\n" not in resp:
                sock.close()
                return None
                
            header_part, _ = resp.split(b"\r\n\r\n", 1)
            lines = header_part.decode('utf-8', errors='ignore').split("\r\n")
            if "101" not in lines[0]:
                sock.close()
                return None
                
            sock.settimeout(None)  # Set blocking for receive
            self.ws_socket = sock
            self.ws_connected = True
            return sock
        except Exception:
            self.ws_connected = False
            return None

    def ws_recv(self) -> tuple[Optional[int], Optional[bytes]]:
        """
        Receives a single frame from the WebSocket.
        """
        sock = self.ws_socket
        if not sock or not self.ws_connected:
            return None, None
            
        try:
            header = sock.recv(2)
            if not header or len(header) < 2:
                self.close_websocket()
                return None, None

            b1, b2 = header[0], header[1]
            opcode = b1 & 0x0F
            masked = (b2 & 0x80) != 0
            payload_len = b2 & 0x7F

            if payload_len == 126:
                len_bytes = sock.recv(2)
                if len(len_bytes) < 2:
                    self.close_websocket()
                    return None, None
                payload_len = int.from_bytes(len_bytes, byteorder='big')
            elif payload_len == 127:
                len_bytes = sock.recv(8)
                if len(len_bytes) < 8:
                    self.close_websocket()
                    return None, None
                payload_len = int.from_bytes(len_bytes, byteorder='big')

            if masked:
                mask_key = sock.recv(4)
                if len(mask_key) < 4:
                    self.close_websocket()
                    return None, None

            payload = bytearray()
            while len(payload) < payload_len:
                chunk = sock.recv(payload_len - len(payload))
                if not chunk:
                    break
                payload.extend(chunk)

            if len(payload) < payload_len:
                self.close_websocket()
                return None, None

            if masked:
                decoded = bytearray(len(payload))
                for i in range(len(payload)):
                    decoded[i] = payload[i] ^ mask_key[i % 4]
                return opcode, bytes(decoded)

            return opcode, bytes(payload)
        except Exception:
            self.close_websocket()
            return None, None

    def ws_send(self, opcode: int, payload_bytes: bytes):
        """
        Sends a single masked frame to the WebSocket.
        """
        sock = self.ws_socket
        if not sock or not self.ws_connected:
            return
            
        try:
            header = bytearray()
            header.append(0x80 | opcode)

            payload_len = len(payload_bytes)
            import os
            mask_key = os.urandom(4)
            
            if payload_len < 126:
                header.append(0x80 | payload_len)
            elif payload_len <= 65535:
                header.append(0x80 | 126)
                header.extend(payload_len.to_bytes(2, byteorder='big'))
            else:
                header.append(0x80 | 127)
                header.extend(payload_len.to_bytes(8, byteorder='big'))
                
            header.extend(mask_key)
            
            masked_payload = bytearray(payload_len)
            for i in range(payload_len):
                masked_payload[i] = payload_bytes[i] ^ mask_key[i % 4]
                
            sock.sendall(header + masked_payload)
        except Exception:
            self.close_websocket()

    def close_websocket(self):
        self.ws_connected = False
        if self.ws_socket:
            try:
                self.ws_send(0x8, b"")
                self.ws_socket.close()
            except Exception:
                pass
            self.ws_socket = None
