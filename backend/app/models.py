"""Contratos tipados compartidos por orquestador, subagentes y API."""
from __future__ import annotations
import time
import uuid
from enum import Enum
from typing import Any, Literal
from pydantic import BaseModel, Field


class Priority(int, Enum):
    INTERACTIVE = 0   # chat en vivo (SSE) — prioridad máxima
    AGENT = 1         # subagente esperando resultado de tool
    BATCH = 2         # descomprimir, embeddings, indexar


class AgentResult(BaseModel):
    """Lo que devuelve cada subagente. `text` va al LLM; `summary` a la UI."""
    ok: bool = True
    summary: str = ""
    text: str = ""
    artifacts: list[str] = Field(default_factory=list)   # rutas de archivos generados
    meta: dict[str, Any] = Field(default_factory=dict)


class Verdict(BaseModel):
    allowed: bool = True
    needs_approval: bool = False
    reason: str = ""
    approval_id: str = ""
    action: str = ""
    domain: str = ""


class ToolEvent(BaseModel):
    """Evento que viaja por SSE para que la UI muestre el progreso real."""
    type: Literal["token", "tool_start", "tool_delta", "tool_done",
                  "approval", "done", "error", "queue"]
    text: str | None = None
    agent: str | None = None
    call_id: str | None = None
    label: str | None = None
    summary: str | None = None
    progress: float | None = None
    approval_id: str | None = None
    action: str | None = None
    domain: str | None = None
    code: str | None = None
    message: str | None = None
    position: int | None = None
    usage: dict[str, Any] | None = None


class ChatMessage(BaseModel):
    role: Literal["user", "assistant", "system", "tool"]
    content: str = ""
    name: str | None = None
    tool_call_id: str | None = None
    tool_calls: list[dict[str, Any]] | None = None


class ChatRequest(BaseModel):
    messages: list[ChatMessage]
    file_ids: list[str] = Field(default_factory=list)
    model: str | None = None
    session_id: str = Field(default_factory=lambda: uuid.uuid4().hex)


class Job(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    priority: Priority = Priority.INTERACTIVE
    user_id: str = "anonymous"
    payload: dict[str, Any] = Field(default_factory=dict)
    enqueued_at: float = Field(default_factory=time.time)
    result: dict[str, Any] | None = None
