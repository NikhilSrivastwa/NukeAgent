"""
nuke_bridge.py — Nuke-side MCP Bridge
======================================
Run this inside Nuke's Script Editor (or add to menu.py/init.py).
It starts a lightweight HTTP/WebSocket server on localhost:9876 that accepts
JSON commands and streams real-time DAG events.

Usage inside Nuke:
    exec(open("/path/to/nuke_bridge.py").read())
    # or paste directly into Script Editor and run

Author: Nikhil Srivastwa — Senior VFX Compositor & Compositing TD
"""

import nuke
import json
import threading
import traceback
import hashlib
import base64
import io
import sys
import os
import socket
import queue
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn

# ── Config ──────────────────────────────────────────────────────────────────
HOST   = "127.0.0.1"
PORT   = 9876
_server_thread = None
_httpd         = None

# ── WebSocket and Event Streams State ────────────────────────────────────────
_websockets_lock = threading.Lock()
_active_websockets = set()

_events_lock = threading.Lock()
_events = []
_next_event_id = 1

# ── GUI Safeguard Context Manager ──────────────────────────────────────────
class SafeGUIContext(object):
    """
    Context manager that intercepts blocking modal GUI dialogs in Nuke's main thread
    to prevent freezing the server/bridge connection.
    """
    def __init__(self, stdout, stderr):
        self.stdout = stdout
        self.stderr = stderr
        self._originals = {}

    def __enter__(self):
        funcs = ["message", "ask", "critical", "choice", "getInput", "getFilename"]
        for f in funcs:
            if hasattr(nuke, f):
                self._originals[f] = getattr(nuke, f)

        def mock_message(msg):
            self.stdout.write(f"Intercepted nuke.message: {msg}\n")
            return None

        def mock_ask(question):
            self.stdout.write(f"Intercepted nuke.ask: {question}\n")
            return True

        def mock_critical(msg):
            self.stderr.write(f"Intercepted nuke.critical: {msg}\n")
            return None

        def mock_choice(title, question, options, default=0):
            self.stdout.write(f"Intercepted nuke.choice: {title} - {question}\n")
            return default

        def mock_getInput(prompt, default=""):
            self.stdout.write(f"Intercepted nuke.getInput: {prompt}\n")
            return default

        def mock_getFilename(title, pattern="", default="", favorites="", type="filename", multiple=False):
            self.stdout.write(f"Intercepted nuke.getFilename: {title}\n")
            return default

        nuke.message = mock_message
        nuke.ask = mock_ask
        nuke.critical = mock_critical
        nuke.choice = mock_choice
        nuke.getInput = mock_getInput
        nuke.getFilename = mock_getFilename
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        for f, orig in self._originals.items():
            setattr(nuke, f, orig)


# ── Event Management ─────────────────────────────────────────────────────────
_event_queue = queue.Queue()
_sender_thread = None
_sender_stop_event = threading.Event()

def _ws_sender_loop():
    global _active_websockets
    while not _sender_stop_event.is_set():
        try:
            event = _event_queue.get(timeout=1.0)
        except queue.Empty:
            continue

        payload = json.dumps(event).encode("utf-8")
        dead_sockets = []
        with _websockets_lock:
            for ws in list(_active_websockets):
                try:
                    _ws_send_frame(ws, 0x1, payload)
                except Exception:
                    dead_sockets.append(ws)
            for ws in dead_sockets:
                _active_websockets.discard(ws)
                try:
                    ws.close()
                except Exception:
                    pass

def _add_event(event_type, data):
    global _next_event_id
    event = {
        "id": _next_event_id,
        "type": event_type,
        "data": data
    }
    with _events_lock:
        _events.append(event)
        _next_event_id += 1
        if len(_events) > 1000:
            _events.pop(0)

    # Push to background sender queue
    _event_queue.put(event)


# ── Nuke Callbacks ───────────────────────────────────────────────────────────
def on_create_cb():
    try:
        node = nuke.thisNode()
        if node:
            _add_event("node_created", {
                "name": node.name(),
                "class": node.Class(),
                "xpos": node.xpos(),
                "ypos": node.ypos(),
            })
    except Exception:
        pass


def on_destroy_cb():
    try:
        node = nuke.thisNode()
        if node:
            _add_event("node_deleted", {
                "name": node.name()
            })
    except Exception:
        pass


def on_script_save_cb():
    try:
        _add_event("script_saved", {
            "path": nuke.root().name() or "Untitled"
        })
    except Exception:
        pass


