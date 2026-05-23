"""
menu.py — Nuke Startup Script
==============================
Automatically loaded by Nuke when the repository path is in Nuke's plugin paths.
Initializes the NukeAgent event bridge and registers the PySide chat panel.
"""
import nuke
import os
import sys

# Ensure this repository directory is in Python path
repo_dir = os.path.dirname(os.path.abspath(__file__))
if repo_dir not in sys.path:
    sys.path.append(repo_dir)

# 1. Start event bridge server (nuke_bridge.py)
try:
    import nuke_bridge
    # nuke_bridge automatically runs start_bridge() at the bottom when imported
    print("[NukeAgent] Bridge server auto-started successfully.")
except Exception as e:
    print(f"[NukeAgent] Warning: Failed to auto-start bridge server: {e}")

# 2. Register dockable PySide panel
try:
    import nukescripts
    # Register the dockable widget class name
    nukescripts.panels.registerWidgetAsPanel(
        "nuke_agent_core.nuke_gui.NukeAgentChatPanel",
        "Nuke Agent Chat",
        "uk.co.thefoundry.NukeAgentChatPanel"
    )
    nukescripts.panels.registerWidgetAsPanel(
        "core.nuke_gui.NukeAgentChatPanel",
        "Nuke Agent Chat",
        "uk.co.thefoundry.NukeAgentChatPanel"
    )
    print("[NukeAgent] Registered 'Nuke Agent Chat' panel successfully.")
except Exception as e:
    print(f"[NukeAgent] Warning: Failed to register chat panel: {e}")
