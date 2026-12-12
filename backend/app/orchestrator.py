"""Orquestador: bucle de tools contra Ollama + despacho a subagentes.

Emite ToolEvent tipados (no solo tokens) para que la UI renderice el progreso
real de cada subagente en línea.
"""
from __future__ import annotations
import asyncio
import json
import time
from typing import AsyncIterator

from . import audit
from .config import get_settings
from .models import AgentResult, ToolEvent
from .ollama_client import OllamaClient, OllamaError
from .policy import PolicyEngine


def _safe_json(raw) -> dict:
    """Los modelos locales devuelven tool arguments como string, a veces roto."""
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return {"_raw": str(raw)[:2000]}


class Orchestrator:
    def __init__(self, ollama: OllamaClient, agents: dict, policy: PolicyEngine):
        self.ollama = ollama
        self.agents = agents
        self.policy = policy
        self.s = get_settings()

    def tool_schemas(self) -> list[dict]:
        return [a.tool_schema() for a in self.agents.values()]

    async def run(self, messages: list[dict], user_id: str,
                  model: str | None = None) -> AsyncIterator[ToolEvent]:
        tools = self.tool_schemas()
        spent = 0
        steps = 0

        while steps < self.s.max_tool_steps:
            steps += 1
            collected: list[dict] = []
            tool_calls: list[dict] = []

            # ---- 1. stream del modelo ----
            try:
                async for chunk in self.ollama.stream_chat(messages, tools=tools,
                                                           model=model):
                    msg = chunk.get("message", {})
                    if msg.get("content"):
                        collected.append(msg["content"])
                        yield ToolEvent(type="token", text=msg["content"])
                    if msg.get("tool_calls"):
                        tool_calls = msg["tool_calls"]
                    if chunk.get("done"):
                        spent += chunk.get("eval_count", 0)
            except OllamaError as e:
                yield ToolEvent(type="error", code="ollama", message=str(e))
                return

            # Sin tool_calls => respuesta final.
            if not tool_calls:
                yield ToolEvent(type="done", usage={"tokens": spent, "steps": steps})
                return

            assistant_text = "".join(collected)
            messages.append({"role": "assistant", "content": assistant_text,
                             "tool_calls": tool_calls})

            # ---- 2. ejecutar tools (en paralelo cuando son seguras) ----
            for call in tool_calls:
                fn = call.get("function", {})
                name = fn.get("name", "")
                args = _safe_json(fn.get("arguments"))
                agent = self.agents.get(name)

                if agent is None:
                    messages.append({"role": "tool", "tool_call_id": call.get("id", ""),
                                     "name": name or "unknown",
                                     "content": f"ERROR: herramienta desconocida {name}"})
                    continue

                verdict = self.policy.check(name, args, user_id)
                if not verdict.allowed:
                    audit.tool_call(name, user_id, args, decision="denied")
                    messages.append({"role": "tool", "tool_call_id": call.get("id", ""),
                                     "name": name,
                                     "content": f"DENIED: {verdict.reason}"})
                    yield ToolEvent(type="error", code="policy_denied",
                                    agent=name, message=verdict.reason)
                    continue

                if verdict.needs_approval:
                    yield ToolEvent(type="approval", approval_id=verdict.approval_id,
                                    agent=name, action=verdict.action,
                                    domain=verdict.domain,
                                    message=f"¿Permitir {name} en {verdict.domain or 'el sistema'}?")
                    granted = await self.policy.wait_approval(verdict.approval_id)
                    audit.approval(verdict.approval_id, user_id, verdict.action,
                                   verdict.domain, granted)
                    if not granted:
                        messages.append({"role": "tool", "tool_call_id": call.get("id", ""),
                                         "name": name, "content": "RECHAZADO POR EL USUARIO"})
                        continue

                yield ToolEvent(type="tool_start", agent=name,
                                call_id=call.get("id"), label=agent.label(args))
                t0 = time.time()
                try:
                    res: AgentResult = await asyncio.wait_for(
                        agent.run(args, user_id), timeout=agent.timeout)
                    payload = res.text[:20000] or res.summary
                    ok = res.ok
                except asyncio.TimeoutError:
                    res = AgentResult(ok=False, summary="timeout")
                    payload, ok = "TIMEOUT: la herramienta tardó demasiado", False
                except Exception as e:
                    res = AgentResult(ok=False, summary=str(e))
                    payload, ok = f"ERROR: {type(e).__name__}: {e}", False

                ms = int((time.time() - t0) * 1000)
                audit.tool_call(name, user_id, args, decision="executed",
                                result=payload, ms=ms)
                messages.append({"role": "tool", "tool_call_id": call.get("id", ""),
                                 "name": name, "content": payload})
                yield ToolEvent(type="tool_done", agent=name, call_id=call.get("id"),
                                summary=res.summary or ("ok" if ok else "falló"))

            if spent > self.s.budget_tokens:
                yield ToolEvent(type="error", code="budget",
                                message=f"presupuesto de {self.s.budget_tokens} tokens agotado")
                return

        yield ToolEvent(type="error", code="max_steps",
                        message=f"límite de {self.s.max_tool_steps} pasos alcanzado")