def on_script_load_cb():
    try:
        _add_event("script_loaded", {
            "path": nuke.root().name() or "Untitled"
        })
    except Exception:
        pass


def on_script_clear_cb():
    try:
        _add_event("script_cleared", {})
    except Exception:
        pass


def _register_callbacks():
    _unregister_callbacks()
    try:
        nuke.addOnCreate(on_create_cb)
        nuke.addOnDestroy(on_destroy_cb)
        nuke.addOnScriptSave(on_script_save_cb)
        nuke.addOnScriptLoad(on_script_load_cb)
        nuke.addOnScriptClose(on_script_clear_cb)
        print("[NukeMCP] Registered Nuke callbacks successfully.")
    except Exception as e:
        print(f"[NukeMCP] Warning: Failed to register callbacks: {e}")


def _unregister_callbacks():
    try: nuke.removeOnCreate(on_create_cb)
    except Exception: pass
    try: nuke.removeOnDestroy(on_destroy_cb)
    except Exception: pass
    try: nuke.removeOnScriptSave(on_script_save_cb)
    except Exception: pass
    try: nuke.removeOnScriptLoad(on_script_load_cb)
    except Exception: pass
    try: nuke.removeOnScriptClose(on_script_clear_cb)
    except Exception: pass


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
        "write_script_editor": _cmd_write_script_editor,
        "save_workflow_template": _cmd_save_workflow_template,
        "script_save":    _cmd_script_save,
        "script_open":    _cmd_script_open,
        "script_clear":   _cmd_script_clear,
        "add_backdrop":   _cmd_add_backdrop,
        "autoplace":      _cmd_autoplace,
        "get_frame_range":_cmd_get_frame_range,
        "get_dag_state":  _cmd_get_dag_state,
        "capture_viewer": _cmd_capture_viewer,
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

    stdout_capture = io.StringIO()
    stderr_capture = io.StringIO()
    
    old_stdout = sys.stdout
    old_stderr = sys.stderr
    
    try:
        sys.stdout = stdout_capture
        sys.stderr = stderr_capture
        
        local_ns = {}
        error_str = None
        
        # Start transactional execution sandbox
        undo = nuke.Undo("NukeAgent Run")
        undo.begin()
        
        try:
            with SafeGUIContext(stdout_capture, stderr_capture):
                # Restrict __builtins__ to safe subset — prevent import/eval/exec bypass
                _safe_builtins = {
                    k: __builtins__[k] if isinstance(__builtins__, dict) else getattr(__builtins__, k)
                    for k in (
                        # Core types and constructors
                        "True", "False", "None",
                        "int", "float", "str", "bool", "bytes", "bytearray",
                        "list", "tuple", "dict", "set", "frozenset",
                        "complex", "memoryview", "object", "type",
                        # Iteration and ranges
                        "range", "enumerate", "zip", "map", "filter", "reversed",
                        "iter", "next", "slice",
                        # Math and comparison
                        "abs", "round", "min", "max", "sum", "pow", "divmod",
                        # Type checking
                        "isinstance", "issubclass", "callable", "type",
                        "hasattr", "getattr", "setattr", "delattr",
                        # String and repr
                        "repr", "str", "format", "chr", "ord", "ascii", "hex", "oct", "bin",
                        # Container operations
                        "len", "sorted", "any", "all",
                        "hash", "id",
                        # Printing (captured by StringIO)
                        "print", "input",
                        # Exceptions
                        "Exception", "ValueError", "TypeError", "KeyError",
                        "IndexError", "AttributeError", "RuntimeError",
                        "StopIteration", "NotImplementedError", "IOError", "OSError",
                        # File I/O (read-only patterns enforced agent-side)
                        "open",
                        # Property and static/class methods
                        "property", "staticmethod", "classmethod", "super",
                    )
                    if (k in __builtins__ if isinstance(__builtins__, dict)
                        else hasattr(__builtins__, k))
                }
                exec(compile(code, "<mcp>", "exec"), {"nuke": nuke, "__builtins__": _safe_builtins}, local_ns)
            undo.end()
        except Exception as e:
            undo.cancel() # Cancel the transaction and roll back all changes in Nuke
            error_str = traceback.format_exc()
            
        result_val = local_ns.get("__result__", None)
        
        ret = {
            "stdout": stdout_capture.getvalue(),
            "stderr": stderr_capture.getvalue(),
        }
        if error_str:
            ret["error"] = error_str
        else:
            ret["__result__"] = result_val if result_val is not None else "OK — no __result__ variable set"
            
        return ret
    finally:
        sys.stdout = old_stdout
        sys.stderr = old_stderr


