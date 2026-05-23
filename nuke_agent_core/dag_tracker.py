import logging
import threading
from typing import Any, Dict, List, Optional
from .bridge import NukeBridge

logger = logging.getLogger("nukeagent")

class DAGStateTracker:
    """
    Keeps a thread-safe local cache of the Nuke DAG state.
    Uses incremental event polling to sync from the Nuke bridge,
    falling back to full synchronization when needed.
    """
    def __init__(self, bridge: NukeBridge):
        self.bridge = bridge
        self.nodes: Dict[str, Dict[str, Any]] = {}  # name -> {name, class, xpos, ypos, inputs}
        self.selected_nodes: List[Dict[str, str]] = []  # list of {"name", "class"}
        self.last_event_id = 0
        self.initialized = False
        self._lock = threading.Lock()

    def reset(self):
        with self._lock:
            self.nodes = {}
            self.selected_nodes = []
            self.last_event_id = 0
            self.initialized = False

    def sync(self) -> bool:
        """
        Perform a full synchronization with Nuke's current DAG state.
        Returns True if successful.
        """
        if not self.bridge.is_connected():
            self.reset()
            return False

        logger.debug("Performing full DAG synchronization...")

        # 1. Fetch full DAG state
        dag_resp = self.bridge.call_safe("nuke_get_dag_state")
        if not dag_resp.get("success"):
            logger.warning("Failed to fetch full DAG state during sync: %s", dag_resp.get("error"))
            return False

        dag_data = dag_resp.get("result") or {}
        nodes_list = dag_data.get("nodes", [])

        # 2. Fetch current selection
        sel_resp = self.bridge.call_safe("nuke_get_selected")
        selected = sel_resp.get("result") if sel_resp.get("success") else []

        # 3. Get latest event ID on the server (to skip past events)
        ev_resp = self.bridge.get_events(99999999)
        latest_id = 0
        if ev_resp.get("success"):
            latest_id = ev_resp.get("result", {}).get("latest_event_id", 0)

        # Update local states thread-safely
        with self._lock:
            self.nodes = {}
            for n in nodes_list:
                inputs = n.get("inputs", {})
                self.nodes[n["name"]] = {
                    "name": n["name"],
                    "class": n["class"],
                    "xpos": n.get("xpos", 0),
                    "ypos": n.get("ypos", 0),
                    "inputs": {int(k): v for k, v in inputs.items()}
                }
            self.selected_nodes = selected or []
            self.last_event_id = latest_id
            self.initialized = True

        logger.debug("DAG sync completed. Count: %d, Selection: %d, Event ID: %d", 
                     len(self.nodes), len(self.selected_nodes), self.last_event_id)
        return True

    def update(self) -> bool:
        """
        Poll and apply incremental events from the bridge.
        Returns True if the update succeeded.
        """
        if not self.bridge.is_connected():
            self.reset()
            return False

        if not self.initialized:
            return self.sync()

        # Fetch events since last_event_id
        resp = self.bridge.get_events(self.last_event_id)
        if not resp.get("success"):
            logger.debug("Failed to poll events: %s", resp.get("error"))
            return False

        result = resp.get("result") or {}
        events = result.get("events", [])
        latest_event_id = result.get("latest_event_id", self.last_event_id)

        if not events:
            with self._lock:
                self.last_event_id = latest_event_id
            return True

        return self.apply_events(events, latest_event_id)

    def apply_events(self, events: List[Dict[str, Any]], latest_event_id: int) -> bool:
        """
        Process a list of events and update state.
        Returns True if successful, or triggers full sync if needed.
        """
        trigger_full_sync = False
        with self._lock:
            for ev in events:
                ev_type = ev.get("type")
                data = ev.get("data", {})

                logger.debug("Processing event: %s %s", ev_type, data)

                if ev_type == "node_created":
                    self.nodes[data["name"]] = {
                        "name": data["name"],
                        "class": data["class"],
                        "xpos": data.get("xpos", 0),
                        "ypos": data.get("ypos", 0),
                        "inputs": {}
                    }
                elif ev_type == "node_deleted":
                    self.nodes.pop(data["name"], None)
                elif ev_type == "node_moved":
                    if data["name"] in self.nodes:
                        self.nodes[data["name"]]["xpos"] = data.get("xpos", 0)
                        self.nodes[data["name"]]["ypos"] = data.get("ypos", 0)
                elif ev_type == "node_inputs_changed":
                    if data["name"] in self.nodes:
                        inputs = data.get("inputs", {})
                        self.nodes[data["name"]]["inputs"] = {int(k): v for k, v in inputs.items()}
                elif ev_type == "selection_changed":
                    self.selected_nodes = data.get("selected", [])
                elif ev_type in ("script_saved", "script_loaded", "script_cleared"):
                    trigger_full_sync = True
                    break
            
            if not trigger_full_sync:
                self.last_event_id = latest_event_id
                return True

        # If script save/load/clear occurred, trigger a full synchronization
        return self.sync()

    def get_dag_summary(self, max_nodes: int = 80) -> str:
        """
        Builds a human-readable text representation of the cached DAG state.
        """
        with self._lock:
            if not self.initialized:
                return "DAG state: not synchronized.\n"

            nodes = list(self.nodes.values())
            total = len(nodes)
            if total == 0:
                return "DAG: empty script.\n"

            # Sort nodes by name to have stable formatting
            nodes.sort(key=lambda n: n["name"])
            
            truncated = False
            if len(nodes) > max_nodes:
                nodes = nodes[:max_nodes]
                truncated = True

            lines = [f"DAG SUMMARY ({total} nodes):"]
            for n in nodes:
                inp = n.get("inputs", {})
                conn = ""
                if inp:
                    pairs = [f"{k}←{v}" for k, v in sorted(inp.items(), key=lambda x: int(x[0]))]
                    conn = f" | inputs: {', '.join(pairs)}"
                lines.append(f"  - {n['name']} ({n['class']}){conn}")

            if truncated:
                lines.append(f"  ... ({total - max_nodes} more nodes omitted)")

            return "\n".join(lines) + "\n"

    def get_selected_nodes_summary(self) -> str:
        """
        Returns a string representation of the selected nodes.
        """
        with self._lock:
            if not self.initialized:
                return "  Selected: unknown (not sync'd)\n"
            if not self.selected_nodes:
                return "  Selected: none\n"
            
            names = [f"{n['name']} ({n['class']})" for n in self.selected_nodes[:10]]
            suffix = ", ..." if len(self.selected_nodes) > 10 else ""
            return f"  Selected: {', '.join(names)}{suffix}\n"
