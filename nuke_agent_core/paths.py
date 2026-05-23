"""
core/paths.py — Project path resolution (no hardcoded studio paths).
"""
import os


def project_root() -> str:
    """Root of the NukeAgent install."""
    env = os.environ.get("NUKE_AGENT_ROOT", "").strip()
    if env:
        return os.path.abspath(env)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def skills_dir() -> str:
    return os.path.join(project_root(), "skills")


def logs_dir() -> str:
    return os.path.join(project_root(), "logs")


def memory_store_dir() -> str:
    return os.path.join(project_root(), "memory", "store")


def config_path() -> str:
    return os.path.join(project_root(), "config.yaml")
