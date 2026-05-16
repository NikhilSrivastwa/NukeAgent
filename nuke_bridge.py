"""
nuke_bridge.py — Nuke-side MCP Bridge
======================================
Run this inside Nuke's Script Editor (or add to menu.py/init.py).
It starts a lightweight HTTP server on localhost:9876 that accepts
JSON commands from the MCP server and executes them in Nuke's main thread.

Usage inside Nuke:
    exec(open("/path/to/nuke_bridge.py").read())
    # or paste directly into Script Editor and run

Author: Nikhil Srivastwa — Senior VFX Compositor & Compositing TD
"""

import nuke
import json
import threading
import traceback
from http.server import BaseHTTPRequestHandler, HTTPServer

# ── Config ──────────────────────────────────────────────────────────────────
HOST   = "127.0.0.1"
PORT   = 9876
_server_thread = None
_httpd         = None

# ── Thread-safe executor ─────────────────────────────────────────────────────
def _run_in_main_thread(fn):
    """Execute fn() in Nuke's main thread and return (result, error)."""
    result_box = [None, None]          # [result, error]
    done       = threading.Event()

    def _target():
        try:
            result_box[0] = fn()
        except Exception as e:
            result_box[1] = traceback.format_exc()
        finally:
            done.set()

    nuke.executeInMainThread(_target)
    done.wait(timeout=30)             # 30 s safety timeout
    return result_box[0], result_box[1]


# ── Command handlers ─────────────────────────────────────────────────────────
def _handle(cmd: str, params: dict):
    """Dispatch a command string to the matching handler."""
    handlers = {
        "ping":           _cmd_ping,
        "get_info":       _cmd_get_info,
        "get_nodes":      _cmd_get_nodes,
        "get_node_info":  _cmd_get_node_info,
        "create_node":    _cmd_create_node,
        "delete_node":    _cmd_delete_node,
        "set_knob":       _cmd_set_knob,
        "get_knob":       _cmd_get_knob,
        "connect_nodes":  _cmd_connect_nodes,
        "disconnect_node":_cmd_disconnect_node,
        "select_node":    _cmd_select_node,
        "get_selected":   _cmd_get_selected,
        "run_python":     _cmd_run_python,
        "script_save":    _cmd_script_save,
        "script_open":    _cmd_script_open,
        "script_clear":   _cmd_script_clear,
        "add_backdrop":   _cmd_add_backdrop,
        "autoplace":      _cmd_autoplace,
        "get_frame_range":_cmd_get_frame_range,
        "get_dag_state":  _cmd_get_dag_state,
    }

    if cmd not in handlers:
        return {"error": f"Unknown command: {cmd}"}

    fn = handlers[cmd]
    result, error = _run_in_main_thread(lambda: fn(params))
    if error:
        return {"error": error}
    return {"result": result}


# ── Individual command implementations ──────────────────────────────────────
def _cmd_ping(_params):
    return "pong"


def _cmd_get_info(_params):
    root = nuke.root()
    return {
        "nuke_version":  nuke.NUKE_VERSION_STRING,
        "script_name":   root.name() or "Untitled",
        "fps":           root["fps"].value(),
        "first_frame":   int(root["first_frame"].value()),
        "last_frame":    int(root["last_frame"].value()),
        "format":        str(root.format()),
        "node_count":    len(nuke.allNodes()),
    }


def _cmd_get_nodes(params):
    node_type = params.get("type")
    nodes = nuke.allNodes(node_type) if node_type else nuke.allNodes()
    return [
        {
            "name":  n.name(),
            "class": n.Class(),
            "xpos":  n.xpos(),
            "ypos":  n.ypos(),
            "disabled": n["disable"].value() if n.knob("disable") else False,
        }
        for n in nodes
    ]


def _cmd_get_node_info(params):
    name = params.get("name")
    if not name:
        raise ValueError("'name' is required")
    n = nuke.toNode(name)
    if not n:
        raise ValueError(f"Node not found: {name}")

    knobs = {}
    for k_name in n.knobs():
        k = n.knob(k_name)
        try:
            knobs[k_name] = k.value()
        except Exception:
            knobs[k_name] = "<unreadable>"

    return {
        "name":   n.name(),
        "class":  n.Class(),
        "xpos":   n.xpos(),
        "ypos":   n.ypos(),
        "inputs": n.inputs(),
        "knobs":  knobs,
    }


