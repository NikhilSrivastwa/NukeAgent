"""
core/agents/base.py — Shared agent utilities.
"""
import logging
from typing import Any, Dict, Optional

from ..routing.router import AgentRole, ModelRouter

logger = logging.getLogger("nukeagent")


class AgentBase:
    role: AgentRole = AgentRole.DEFAULT

    def __init__(self, router: ModelRouter):
        self.router = router

    @property
    def backend(self):
        return self.router.get_backend(self.role)

    def log(self, msg: str, *args):
        logger.info("[%s] " + msg, self.__class__.__name__, *args)