def _cmd_write_script_editor(params):
    code = params.get("code")
    if not code:
        raise ValueError("'code' is required")
        
    try:
        from PySide2 import QtWidgets
    except ImportError:
        try:
            from PySide6 import QtWidgets
        except ImportError:
            raise ImportError("PySide2 or PySide6 is required to write to Nuke's Script Editor.")

    found = None
    for w in QtWidgets.QApplication.allWidgets():
        if w.inherits("QPlainTextEdit") and not w.isReadOnly():
            p = w.parent()
            is_script_editor = False
            while p:
                class_name = p.metaObject().className().lower()
                if "scripteditor" in class_name:
                    is_script_editor = True
                    break
                p = p.parent()
            if is_script_editor:
                found = w
                break
                
    if found:
        found.setPlainText(code)
        return "Successfully wrote code to Nuke Script Editor input pane."
    else:
        raise RuntimeError("Nuke Script Editor panel not found. Please open the Script Editor panel in Nuke first.")


def _cmd_save_workflow_template(params):
    import re
    name = params.get("name")
    if not name:
        raise ValueError("'name' is required")
    # Sanitize name
    name_clean = re.sub(r"[^a-zA-Z0-9_-]", "_", name).lower()
    description = params.get("description", f"Custom Nuke node template for {name}")
    
    nodes = nuke.selectedNodes()
    if not nodes:
        nodes = nuke.allNodes()
    if not nodes:
        raise ValueError("No nodes in the script to save as a template.")
        
    min_x = min(nd.xpos() for nd in nodes)
    min_y = min(nd.ypos() for nd in nodes)
    
    ignored_knobs = {
        "name", "xpos", "ypos", "selected", "shown", "indicators", "help", 
        "panel", "cached", "do_snapshots", "snapshot_path", "snapshot_format"
    }
    
    nodes_info = []
    connections = {}
    
    for nd in nodes:
        # Get custom knobs
        k_vals = {}
        for k_name in nd.knobs():
            if k_name in ignored_knobs:
                continue
            k = nd.knob(k_name)
            if k.notDefault():
                try:
                    val = k.value()
                    json.dumps(val)
                    k_vals[k_name] = val
                except Exception:
                    pass
        
        # Get inputs
        node_inputs = {}
        for i in range(nd.inputs()):
            inp = nd.input(i)
            if inp and inp in nodes:
                node_inputs[i] = inp.name()
                
        nodes_info.append({
            "name": nd.name(),
            "class": nd.Class(),
            "xpos_offset": nd.xpos() - min_x,
            "ypos_offset": nd.ypos() - min_y,
            "knobs": k_vals
        })
        if node_inputs:
            connections[nd.name()] = node_inputs

    # Generate Python code to recreate the setup
    code_lines = [
        "import nuke",
        "",
        "def recreate_template():",
        "    created = {}",
        "    with nuke.Undo('Create Template'):",
        "        sel = nuke.selectedNodes()",
        "        start_x = sel[0].xpos() if sel else 0",
        "        start_y = sel[0].ypos() if sel else 0",
        "        "
    ]
    
    for nd in nodes_info:
        code_lines.append(f"        # Create {nd['name']} ({nd['class']})")
        code_lines.append(f"        n = nuke.createNode('{nd['class']}', inpanel=False)")
        code_lines.append(f"        n.setXpos(start_x + {nd['xpos_offset']})")
        code_lines.append(f"        n.setYpos(start_y + {nd['ypos_offset']})")
        
        for k_name, val in nd["knobs"].items():
            code_lines.append(f"        n['{k_name}'].setValue({repr(val)})")
            
        code_lines.append(f"        created['{nd['name']}'] = n")
        code_lines.append("")

    if connections:
        code_lines.append("        # Connect inputs")
        for node_name, node_inputs in connections.items():
            for idx, source_name in node_inputs.items():
                code_lines.append(f"        if '{node_name}' in created and '{source_name}' in created:")
                code_lines.append(f"            created['{node_name}'].setInput({idx}, created['{source_name}'])")
        code_lines.append("")
        
    code_lines.append("recreate_template()")
    python_recipe = "\n".join(code_lines)

    # Create the Markdown Skill content
    skill_content = f"""# Skill: Recreate {name} Template

Triggers:
* create {name_clean} template
* build {name_clean} setup
* {name_clean} template
* {name_clean} setup
* {name_clean}

## Description
{description}

## Implementation Recipe
To recreate the {name_clean} setup, execute the following python script:

```json
{{
  "tool": "nuke_run_python",
  "params": {{
    "code": {json.dumps(python_recipe)}
  }}
}}
```
"""

    skills_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "skills")
    os.makedirs(skills_dir, exist_ok=True)
    skill_file_path = os.path.join(skills_dir, f"{name_clean}.md")
    
    with open(skill_file_path, "w", encoding="utf-8") as f:
        f.write(skill_content)
        
    return f"Successfully saved template '{name_clean}' to skills as a reusable workflow."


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