def _cmd_create_node(params):
    node_class = params.get("class")
    if not node_class:
        raise ValueError("'class' is required")

    knob_vals = params.get("knobs", {})
    xpos      = params.get("xpos")
    ypos      = params.get("ypos")

    n = nuke.createNode(node_class, inpanel=False)

    for k, v in knob_vals.items():
        if n.knob(k):
            n[k].setValue(v)

    if xpos is not None:
        n.setXpos(int(xpos))
    if ypos is not None:
        n.setYpos(int(ypos))

    return {"name": n.name(), "class": n.Class(), "xpos": n.xpos(), "ypos": n.ypos()}


def _cmd_delete_node(params):
    name = params.get("name")
    if not name:
        raise ValueError("'name' is required")
    n = nuke.toNode(name)
    if not n:
        raise ValueError(f"Node not found: {name}")
    nuke.delete(n)
    return f"Deleted: {name}"


def _cmd_set_knob(params):
    node_name  = params.get("node")
    knob_name  = params.get("knob")
    value      = params.get("value")
    frame      = params.get("frame")          # optional — set animated key at frame

    if not node_name or not knob_name:
        raise ValueError("'node' and 'knob' are required")

    n = nuke.toNode(node_name)
    if not n:
        raise ValueError(f"Node not found: {node_name}")
    k = n.knob(knob_name)
    if not k:
        raise ValueError(f"Knob not found: {knob_name} on {node_name}")

    if frame is not None:
        k.setValueAt(value, int(frame))
    else:
        k.setValue(value)

    return f"Set {node_name}.{knob_name} = {value}"


def _cmd_get_knob(params):
    node_name = params.get("node")
    knob_name = params.get("knob")
    frame     = params.get("frame")

    if not node_name or not knob_name:
        raise ValueError("'node' and 'knob' are required")

    n = nuke.toNode(node_name)
    if not n:
        raise ValueError(f"Node not found: {node_name}")
    k = n.knob(knob_name)
    if not k:
        raise ValueError(f"Knob not found: {knob_name} on {node_name}")

    if frame is not None:
        return k.getValueAt(int(frame))
    return k.value()


def _cmd_connect_nodes(params):
    src_name  = params.get("src")    # upstream (output)
    dst_name  = params.get("dst")    # downstream (input)
    input_idx = params.get("input", 0)

    if not src_name or not dst_name:
        raise ValueError("'src' and 'dst' are required")

    src = nuke.toNode(src_name)
    dst = nuke.toNode(dst_name)
    if not src:
        raise ValueError(f"Source node not found: {src_name}")
    if not dst:
        raise ValueError(f"Destination node not found: {dst_name}")

    dst.setInput(int(input_idx), src)
    return f"Connected {src_name} → {dst_name} [input {input_idx}]"


def _cmd_disconnect_node(params):
    node_name = params.get("node")
    input_idx = params.get("input", 0)

    if not node_name:
        raise ValueError("'node' is required")
    n = nuke.toNode(node_name)
    if not n:
        raise ValueError(f"Node not found: {node_name}")

    n.setInput(int(input_idx), None)
    return f"Disconnected {node_name} input {input_idx}"


def _cmd_select_node(params):
    name    = params.get("name")
    deselect_all = params.get("deselect_all", True)

    if deselect_all:
        nuke.selectAll()
        nuke.invertSelection()

    if name:
        n = nuke.toNode(name)
        if not n:
            raise ValueError(f"Node not found: {name}")
        n.setSelected(True)
        return f"Selected: {name}"
    return "All nodes deselected"


def _cmd_get_selected(_params):
    return [
        {"name": n.name(), "class": n.Class()}
        for n in nuke.selectedNodes()
    ]


def _cmd_run_python(params):
    code = params.get("code")
    if not code:
        raise ValueError("'code' is required")

    local_ns = {}
    exec(compile(code, "<mcp>", "exec"), {"nuke": nuke, "__builtins__": __builtins__}, local_ns)
    return local_ns.get("__result__", "OK — no __result__ variable set")


def _cmd_script_save(params):
    path = params.get("path")
    if path:
        nuke.scriptSave(path)
        return f"Saved to: {path}"
    nuke.scriptSave()
    return "Saved (current path)"


