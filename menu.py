"""
menu.py — Nuke Startup Script
==============================
Automatically loaded by Nuke when the repository path is in Nuke's plugin paths.
Initializes the NukeAgent event bridge and registers the PySide chat panel.
"""
import nuke
import os
import sys

# Ensure this repository directory and its bundled site-packages are in Python path
repo_dir = os.path.dirname(os.path.abspath(__file__))

# Dynamically load the version-specific site-packages matching Nuke's embedded Python version
major_minor = f"{sys.version_info.major}.{sys.version_info.minor}"
site_packages_dir = os.path.join(repo_dir, "site-packages", "win64", major_minor)
if not os.path.isdir(site_packages_dir):
    # Fallback to the default top-level site-packages
    site_packages_dir = os.path.join(repo_dir, "site-packages")

# Insert version-specific site-packages at the front to take precedence
if os.path.isdir(site_packages_dir):
    while site_packages_dir in sys.path:
        sys.path.remove(site_packages_dir)
    sys.path.insert(0, site_packages_dir)

# Clean up top-level site-packages from sys.path if we are not on Python 3.12,
# to prevent incompatible CP312 binaries from shadowing the CP311 ones.
top_site_packages = os.path.join(repo_dir, "site-packages")
if major_minor != "3.12" and os.path.isdir(top_site_packages):
    while top_site_packages in sys.path:
        sys.path.remove(top_site_packages)
    sys.path.append(top_site_packages)

if repo_dir not in sys.path:
    sys.path.insert(1, repo_dir)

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