def _cmd_capture_viewer(params):
    """Render the active viewer to a PNG file."""
    path = params.get("path", "")
    if not path:
        import tempfile
        path = os.path.join(tempfile.gettempdir(), "nuke_viewer_capture.png")

    viewer = None
    for n in nuke.allNodes("Viewer"):
        viewer = n
        break

    if not viewer:
        raise ValueError("No Viewer node found in the current script.")

    # Get the input node connected to the viewer's active input
    active_input = int(viewer["input_number"].value()) if viewer.knob("input_number") else 0
    input_node = viewer.input(active_input)
    if not input_node:
        raise ValueError(f"Viewer has no connected input on index {active_input}.")

    # Get frame and format info
    frame = nuke.frame()
    root = nuke.root()
    fmt = root.format()
    width = fmt.width()
    height = fmt.height()

    # Create a temporary Write node to render the viewer's input
    write = nuke.nodes.Write(file=path.replace("\\", "/"), file_type="png", inpanel=False)
    write.setInput(0, input_node)
    write["channels"].setValue("rgba")

    try:
        nuke.execute(write, frame, frame)
    finally:
        nuke.delete(write)

    return {"path": path, "frame": frame, "width": width, "height": height}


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


# ── WebSocket Framer Functions ───────────────────────────────────────────────
def _ws_recv_frame(sock):
    try:
        header = sock.recv(2)
        if not header or len(header) < 2:
            return None, None
            
        b1, b2 = header[0], header[1]
        opcode = b1 & 0x0F
        masked = (b2 & 0x80) != 0
        payload_len = b2 & 0x7F
        
        if payload_len == 126:
            len_bytes = sock.recv(2)
            if len(len_bytes) < 2:
                return None, None
            payload_len = int.from_bytes(len_bytes, byteorder='big')
        elif payload_len == 127:
            len_bytes = sock.recv(8)
            if len(len_bytes) < 8:
                return None, None
            payload_len = int.from_bytes(len_bytes, byteorder='big')
            
        if masked:
            mask_key = sock.recv(4)
            if len(mask_key) < 4:
                return None, None
                
        payload = bytearray()
        while len(payload) < payload_len:
            chunk = sock.recv(payload_len - len(payload))
            if not chunk:
                break
            payload.extend(chunk)
            
        if len(payload) < payload_len:
            return None, None
            
        if masked:
            decoded = bytearray(payload_len)
            for i in range(payload_len):
                decoded[i] = payload[i] ^ mask_key[i % 4]
            return opcode, bytes(decoded)
            
        return opcode, bytes(payload)
    except Exception:
        return None, None


def _ws_send_frame(sock, opcode, payload_bytes):
    header = bytearray()
    header.append(0x80 | opcode)
    
    payload_len = len(payload_bytes)
    if payload_len < 126:
        header.append(payload_len)
    elif payload_len <= 65535:
        header.append(126)
        header.extend(payload_len.to_bytes(2, byteorder='big'))
    else:
        header.append(127)
        header.extend(payload_len.to_bytes(8, byteorder='big'))
        
    sock.sendall(header + payload_bytes)


