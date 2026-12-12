"""Contrato base de un subagente."""
from __future__ import annotations
from abc import ABC, abstractmethod

from ..models import AgentResult


class BaseAgent(ABC):
    name: str = "agent"
    description: str = ""
    timeout: int = 60

    @abstractmethod
    def tool_schema(self) -> dict:
        """Esquema OpenAI/Ollama de tools. `name` debe coincidir con self.name."""

    def label(self, args: dict) -> str:
        """Texto corto que la UI muestra como progreso (≈ 'Abriendo docs.x.com')."""
        return f"{self.name}…"

    @abstractmethod
    async def run(self, args: dict, user_id: str) -> AgentResult:
        """Nunca lanza: devuelve AgentResult(ok=False). El orquestador decide."""

    async def start(self) -> None:
        """Precalentamiento opcional (pools de navegador, etc.)."""

    async def stop(self) -> None:
        """Liberación de recursos."""

    @staticmethod
    def _truncate(text: str, limit: int = 12000) -> str:
        """Un DOM completo puede reventar el contexto de 32k en un solo paso."""
        if len(text) <= limit:
            return text
        return text[:limit] + f"\n…[truncado {len(text) - limit} chars]"