def _cmd_script_open(params):
    path = params.get("path")
    if not path:
        raise ValueError("'path' is required")
    nuke.scriptOpen(path)
    return f"Opened: {path}"


def _cmd_script_clear(_params):
    nuke.scriptClear()
    return "Script cleared"


def _cmd_get_frame_range(_params):
    """Returns the frame range from the Root node."""
    root = nuke.root()
    return {
        "first_frame": int(root["first_frame"].value()),
        "last_frame":  int(root["last_frame"].value()),
        "fps":         root["fps"].value(),
    }


def _cmd_get_dag_state(_params):
    """
    Returns a summary of the current DAG state for LLM context.
    Includes all nodes with their connections.
    """
    nodes = nuke.allNodes()
    dag = []
    for n in nodes:
        node_info = {
            "name":  n.name(),
            "class": n.Class(),
            "xpos":  n.xpos(),
            "ypos":  n.ypos(),
        }
        # Get input connections
        inputs = {}
        for i in range(n.inputs()):
            inp = n.input(i)
            if inp:
                inputs[i] = inp.name()
        if inputs:
            node_info["inputs"] = inputs

        dag.append(node_info)

    return {"node_count": len(dag), "nodes": dag}


def _cmd_add_backdrop(params):
    node_names = params.get("nodes", [])
    label      = params.get("label", "Section")
    r          = params.get("r", 0.3)
    g          = params.get("g", 0.2)
    b          = params.get("b", 0.1)

    if node_names:
        nodes = [nuke.toNode(n) for n in node_names if nuke.toNode(n)]
    else:
        nodes = nuke.selectedNodes()

    if not nodes:
        raise ValueError("No valid nodes found for backdrop")

    bd = nuke.nodes.BackdropNode(
        xpos=min(n.xpos() for n in nodes) - 20,
        ypos=min(n.ypos() for n in nodes) - 50,
        bdwidth=(max(n.xpos() + n.screenWidth() for n in nodes)
                 - min(n.xpos() for n in nodes) + 40),
        bdheight=(max(n.ypos() + n.screenHeight() for n in nodes)
                  - min(n.ypos() for n in nodes) + 80),
        tile_color=int("%02x%02x%02x%02x" % (
            int(r * 255), int(g * 255), int(b * 255), 255), 16),
        note_font_size=24,
        label=label,
    )
    return {"name": bd.name(), "label": label}


def _cmd_autoplace(_params):
    nuke.autoplace_all()
    return "Auto-placed all nodes"


# ── HTTP request handler ─────────────────────────────────────────────────────
class _NukeBridgeHandler(BaseHTTPRequestHandler):

    def log_message(self, format, *args):
        pass   # silence default HTTP logging

    def _send_json(self, data: dict, status: int = 200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type",   "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/ping":
            self._send_json({"status": "ok", "nuke": nuke.NUKE_VERSION_STRING})
        else:
            self._send_json({"error": "Use POST /execute"}, 404)

    def do_POST(self):
        if self.path != "/execute":
            self._send_json({"error": "Unknown endpoint"}, 404)
            return

        length  = int(self.headers.get("Content-Length", 0))
        raw     = self.rfile.read(length)

        try:
            payload = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError as e:
            self._send_json({"error": f"Invalid JSON: {e}"}, 400)
            return

        cmd    = payload.get("command", "")
        params = payload.get("params", {})

        response = _handle(cmd, params)
        self._send_json(response)


# ── Server lifecycle ─────────────────────────────────────────────────────────
def start_bridge():
    global _httpd, _server_thread

    if _server_thread and _server_thread.is_alive():
        print(f"[NukeMCP] Bridge already running on {HOST}:{PORT}")
        return

    _httpd = HTTPServer((HOST, PORT), _NukeBridgeHandler)

    def _serve():
        print(f"[NukeMCP] Bridge listening on {HOST}:{PORT}  (stop_bridge() to stop)")
        _httpd.serve_forever()

    _server_thread = threading.Thread(target=_serve, daemon=True, name="NukeMCPBridge")
    _server_thread.start()


def stop_bridge():
    global _httpd
    if _httpd:
        _httpd.shutdown()
        print("[NukeMCP] Bridge stopped.")
    else:
        print("[NukeMCP] Bridge was not running.")


# ── Auto-start when executed ─────────────────────────────────────────────────
start_bridge()