# ── HTTP request handler ─────────────────────────────────────────────────────
class _NukeBridgeHandler(BaseHTTPRequestHandler):

    def log_message(self, format, *args):
        pass   # silence default HTTP logging

    def _get_configured_token(self):
        return os.environ.get("NUKE_BRIDGE_TOKEN", "")

    def _check_auth(self):
        token = self._get_configured_token()
        if not token:
            return True
            
        auth_header = self.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            client_token = auth_header.split(" ", 1)[1].strip()
            if client_token == token:
                return True
                
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Bearer realm="NukeBridge"')
        self.end_headers()
        self.wfile.write(b"Unauthorized")
        return False

    def _send_json(self, data: dict, status: int = 200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type",   "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self._check_auth():
            return

        if self.path == "/ping":
            self._send_json({"status": "ok", "nuke": nuke.NUKE_VERSION_STRING})
            return

        if self.path.startswith("/events"):
            # Check for Upgrade header
            upgrade = self.headers.get("Upgrade", "").lower()
            if upgrade == "websocket":
                self._handle_websocket_upgrade()
                return
            
            # Standard GET events endpoint
            from urllib.parse import urlparse, parse_qs
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            since_id = 0
            if "since" in query:
                try:
                    since_id = int(query["since"][0])
                except ValueError:
                    pass
            
            with _events_lock:
                filtered = [e for e in _events if e["id"] > since_id]
                latest_id = _next_event_id - 1
                
            self._send_json({
                "events": filtered,
                "latest_event_id": latest_id
            })
            return

        self._send_json({"error": "Use POST /execute"}, 404)

    def do_POST(self):
        if not self._check_auth():
            return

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

    def _handle_websocket_upgrade(self):
        key = self.headers.get("Sec-WebSocket-Key", "")
        if not key:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b"Missing Sec-WebSocket-Key")
            return
            
        guid = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
        accept_val = base64.b64encode(hashlib.sha1((key + guid).encode('utf-8')).digest()).decode('utf-8')
        
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept_val)
        self.end_headers()
        
        sock = self.request
        sock.settimeout(None)
        
        with _websockets_lock:
            _active_websockets.add(sock)
            
        try:
            while True:
                opcode, payload = _ws_recv_frame(sock)
                if opcode is None:
                    break
                if opcode == 0x8:
                    try:
                        _ws_send_frame(sock, 0x8, b"")
                    except Exception:
                        pass
                    break
                if opcode == 0x9:
                    try:
                        _ws_send_frame(sock, 0xA, payload)
                    except Exception:
                        pass
        except Exception:
            pass
        finally:
            with _websockets_lock:
                _active_websockets.discard(sock)
            try:
                sock.close()
            except Exception:
                pass


# ── Threaded HTTPServer ──────────────────────────────────────────────────────
class ThreadedHTTPServer(ThreadingMixIn, HTTPServer):
    """Handle requests in separate threads, allowing persistent WebSocket connections."""
    daemon_threads = True


# ── Server lifecycle ─────────────────────────────────────────────────────────
def start_bridge(host=None, port=None):
    global _httpd, _server_thread, _sender_thread, _sender_stop_event

    if _server_thread and _server_thread.is_alive():
        print(f"[NukeMCP] Bridge already running on {_httpd.server_address[0]}:{_httpd.server_address[1]}")
        return

    import os
    if host is None:
        host = os.environ.get("NUKE_BRIDGE_HOST", "127.0.0.1")
    if port is None:
        try:
            port = int(os.environ.get("NUKE_BRIDGE_PORT", "9876"))
        except ValueError:
            port = 9876

    _register_callbacks()

    # Start the WebSocket sender thread
    _sender_stop_event.clear()
    _sender_thread = threading.Thread(target=_ws_sender_loop, daemon=True, name="NukeMCPSender")
    _sender_thread.start()

    _httpd = ThreadedHTTPServer((host, port), _NukeBridgeHandler)

    def _serve():
        print(f"[NukeMCP] Bridge listening on {host}:{port}  (stop_bridge() to stop)")
        _httpd.serve_forever()

    _server_thread = threading.Thread(target=_serve, daemon=True, name="NukeMCPBridge")
    _server_thread.start()


def stop_bridge():
    global _httpd, _sender_thread, _sender_stop_event
    _unregister_callbacks()
    
    # Stop WebSocket sender thread
    _sender_stop_event.set()
    if _sender_thread:
        _sender_thread.join(timeout=2.0)
        _sender_thread = None

    if _httpd:
        _httpd.shutdown()
        with _websockets_lock:
            for sock in list(_active_websockets):
                try:
                    sock.close()
                except Exception:
                    pass
            _active_websockets.clear()
        print("[NukeMCP] Bridge stopped.")
    else:
        print("[NukeMCP] Bridge was not running.")


# ── Auto-start when executed ─────────────────────────────────────────────────
start_bridge()
