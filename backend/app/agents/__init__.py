"""Registro de subagentes. Cada uno es un contrato estrecho, no un agente suelto:
eso es lo que los mantiene debuggeables y lo que evita que un fallo en uno
tumbe el turno completo."""
from __future__ import annotations

from .base import BaseAgent
from .search import SearchAgent
from .browse import BrowserAgent
from .code import CodeAgent
from .fs import FsAgent
from .archive import ArchiveAgent
from .vision import VisionAgent
from .data import DataAgent
from .shell import ShellAgent
from .http import HttpAgent
from .act import ActAgent

__all__ = ["BaseAgent", "build_agents"]


def build_agents(ollama) -> dict[str, BaseAgent]:
    """Devuelve {nombre → agente}. La clave ES el nombre de la tool."""
    browser = BrowserAgent()
    agents: list[BaseAgent] = [
        SearchAgent(),
        browser,
        CodeAgent(),
        FsAgent(),
        ArchiveAgent(),
        VisionAgent(ollama),
        DataAgent(),
        ShellAgent(),
        HttpAgent(),
        ActAgent(browser),   # reusa el pool de Playwright
    ]
    return {a.name: a for a in agents}
